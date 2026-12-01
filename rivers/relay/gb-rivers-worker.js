// GB Rivers Worker (Cloudflare Workers Paid plan).
//
// Every 15 minutes (cron "5,20,35,50 * * * *") it fetches the latest river-level and rainfall readings
// from the Environment Agency, SEPA and Natural Resources Wales, stores a snapshot in KV, and builds
// one summary file for the map: latest reading, change over about three hours, and rainfall totals
// for the past hour and past 24 hours.
//
// Bindings:  RIVERS  KV namespace          NRW_KEY  secret (NRW subscription key)
//
// Endpoints: /now                                  summary for the map (refreshed every 15 minutes)
//            /history?location=2003&parameter=184  NRW readings for one station, last 7 days
//            /latest                               NRW latest readings as published (kept for older pages)

const NRW_API = 'https://api.naturalresources.wales/rivers-and-seas/v1/api';
const EA_API = 'https://environment.data.gov.uk/flood-monitoring';
const SEPA_API = 'https://timeseries.sepa.org.uk/KiWIS/KiWIS?service=kisters&type=queryServices&datasource=0&format=json';
const STATIONS_URL = 'https://timdaw37.github.io/gb-relief/rivers/stations.json';
const TIMEOUT_MS = 25000;
const SNAP_TTL = 8 * 86400;          // snapshots kept for 8 days
const TREND_MIN = [150, 240];        // compare with a reading 2.5 to 4 hours older

const CORS = { 'access-control-allow-origin': '*', 'access-control-allow-methods': 'GET, OPTIONS' };
const memo = new Map();

function json(body, status, ttl = 0) {
  return new Response(typeof body === 'string' ? body : JSON.stringify(body), {
    status,
    headers: { ...CORS, 'content-type': 'application/json; charset=utf-8',
      'cache-control': status === 200 && ttl ? `public, max-age=${ttl}` : 'no-store' },
  });
}

async function getJSON(url, headers = {}) {
  const r = await fetch(url, { headers, signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

const mins = t => Math.round(Date.parse(t) / 60000);
const slot = m => Math.floor(m / 15) * 15;

// ---------------------------------------------------------------- collection
async function collectEA() {
  const [lv, rn] = await Promise.all([
    getJSON(`${EA_API}/data/readings?latest&parameter=level`),
    getJSON(`${EA_API}/data/readings?latest&parameter=rainfall`)]);
  const L = {}, R = {};
  for (const [items, out] of [[lv.items, L], [rn.items, R]])
    for (const i of items) if (typeof i.value === 'number' && i.dateTime)
      out['EA:' + i.measure.split('/').pop()] = [i.value, mins(i.dateTime)];
  return { L, R };
}

// The map's station list: which gauges to keep, and the SEPA series to ask for.
async function stationKeys() {
  const m = memo.get('keys');
  if (m && m.until > Date.now()) return m.v;
  const st = await getJSON(STATIONS_URL);
  const v = { all: new Set(), L: [], R: [] };
  for (const s of st.stations) {
    v.all.add(s.src + ':' + s.key);
    if (s.src === 'SEPA') v[s.kind].push(s.key);
  }
  memo.set('keys', { v, until: Date.now() + 6 * 3600e3 });
  return v;
}

async function collectSEPA() {
  const keys = await stationKeys();
  const out = { L: {}, R: {} };
  const jobs = [];
  for (const k of ['L', 'R'])
    for (let i = 0; i < keys[k].length; i += 100) {
      const url = `${SEPA_API}&request=getTimeseriesValueLayer&ts_id=${keys[k].slice(i, i + 100).join(',')}&returnfields=ts_id,timestamp,ts_value`;
      jobs.push(getJSON(url).catch(() => new Promise(r => setTimeout(r, 3000)).then(() => getJSON(url)))
        .then(rows => { for (const i of rows) if (i.ts_value != null && i.timestamp) out[k]['SEPA:' + i.ts_id] = [+i.ts_value, mins(i.timestamp)]; }));
    }
  const res = await Promise.allSettled(jobs);
  if (res.every(r => r.status === 'rejected')) throw res[0].reason;
  return out;
}

async function collectNRW(env) {
  const d = await getJSON(`${NRW_API}/StationData`, { 'Ocp-Apim-Subscription-Key': env.NRW_KEY });
  const out = { L: {}, R: {} };
  for (const s of d) for (const p of s.parameters || []) {
    const k = { 'River Level': 'L', 'Rainfall': 'R' }[p.paramNameEN];
    if (k && p.latestValue != null && p.latestTime) out[k][`NRW:${s.location}_${p.parameter}`] = [+p.latestValue, mins(p.latestTime)];
  }
  return out;
}

const round = v => Math.round(v * 1000) / 1000;

async function runCollection(env) {
  const now = Math.round(Date.now() / 60000);
  const prev = await env.RIVERS.get('now', 'json');
  const src = {}, L = {}, R = {};
  const sources = { EA: collectEA, SEPA: collectSEPA, NRW: () => collectNRW(env) };

  const keys = await stationKeys();
  await Promise.all(Object.entries(sources).map(async ([name, f]) => {
    try {
      const d = await f();
      let n = 0;
      for (const [o, into] of [[d.L, L], [d.R, R]])
        for (const [k, v] of Object.entries(o)) if (keys.all.has(k)) { into[k] = v; n++; }
      src[name] = { ok: true, n, t: now };
    } catch (e) {
      // Keep the previous readings for a failed source; the map greys them out once they are old.
      src[name] = { ok: false, err: String(e.message || e), t: prev?.src?.[name]?.t ?? null };
      for (const [k, v] of Object.entries(prev?.r || {})) if (k.startsWith(name + ':')) L[k] = v.slice(0, 2);
      for (const [k, v] of Object.entries(prev?.rain || {})) if (k.startsWith(name + ':')) R[k] = v.slice(0, 2);
    }
  }));

  // Snapshot of every level reading, for trends now and a replay later.
  await env.RIVERS.put(`snap:${slot(now)}`, JSON.stringify({ t: now, L }), { expirationTtl: SNAP_TTL });

  // Change over about three hours: the matching reading in a snapshot 2.5 to 4 hours old.
  const old = [];
  for (const back of [180, 165, 195, 210, 150, 225]) {
    const s = await env.RIVERS.get(`snap:${slot(now - back)}`, 'json');
    if (s) old.push(s.L);
    if (old.length >= 2) break;
  }
  const r = {};
  for (const [k, [v, t]] of Object.entries(L)) {
    let d = null;
    for (const o of old) {
      const p = o[k];
      if (p && t - p[1] >= TREND_MIN[0] && t - p[1] <= TREND_MIN[1]) { d = round(v - p[0]); break; }
    }
    r[k] = [v, t, d];
  }

  // Rainfall log: every 15-minute total received in the past 24 hours, one entry per reading time.
  const log = (await env.RIVERS.get('rainlog', 'json')) || { since: now, g: {} };
  for (const [k, [v, t]] of Object.entries(R)) {
    const a = log.g[k] || (log.g[k] = []);
    if (!a.some(x => x[0] === t)) a.push([t, v]);
  }
  for (const k of Object.keys(log.g)) {
    log.g[k] = log.g[k].filter(x => now - x[0] <= 24 * 60 + 15);
    if (!log.g[k].length) delete log.g[k];
  }
  await env.RIVERS.put('rainlog', JSON.stringify(log));
  const rain = {};
  for (const [k, [v, t]] of Object.entries(R)) {
    const a = log.g[k] || [];
    const sum = m => round(a.filter(x => t - x[0] < m).reduce((s, x) => s + x[1], 0));
    rain[k] = [v, t, sum(60), sum(24 * 60)];
  }

  const out = { t: now, rainSince: log.since, src, r, rain };
  await env.RIVERS.put('now', JSON.stringify(out));
  return out;
}

// ---------------------------------------------------------------- HTTP
export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runCollection(env));
  },

  async fetch(request, env, ctx) {
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });
    if (request.method !== 'GET') return json({ error: 'GET only' }, 405);
    const url = new URL(request.url);

    if (url.pathname === '/now') {
      const m = memo.get('now');
      if (m && m.until > Date.now()) return json(m.body, 200, 120);
      const body = await env.RIVERS.get('now');
      if (!body) return json({ error: 'no data collected yet' }, 503);
      memo.set('now', { body, until: Date.now() + 60e3 });
      return json(body, 200, 120);
    }

    let path, ttl, trim = false;
    if (url.pathname === '/latest') { path = '/StationData'; ttl = 600; }
    else if (url.pathname === '/history') {
      const loc = url.searchParams.get('location') || '', par = url.searchParams.get('parameter') || '';
      if (!/^\d{1,6}$/.test(loc) || !/^\d{1,6}$/.test(par)) return json({ error: 'bad location or parameter' }, 400);
      path = `/StationData/historical?location=${loc}&parameter=${par}`; ttl = 1800; trim = true;
    } else {
      return json({ service: 'GB Rivers', endpoints: ['/now', '/history?location=&parameter=', '/latest'] }, 200, 3600);
    }

    const key = url.origin + url.pathname + (trim ? '?' + path.split('?')[1] : '');
    const m = memo.get(key);
    if (m && m.until > Date.now()) return json(m.body, 200, ttl);
    let data;
    try { data = await getJSON(NRW_API + path, { 'Ocp-Apim-Subscription-Key': env.NRW_KEY }); }
    catch (e) { return json({ error: String(e.message || e) }, 502); }
    if (trim && Array.isArray(data.parameterReadings)) {
      const since = Date.now() - 7 * 86400e3;
      data.parameterReadings = data.parameterReadings.filter(r => Date.parse(r.time) >= since);
    }
    const body = JSON.stringify(data);
    memo.set(key, { body, until: Date.now() + ttl * 1000 });
    if (memo.size > 300) memo.delete(memo.keys().next().value);
    return json(body, 200, ttl);
  },
};

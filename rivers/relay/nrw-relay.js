// GB Rivers — relay for the Natural Resources Wales River Level, Rainfall and Sea Data API.
// Holds the NRW subscription key (secret NRW_KEY), adds CORS, and caches responses so that
// map visitors never spend the NRW quota (10 calls/minute, 2,880 calls/day) themselves.
//
//   /latest                                  latest reading at every station (cached 10 min)
//   /history?location=2003&parameter=184     last 7 days at one station (cached 30 min)

const API = 'https://api.naturalresources.wales/rivers-and-seas/v1/api';
const LATEST_TTL = 600;
const HISTORY_TTL = 1800;
const UPSTREAM_TIMEOUT_MS = 20000;

// Two cache layers. The Cache API is shared across a Cloudflare location but may be inactive on
// *.workers.dev addresses; the in-memory copy lasts as long as the Worker instance stays warm.
const memo = new Map();

const CORS = {
  'access-control-allow-origin': '*',
  'access-control-allow-methods': 'GET, OPTIONS',
};

function json(body, status, ttl) {
  return new Response(typeof body === 'string' ? body : JSON.stringify(body), {
    status,
    headers: {
      ...CORS,
      'content-type': 'application/json; charset=utf-8',
      'cache-control': status === 200 ? `public, max-age=${ttl}` : 'no-store',
    },
  });
}

async function upstream(path, env) {
  const r = await fetch(API + path, {
    headers: { 'Ocp-Apim-Subscription-Key': env.NRW_KEY },
    signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
  });
  if (!r.ok) throw new Error('NRW returned ' + r.status);
  return r.json();
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });
    if (request.method !== 'GET') return json({ error: 'GET only' }, 405);
    if (!env.NRW_KEY) return json({ error: 'NRW_KEY secret not set' }, 500);

    const url = new URL(request.url);
    let path, ttl, trim = false;

    if (url.pathname === '/latest') {
      path = '/StationData';
      ttl = LATEST_TTL;
    } else if (url.pathname === '/history') {
      const loc = url.searchParams.get('location') || '';
      const par = url.searchParams.get('parameter') || '';
      if (!/^\d{1,6}$/.test(loc) || !/^\d{1,6}$/.test(par)) return json({ error: 'bad location or parameter' }, 400);
      path = `/StationData/historical?location=${loc}&parameter=${par}`;
      ttl = HISTORY_TTL;
      trim = true;
    } else {
      return json({ service: 'GB Rivers NRW relay', endpoints: ['/latest', '/history?location=&parameter='] }, 200, 3600);
    }

    // Cache key ignores any extra query parameters, so they cannot be used to bypass the cache.
    const cacheKey = new Request(url.origin + url.pathname + (trim ? '?' + path.split('?')[1] : ''));
    const cache = caches.default;
    const m = memo.get(cacheKey.url);
    if (m && m.until > Date.now()) return json(m.body, 200, Math.round((m.until - Date.now()) / 1000));
    const hit = await cache.match(cacheKey);
    if (hit) return hit;

    let data;
    try {
      data = await upstream(path, env);
    } catch (e) {
      return json({ error: String(e.message || e) }, 502);
    }

    if (trim && Array.isArray(data.parameterReadings)) {
      const since = Date.now() - 7 * 86400e3;
      data.parameterReadings = data.parameterReadings.filter(r => Date.parse(r.time) >= since);
    }

    const body = JSON.stringify(data);
    memo.set(cacheKey.url, { body, until: Date.now() + ttl * 1000 });
    if (memo.size > 300) memo.delete(memo.keys().next().value);
    const res = json(body, 200, ttl);
    ctx.waitUntil(cache.put(cacheKey, res.clone()));
    return res;
  },
};

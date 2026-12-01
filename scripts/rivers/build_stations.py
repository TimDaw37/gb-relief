"""Build site/stations.json: every river-level and rain gauge with its typical range and record.

England  EA flood-monitoring: stageScale typicalRangeLow/High and maxOnRecord, as published.
Scotland SEPA: 5th-95th percentiles of daily mean level, 1 Dec 2016 onward; record = highest
         hydrological-year maximum in SEPA's series.
Wales    NRW: 5th-95th percentiles of 15-minute readings over the past 12 months; highest = the
         12-month maximum (NRW's live API carries no longer record).
"""
import json, gzip, os, glob
import numpy as np

R = 'raw'
out = []

# ---------------- England ----------------
EAS = json.load(open(f'{R}/ea_arch/vals.json')) if os.path.exists(f'{R}/ea_arch/vals.json') else {}
ea = json.load(open('/tmp/ea_full.json'))['items']
for s in ea:
    ms = s.get('measures') or []
    ms = ms if isinstance(ms, list) else [ms]
    stage = [m for m in ms if m.get('qualifier') == 'Stage' and m.get('parameter') == 'level']
    if not stage or not isinstance(s.get('lat'), (int, float)):
        continue
    key = stage[0]['@id'].split('/')[-1]
    ss = s.get('stageScale') if isinstance(s.get('stageScale'), dict) else {}
    lo, hi = ss.get('typicalRangeLow'), ss.get('typicalRangeHigh')
    rec = ss.get('maxOnRecord', {}).get('value') if isinstance(ss.get('maxOnRecord'), dict) else None
    recd = ss.get('maxOnRecord', {}).get('dateTime', '')[:4] if isinstance(ss.get('maxOnRecord'), dict) else ''
    ok = isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and hi > lo
    o = dict(src='EA', kind='L', key=key, name=s.get('label'), river=s.get('riverName'),
             lat=round(s['lat'], 4), lon=round(s['long'], 4),
             ref=('r'+s['RLOIid']) if s.get('RLOIid') else s['notation'])
    if ok:
        o.update(lo=lo, hi=hi)
        if isinstance(rec, (int, float)) and rec > hi:
            o.update(rec=rec, recNote=recd)
    elif os.path.exists(f'{R}/ea_arch/vals.json'):
        v = np.array(EAS.get(key, []), float)
        if len(v) >= 96 * 30:
            p5, p95 = np.percentile(v, [5, 95])
            if p95 > p5:
                o.update(lo=round(float(p5), 3), hi=round(float(p95), 3), sampled=int(round(len(v) / 96)))
    out.append(o)

rain = json.load(open('/tmp/ea_rain_st.json'))['items']
for s in rain:
    ms = s.get('measures') or []
    ms = ms if isinstance(ms, list) else [ms]
    m15 = [m for m in ms if '15_min' in m['@id']]
    if not m15 or not isinstance(s.get('lat'), (int, float)):
        continue
    out.append(dict(src='EA', kind='R', key=m15[0]['@id'].split('/')[-1], name=('Rain gauge ' + (s.get('gridReference') or s['notation'])) if (s.get('label') or 'Rainfall station') == 'Rainfall station' else s['label'],
                    lat=round(s['lat'], 4), lon=round(s['long'], 4),
                    ref=s['notation']))

# ---------------- Scotland ----------------
meta = {r[0]: r for r in json.load(open(f'{R}/sepa_stations.json'))[1:]}
for ts, no, name, la, lo_, catch in json.load(open(f'{R}/sepa_lvl15.json'))[1:]:
    if not la:
        continue
    o = dict(src='SEPA', kind='L', key=ts, name=name, river=(meta.get(no) or [None] * 3)[2],
             lat=round(float(la), 4), lon=round(float(lo_), 4),
             ref=no)
    f = f'{R}/sepa/{no}.json.gz'
    if os.path.exists(f):
        h = json.load(gzip.open(f, 'rt'))
        v = np.array([x[1] for x in (h.get('daymean') or []) if x[1] is not None], float)
        if len(v) >= 365 * 3:
            p5, p95 = np.percentile(v, [5, 95])
            first = (h['daymean'][0][0] or '')[:4]
            o.update(lo=round(float(p5), 3), hi=round(float(p95), 3), since=first)
            am = [x for x in (h.get('annmax') or []) if x[1] is not None]
            if am:
                top = max(am, key=lambda x: x[1])
                if top[1] > p95:
                    o.update(rec=round(top[1], 3), recNote=f'record from {am[0][0][:4]}')
    out.append(o)

for ts, no, name, la, lo_ in json.load(open(f'{R}/sepa_rain15.json'))[1:]:
    if la:
        out.append(dict(src='SEPA', kind='R', key=ts, name=name, lat=round(float(la), 4), lon=round(float(lo_), 4),
                        ref=no))

# ---------------- Wales ----------------
for s in json.load(open('/tmp/nrw/StationData.json')):
    for p in s['parameters']:
        k = {'River Level': 'L', 'Rainfall': 'R'}.get(p['paramNameEN'])
        if not k:
            continue
        o = dict(src='NRW', kind=k, key=f"{s['location']}_{p['parameter']}", name=s.get('titleEn') or s['nameEN'],
                 lat=round(s['latitude'], 4), lon=round(s['longitude'], 4),
                 ref=str(s['location']))
        f = f"{R}/nrw/{s['location']}_{p['parameter']}.json.gz"
        if k == 'L' and os.path.exists(f):
            d = json.load(gzip.open(f))
            v = np.array([x['value'] for x in d.get('parameterReadings', []) if x.get('value') is not None], float)
            if len(v) >= 96 * 200:
                p5, p95, mx = np.percentile(v, 5), np.percentile(v, 95), v.max()
                o.update(lo=round(float(p5), 3), hi=round(float(p95), 3))
                if mx > p95:
                    o.update(rec=round(float(mx), 3), recNote='past 12 months')
        out.append(o)

for o in out:
    for k in ('lo', 'hi', 'rec'):
        if k in o:
            o[k] = round(float(o[k]), 3)
json.dump({'built': __import__('datetime').date.today().isoformat(), 'stations': out},
          open('site/stations.json', 'w'), separators=(',', ':'))
from collections import Counter
print(Counter((o['src'], o['kind'], 'lo' in o) for o in out))
print(os.path.getsize('site/stations.json'), 'bytes')

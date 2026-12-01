import json,time,urllib.request,os,sys,gzip
K=os.environ['NRW_KEY']; A="https://api.naturalresources.wales/rivers-and-seas/v1/api"
st=json.load(open('/tmp/nrw/StationData.json'))
todo=[(s['location'],p['parameter']) for s in st for p in s['parameters'] if p['paramNameEN'] in ('River Level','Tide Level')]
os.makedirs('raw/nrw',exist_ok=True)
for loc,par in todo:
    f=f'raw/nrw/{loc}_{par}.json.gz'
    if os.path.exists(f): continue
    req=urllib.request.Request(f"{A}/StationData/historical?location={loc}&parameter={par}",headers={'Ocp-Apim-Subscription-Key':K})
    try:
        with urllib.request.urlopen(req,timeout=90) as r: b=r.read()
        gzip.open(f,'wb').write(b); print(loc,par,len(b),flush=True)
    except Exception as e: print('ERR',loc,par,e,flush=True)
    time.sleep(7)

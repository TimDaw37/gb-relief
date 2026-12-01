import json,time,urllib.request,sys,os,gzip
B="https://timeseries.sepa.org.uk/KiWIS/KiWIS?service=kisters&type=queryServices&datasource=0&format=json"
def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(url,timeout=100) as r: return json.load(r)
        except Exception as e: print('retry',e,flush=True); time.sleep(5)
def lst(name):
    d=get(f"{B}&request=getTimeseriesList&parametertype_name=S&ts_name={name}&returnfields=ts_id,station_no")
    return {r[1]:r[0] for r in d[1:]}
os.makedirs('raw/sepa',exist_ok=True)
dm=lst('Day.Mean'); hy=lst('HydrologicalYear.Max')
print(len(dm),len(hy),flush=True)
for no in sorted(set(dm)|set(hy)):
    f=f'raw/sepa/{no}.json.gz'
    if os.path.exists(f): continue
    o={}
    if no in dm:
        d=get(f"{B}&request=getTimeseriesValues&ts_id={dm[no]}&from=2016-12-01&returnfields=Timestamp,Value"); o['daymean']=d[0]['data'] if d else None
    if no in hy:
        d=get(f"{B}&request=getTimeseriesValues&ts_id={hy[no]}&period=complete&returnfields=Timestamp,Value"); o['annmax']=d[0]['data'] if d else None
    gzip.open(f,'wt').write(json.dumps(o)); print(no,flush=True); time.sleep(0.3)

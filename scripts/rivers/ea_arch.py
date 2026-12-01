# Sample the EA flood-monitoring daily archive on 52 days spread over the past year (every 7th day)
# and keep the stage readings of the gauges that have no published typical range.
import json,datetime,subprocess,os,csv,sys,collections
st=json.load(open('site/stations.json'))['stations']
want={o['key'] for o in st if o['src']=='EA' and o['kind']=='L' and 'lo' not in o}
out=collections.defaultdict(list)
if os.path.exists('raw/ea_arch/vals.json'): out.update(json.load(open('raw/ea_arch/vals.json')))
done=set(json.load(open('raw/ea_arch/done.json'))) if os.path.exists('raw/ea_arch/done.json') else set()
d0=datetime.date(2026,11,30)
for i in range(52):
    day=(d0-datetime.timedelta(days=7*i)).isoformat()
    if day in done: continue
    f='/tmp/ea_day.csv'
    r=subprocess.run(['curl','-s','-f','-m','240','-o',f,f'https://environment.data.gov.uk/flood-monitoring/archive/readings-full-{day}.csv'])
    if r.returncode: print('fail',day,flush=True); continue
    n=0
    with open(f,newline='') as fh:
        for row in csv.DictReader(fh):
            k=row['measure'].rsplit('/',1)[-1]
            if k in want:
                try: out[k].append(float(row['value'])); n+=1
                except ValueError: pass
    os.remove(f); done.add(day)
    json.dump(out,open('raw/ea_arch/vals.json','w')); json.dump(sorted(done),open('raw/ea_arch/done.json','w'))
    print(day,n,flush=True)

#!/bin/zsh
# The raw mesh response for the paper's CARTO map: release 0.6.0 against release 0.7.2.
W=${PULSE_EP_REPEAT_WORK:?scratch directory holding the checkout as pulse-ep/ and its venv/}
S=${PULSE_EP_FIRST_SUBMISSION_SCRIPTS:?revision/scripts of the supplementary archive of the first submission}
cd $W
[ -d pulse-ep-060 ] || git -C ${PULSE_EP_REPO:?path of the canonical checkout} worktree add -f $W/pulse-ep-060 v0.6.0 >/dev/null 2>&1
git -C pulse-ep-060 describe --tags
[ -d venv060 ] || { /opt/homebrew/bin/python3 -m venv venv060 && ./venv060/bin/pip install -q --upgrade pip && ./venv060/bin/pip install -q "./pulse-ep-060[server,figures,sevenzip]" requests numpy pyarrow; }
rm -rf screens060; mkdir screens060
nohup ./venv060/bin/python $S/clinical_screenshot_server.py --input "$1" --repo $W/pulse-ep-060 --out $W/screens060 --waveform-example > out/screenshot_server_060.log 2>&1 &
for i in $(seq 1 120); do [ -f screens060/runtime.json ] && break; sleep 2; done
./venv/bin/python - <<P
import json, requests, hashlib, numpy as np
def get(d):
    c=json.load(open(d+'/runtime.json'))
    t=requests.post(c['base_url']+'/login_user',json={'username':c['username'],'password':c['password']}).json()['access_token']
    r=requests.get(c['base_url']+'/get_mesh_data',params={'map_id':c['map_id'],'representation':'raw','scalar_name':'voltage_bipolar'},headers={'Authorization':'Bearer '+t}); r.raise_for_status()
    v=requests.get(c['base_url']+'/version').json() if requests.get(c['base_url']+'/version').ok else None
    return r.json(), v, c
a,va,ca=get('screens060'); b,vb,cb=get('screens')
out={'versions':{'old':va,'new':vb},'point_source_id_equal':ca['point_source_id']==cb['point_source_id']}
ma,mb=a['mesh_data'],b['mesh_data']
for k in ('vertices','faces'):
    x,y=np.asarray(ma[k]),np.asarray(mb[k]); out[k]={'shape':list(x.shape),'identical':bool(x.shape==y.shape and (x==y).all())}
out['scalar_fields_old']=sorted(ma['scalar_fields']); out['scalar_fields_new']=sorted(mb['scalar_fields'])
for k in sorted(set(ma['scalar_fields'])&set(mb['scalar_fields'])):
    x=np.asarray(ma['scalar_fields'][k]['values'],float); y=np.asarray(mb['scalar_fields'][k]['values'],float)
    out['scalar:'+k]={'n':int(x.size),'nan_old':int(np.isnan(x).sum()),'nan_new':int(np.isnan(y).sum()),'identical':bool(x.shape==y.shape and np.array_equal(x,y,equal_nan=True))}
pa=a['point_data']['measurement_points']; pb=b['point_data']['measurement_points']
out['points']={'old':len(pa),'new':len(pb),'positions_identical':bool(len(pa)==len(pb) and np.array_equal(np.asarray([p['position'] for p in pa],float),np.asarray([p['position'] for p in pb],float),equal_nan=True))}
out['top_level_keys_old']=sorted(a); out['top_level_keys_new']=sorted(b)
json.dump(out,open('out/payload_060_vs_072.json','w'),indent=2); print(json.dumps(out,indent=1))
P
touch screens060/stop

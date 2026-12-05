#!/bin/zsh
W=${PULSE_EP_REPEAT_WORK:?scratch directory holding the checkout as pulse-ep/ and its venv/}
cd $W/openep_earlier
IDS=$(/usr/local/bin/docker exec softx_071_pg psql -U pulse -d pulse_full -Atc "select string_agg(id::text,' ' order by id) from epmaps where vertices is not null")
$W/venv/bin/python - <<P2
import json
json.dump({'PULSE_EP_ENV_FILE':'$W/full/env','PULSE_EP_WAVEFORM_STORE_DIR':'$W/full/waveforms','PULSE_EP_BASE_URL':'http://127.0.0.1:5058','PULSE_EP_USERNAME':'paperadmin','PULSE_EP_PASSWORD':open('$W/full/admin_pw').read().strip(),'PAPER_MAP_IDS':'$IDS','OPENEP_TEST_ROOT':'$W/openep_earlier','OPENEP_TEST_REPO':'$W/pulse-ep'},open('runtime.json','w'))
P2
$W/venv/bin/python seed_edges.py 2>&1 | tail -2
$W/venv/bin/python - <<P3
import json,os,subprocess
env=os.environ|json.load(open('runtime.json')); env.pop('MPLBACKEND',None)
r=subprocess.run(['/Applications/MATLAB_R2026a.app/bin/matlab','-batch',"run('$W/openep_earlier/run_signals.m')"],env=env,capture_output=True,text=True)
print(r.stdout[-1200:]); print(r.stderr[-1500:]); print('exit',r.returncode)
P3

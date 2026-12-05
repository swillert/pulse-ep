#!/bin/zsh
# Notebook and web viewer panels of Figure 2 with release 0.7.2.
W=${PULSE_EP_REPEAT_WORK:?scratch directory holding the checkout as pulse-ep/ and its venv/}
S=${PULSE_EP_FIRST_SUBMISSION_SCRIPTS:?revision/scripts of the supplementary archive of the first submission}
cd $W/screens
eval $($W/venv/bin/python - <<P
import json;c=json.load(open('runtime.json'))
print(f"export PULSE_EP_BASE_URL={c['base_url']} PULSE_EP_USERNAME={c['username']} PULSE_EP_PASSWORD={c['password']} PULSE_EP_MAP_ID={c['map_id']}")
P
)
cp $S/screenshot_templates/pulse_ep_analysis.ipynb .
# Since release 0.7.0 only administrators can create colormaps over REST; the demonstration
# account is a standard user, so the presets are seeded the way pulse-ep-init seeds them.
C=$(/usr/local/bin/docker ps --format '{{.Names}}' | grep '^pulse-paper-')
P=$(/usr/local/bin/docker port $C 5432 | head -1 | awk -F: '{print $NF}')
PULSE_EP_ENV_FILE=/dev/null PULSE_EP_DATABASE_URL=postgresql://postgres:synthetic-only@127.0.0.1:$P/paper $W/venv/bin/python -m pulse_ep.cli.populate_colormaps 2>&1 | tail -1
$W/venv/bin/python -m ipykernel install --sys-prefix --name python3 >/dev/null 2>&1
$W/venv/bin/jupyter nbconvert --to notebook --execute --inplace pulse_ep_analysis.ipynb 2>&1 | tail -1
$W/venv/bin/python - <<P
import json
nb=json.load(open('pulse_ep_analysis.ipynb'))
out=[o for c in nb['cells'] if c['cell_type']=='code' for o in c['outputs']]
assert all(o['output_type']!='error' for o in out)
print('NOTEBOOK', [o['data'].get('text/plain') for o in out if o['output_type']=='execute_result'])
P
$W/venv/bin/jupyter lab --no-browser --port 58877 --ServerApp.token='' --ServerApp.password='' --ServerApp.root_dir=$W/screens > $W/out/jupyter.log 2>&1 &
JP=$!
sleep 8
mkdir -p $W/out/fig/panels
$W/venv/bin/python $S/capture_browser_panels.py --private-dir $W/screens --out $W/out/fig/panels --jupyter-url http://127.0.0.1:58877/lab/tree/pulse_ep_analysis.ipynb 2>&1 | cut -c1-600
kill $JP
$W/venv/bin/jupyter lab --version

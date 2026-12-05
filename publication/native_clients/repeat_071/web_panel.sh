#!/bin/zsh
# Web viewer panel of Figure 2 with release 0.7.1; only the camera distance differs from the 0.6.0 capture script.
W=${PULSE_EP_REPEAT_WORK:?scratch directory holding the checkout as pulse-ep/ and its venv/}
S=${PULSE_EP_FIRST_SUBMISSION_SCRIPTS:?revision/scripts of the supplementary archive of the first submission}
cd $W; rm -rf screens; mkdir screens
nohup ./venv/bin/python $S/clinical_screenshot_server.py --input "$1" --repo $W/pulse-ep --out $W/screens > out/screenshot_server2.log 2>&1 &
for i in $(seq 1 120); do [ -f screens/runtime.json ] && break; sleep 2; done
C=$(/usr/local/bin/docker ps --format '{{.Names}}' | grep '^pulse-paper-' | head -1)
P=$(/usr/local/bin/docker port $C 5432 | head -1 | awk -F: '{print $NF}')
PULSE_EP_ENV_FILE=/dev/null PULSE_EP_DATABASE_URL=postgresql://postgres:synthetic-only@127.0.0.1:$P/paper ./venv/bin/python -m pulse_ep.cli.populate_colormaps 2>&1 | tail -1
mkdir -p out/fig/panels2
./venv/bin/python scripts/capture_browser_panels_071.py --private-dir $W/screens --out $W/out/fig/panels2 2>&1 | grep -E "Interval|Error|assert" | head -12
touch screens/stop
cp out/fig/panels2/web.png figures_071/client_web.png

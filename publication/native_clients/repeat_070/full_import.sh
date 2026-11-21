#!/bin/zsh
# Whole clinical CARTO study with its point-linked recordings, through the documented commands.
W=${PULSE_EP_REPEAT_WORK:?scratch directory holding the checkout as pulse-ep/ and its venv/}
cd $W; rm -rf full; mkdir -p full/waveforms full/drop
/usr/local/bin/docker exec softx_r2_pg psql -U pulse -d postgres -Atc "drop database if exists pulse_full" -c "create database pulse_full" >/dev/null
PW=$(openssl rand -hex 12); print -r -- "$PW" > full/admin_pw; chmod 600 full/admin_pw
./venv/bin/pulse-ep-init --non-interactive --env-file $W/full/env --database-url postgresql://pulse@127.0.0.1:54340/pulse_full --waveform-dir $W/full/waveforms --drop-dir $W/full/drop --admin-user paperadmin --admin-password "$PW" --no-mcp --base-url http://127.0.0.1:5058 > full/init.log 2>&1 || { tail -5 full/init.log; exit 1; }
export PULSE_EP_ENV_FILE=$W/full/env
/usr/bin/time -l ./venv/bin/pulse-ep-import-carto --input "$1" --waveforms --store-dir $W/full/waveforms > full/import.log 2>&1
echo "import exit=$?"; grep -E "real|maximum resident" full/import.log | head -2
nohup ./venv/bin/pulse-ep-server --host 127.0.0.1 --port 5058 > full/server.log 2>&1 &
sleep 6
./venv/bin/python - <<P
import json,requests
b='http://127.0.0.1:5058'; pw=open('$W/full/admin_pw').read().strip()
t=requests.post(b+'/login_user',json={'username':'paperadmin','password':pw}).json()['access_token']; h={'Authorization':'Bearer '+t}
import psycopg2
c=psycopg2.connect('postgresql://pulse@127.0.0.1:54340/pulse_full').cursor()
c.execute("select m.id, coalesce(array_length(m.vertices,1),0), (select count(*) from ep_map_points p where p.map_id=m.id) from epmaps m order by m.id") if False else None
P
/usr/local/bin/docker exec softx_r2_pg psql -U pulse -d pulse_full -Atc "select 'studies',count(*) from studies union all select 'maps',count(*) from epmaps union all select 'points',count(*) from ep_map_points" ; /usr/local/bin/docker exec softx_r2_pg psql -U pulse -d pulse_full -Atc "\dt" | cut -d'|' -f2 | tr '\n' ' '
ls full/waveforms | head -3; find full/waveforms -name '*.parquet' | wc -l; du -sh full/waveforms | cut -f1

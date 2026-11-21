#!/bin/zsh
# Section 3.1 with release 0.7.0: the same stored CARTO map retrieved by five interfaces.
# Each client prints the vertex and triangle counts it received; the web viewer and the
# notebook are driven by capture_browser_panels.py.
W=${PULSE_EP_REPEAT_WORK:?scratch directory holding the checkout as pulse-ep/ and its venv/}
S=${PULSE_EP_FIRST_SUBMISSION_SCRIPTS:?revision/scripts of the supplementary archive of the first submission}
cd $W
./venv/bin/python $S/prepare_screenshot_apps.py --repo $W/pulse-ep --out $W/screens || exit 1
echo "== paraview"; /Applications/ParaView-6.1.1.app/Contents/bin/pvpython - <<P 2>&1 | tail -3
exec(open('$W/screens/paraview_scene.py').read())
from paraview import servermanager
d=servermanager.Fetch(OutputPort(src,0))
import paraview
print('PARAVIEW', paraview.__version__, d.GetNumberOfPoints(), d.GetNumberOfCells())
SaveScreenshot('$W/out/fig/paraview_offscreen.png', view, ImageResolution=[1600,1100])
P
echo "== R"; Rscript --vanilla $W/screens/pulse_ep_analysis.R 2>&1 | tail -2; rm -f Rplots.pdf
echo "== matlab"; /Applications/MATLAB_R2026a.app/bin/matlab -batch "run('$W/screens/pulse_ep_analysis.m'); exportgraphics(gcf,'$W/out/fig/matlab_offscreen.png','Resolution',150); disp(version)" 2>&1 | tail -4
echo "== python REST"; ./venv/bin/python - <<P
import json,requests
c=json.load(open('$W/screens/runtime.json'))
t=requests.post(c['base_url']+'/login_user',json={'username':c['username'],'password':c['password']}).json()['access_token']
m=requests.get(c['base_url']+'/get_mesh_data',params={'map_id':c['map_id'],'representation':'raw','scalar_name':'voltage_bipolar'},headers={'Authorization':'Bearer '+t}).json()['mesh_data']
print('PYTHON',len(m['vertices']),len(m['faces']))
P

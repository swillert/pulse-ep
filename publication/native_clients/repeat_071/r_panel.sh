#!/bin/zsh
# Panel C of Figure 2 with release 0.7.1: the R client's histogram, written by R's own png device.
W=${PULSE_EP_REPEAT_WORK:?}; S=${PULSE_EP_FIRST_SUBMISSION_SCRIPTS:?}
cd $W; rm -rf screens; mkdir screens
nohup ./venv/bin/python $S/clinical_screenshot_server.py --input "$1" --repo $W/pulse-ep --out $W/screens > out/screenshot_server3.log 2>&1 &
for i in $(seq 1 120); do [ -f screens/runtime.json ] && break; sleep 2; done
./venv/bin/python $S/prepare_screenshot_apps.py --repo $W/pulse-ep --out $W/screens
Rscript --vanilla -e "png('$W/out/fig/r_device.png', width=1600, height=1150, res=200); source('$W/screens/pulse_ep_analysis.R'); invisible(dev.off())" 2>&1 | tail -1
/Applications/ParaView-6.1.1.app/Contents/bin/pvpython - <<P 2>&1 | tail -1
exec(open('$W/screens/paraview_scene.py').read())
SaveScreenshot('$W/out/fig/paraview_view.png', view, ImageResolution=[1600,1000])
print('PARAVIEW saved')
P
/Applications/MATLAB_R2026a.app/bin/matlab -batch "run('$W/screens/pulse_ep_analysis.m'); set(gcf,'Position',[100 100 1100 800]); exportgraphics(gcf,'$W/out/fig/matlab_figure.png','Resolution',200)" 2>&1 | tail -2
touch screens/stop
./venv/bin/python - <<P
from PIL import Image
ims=[Image.open('$W/out/fig/'+n).convert('RGB') for n in ('paraview_view.png','matlab_figure.png','r_device.png')]
print([i.size for i in ims])
h=520; r=[i.resize((i.width*h//i.height,h)) for i in ims]
c=Image.new('RGB',(sum(i.width for i in r)+20,h),'white'); x=0
for i in r: c.paste(i,(x,0)); x+=i.width+10
c.save('$W/out/fig/panels_ABC_preview.png')
P

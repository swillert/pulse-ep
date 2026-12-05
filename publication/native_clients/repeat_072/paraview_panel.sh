#!/bin/zsh
# Panel A of Figure 2 with release 0.7.2: the ParaView source plugin, render view saved by ParaView.
W=${PULSE_EP_REPEAT_WORK:?}; S=${PULSE_EP_FIRST_SUBMISSION_SCRIPTS:?}
cd $W; rm -rf screens; mkdir screens
nohup ./venv/bin/python $S/clinical_screenshot_server.py --input "$1" --repo $W/pulse-ep --out $W/screens > out/screenshot_server4.log 2>&1 &
for i in $(seq 1 120); do [ -f screens/runtime.json ] && break; sleep 2; done
./venv/bin/python $S/prepare_screenshot_apps.py --repo $W/pulse-ep --out $W/screens
/Applications/ParaView-6.1.1.app/Contents/bin/pvpython - <<P 2>&1 | tail -1
exec(open('$W/screens/paraview_scene.py').read())
bar.TitleFontSize=8; bar.LabelFontSize=8; bar.ScalarBarLength=0.35; bar.WindowLocation='Lower Right Corner'
labelDisplay.FontSize=9
view.CameraParallelScale=view.CameraParallelScale*0.62; view.OrientationAxesVisibility=0
Render(); SaveScreenshot('$W/out/fig/paraview_view.png', view, ImageResolution=[1600,1000])
print('PARAVIEW saved')
P
touch screens/stop

#!/usr/bin/env bash
# 服务器：第七轮预览（片头 + 36 镜正片），GPU 1，4 个进程交错帧
set -e
R=~/repos/fuyang-normal-university-west-lake-3d-assets/16_V4写实宣传片模型与测试
O=~/xihu_v4_4k/optix-580/preview720_r7
BL=~/apps/blender-5.3.1-linux-x64/blender
PY=~/.conda/envs/pytorch/bin/python
mkdir -p $O && cd $O
for m in clay real; do
  $BL -b $R/晴天/西湖校区3D模型_V4_晴天.blend -P $R/公共资源/scripts/intro_v4.py -- --pass $m --out $R/晴天/_片头_$m.blend 2>&1 | grep -E "intro_v4:|Error|Traceback" 
done
$PY $R/公共资源/scripts/captions_v4.py intro_labels $R/晴天/_片头_real.labels.json $O/intro_labels 1280x720
$PY - <<'P'
O="/home/hipeson/xihu_v4_4k/optix-580/preview720_r7"
main=list(range(1,3600,2)); clay=list(range(1,330,2)); real=list(range(271,480,2))
for k in range(4):
    for nm,fr in (("main",main),("clay",clay),("real",real)):
        open(f"{O}/{nm}{k}.txt","w").write(",".join(map(str,fr[k::4])))
P
cat > run7.sh <<'R7'
#!/usr/bin/env bash
R=~/repos/fuyang-normal-university-west-lake-3d-assets/16_V4写实宣传片模型与测试
O=~/xihu_v4_4k/optix-580/preview720_r7
k=$1
r() { CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=1 ~/apps/blender-5.3.1-linux-x64/blender -b --factory-startup \
  -P $R/公共资源/scripts/render_v4.py -- "$1" "$2" --frame-list $(cat $3) --res 1280x720 --samples 32 --device OPTIX --gpu 0; }
echo "slot $k main start $(date -Is)" >> $O/run.log
r "$R/连续晴转雪/西湖校区3D模型_V4_连续晴转雪_120秒.blend" $O/frames $O/main$k.txt > $O/render_main$k.log 2>&1
echo "slot $k main exit $? $(date -Is)" >> $O/run.log
r "$R/晴天/_片头_clay.blend" $O/intro_clay $O/clay$k.txt > $O/render_clay$k.log 2>&1
echo "slot $k clay exit $? $(date -Is)" >> $O/run.log
r "$R/晴天/_片头_real.blend" $O/intro_real $O/real$k.txt > $O/render_real$k.log 2>&1
echo "slot $k real exit $? $(date -Is)" >> $O/run.log
R7
for k in 0 1 2 3; do setsid nohup bash run7.sh $k > /dev/null 2>&1 < /dev/null & sleep 2; done
sleep 20; ps -eo args | grep -c "[b]lender -b --factory-startup"; nvidia-smi --query-gpu=index,memory.used --format=csv,noheader

#!/usr/bin/env bash
# 服务器：第七轮预览合成（15 fps 奇数帧）：片头（白模→实景交叉淡化 + 楼名标注）+ 正片（烧楼名字幕）+ 配乐
set -e
export PATH=~/apps/xihu-v4-ffmpeg-verified/bin:$PATH
R=~/repos/fuyang-normal-university-west-lake-3d-assets/16_V4写实宣传片模型与测试
O=~/xihu_v4_4k/optix-580/preview720_r7
cd $O
echo "main $(ls frames/*.png | wc -l) clay $(ls intro_clay/*.png | wc -l) real $(ls intro_real/*.png | wc -l)"
[ "$(ls frames/*.png | wc -l)" -eq 1800 ] && [ "$(ls intro_clay/*.png | wc -l)" -eq 165 ] && [ "$(ls intro_real/*.png | wc -l)" -eq 105 ]
X="-c:v libx264 -pix_fmt yuv420p -crf 18 -preset medium"
ffmpeg -loglevel error -y -framerate 15 -pattern_type glob -i 'frames/*.png' $X main.mp4
~/.conda/envs/pytorch/bin/python "$R/公共资源/scripts/captions_v4.py" burn main.mp4 main_cap.mp4
ffmpeg -loglevel error -y -framerate 15 -pattern_type glob -i 'intro_clay/*.png' -framerate 15 -pattern_type glob -i 'intro_real/*.png' \
  -framerate 30 -i 'intro_labels/%04d.png' -filter_complex \
  "[0][1]xfade=transition=fade:offset=9:duration=2,format=yuv420p[x];[2]fps=15,format=rgba[l];[x][l]overlay=0:0:shortest=1,format=yuv420p[v]" \
  -map "[v]" $X intro.mp4
ffmpeg -loglevel error -y -i intro.mp4 -i main_cap.mp4 -i "$R/测试视频/V4_试听音轨_A01配乐_A02风声.wav" -filter_complex \
  "[0:v][1:v]concat=n=2:v=1:a=0[v]" -map "[v]" -map 2:a $X -c:a aac -b:a 192k -shortest "V4_全片预览_720p_15fps_第七轮.mp4"
ffprobe -v error -show_entries format=duration,size -of csv=p=0 "V4_全片预览_720p_15fps_第七轮.mp4"

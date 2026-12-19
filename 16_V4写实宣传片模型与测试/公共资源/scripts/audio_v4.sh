#!/usr/bin/env bash
# V4 试听音轨（不是终版母带）：按 15_V4宣传片制作执行包/10_音乐与后期节奏.md
#   音乐 A01 Wholesome – Kevin MacLeod（CC BY 4.0，需署名）取 0–120 s：片头 3 s 淡入，45–52 s 柔化到 −4 dB，
#   62–70 s 回升（70 s 雪景主旋律），115–120 s 淡出；整体响度 −16 LUFS。
#   环境声 A02 风声（CC0）从 53 s 初雪起轻起，60–70 s 渐升，雪后保持低音量；响度 −30 LUFS（比音乐低 14 dB）。
# 第七轮：正片前加 16 s 片头（intro_v4.py），音乐从片头第 0 s 开始、取 0–136 s，上面各节点整体后移 INTRO 秒；风声同样后移。
# 第八轮：片头 14 s、正片 122 s（多 2 s 片尾余韵），总长 136 s，最后 6 s 淡出。转阴落雪段音乐退得更深：45–52 s 降到 −7 dB，
#   同时渐渐加低通（1.8 kHz），52–62 s 保持，让风声和落雪的安静浮出来；62–70 s 音量和高频一起回来，70 s 雪后全景时恢复。
# 输出：48 kHz 立体声 WAV + 片头片尾字幕 SRT。用法：bash audio_v4.sh <输出目录> [片头秒数，默认 14]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
A="$REPO/15_V4宣传片制作执行包/06_音乐与环境声"
OUT="${1:-$HERE/../../测试视频}"
I="${2:-14}"
T=$((122 + I))
mkdir -p "$OUT"
ffmpeg -y -loglevel error \
  -i "$A/A01_备用配乐_Wholesome.ogg" -i "$A/A02_备用氛围声_风声.ogg" -filter_complex "
[0:a]atrim=0:$T,asetpts=PTS-STARTPTS,aresample=48000,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,
 volume='if(lt(t-$I,45),1,if(lt(t-$I,52),1-0.55*(t-$I-45)/7,if(lt(t-$I,62),0.45,if(lt(t-$I,70),0.45+0.55*(t-$I-62)/8,1))))':eval=frame,
 afade=t=in:st=0:d=3,afade=t=out:st=$((T - 6)):d=6,asplit=2[md][ml];
[ml]lowpass=f=1800,volume='if(lt(t-$I,46),0,if(lt(t-$I,52),(t-$I-46)/6,if(lt(t-$I,62),1,if(lt(t-$I,70),1-(t-$I-62)/8,0))))':eval=frame[mlp];
[md]volume='1-if(lt(t-$I,46),0,if(lt(t-$I,52),(t-$I-46)/6,if(lt(t-$I,62),1,if(lt(t-$I,70),1-(t-$I-62)/8,0))))':eval=frame[mdr];
[mdr][mlp]amix=inputs=2:duration=first:normalize=0[m];
[1:a]atrim=0:67,asetpts=PTS-STARTPTS,aresample=48000,loudnorm=I=-30:TP=-6:LRA=11,aresample=48000,
 volume='if(lt(t,7),0.3+0.7*t/12,if(lt(t,17),0.3+0.7*min(1,t/12),if(lt(t,22),1-0.5*(t-17)/5,0.5)))':eval=frame,
 afade=t=in:st=0:d=2,afade=t=out:st=62:d=5,adelay=$(((53 + I) * 1000))|$(((53 + I) * 1000))[w];
[m][w]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89[o]" \
  -map "[o]" -c:a pcm_s16le -ac 2 "$OUT/V4_试听音轨_A01配乐_A02风声.wav"
ts() { printf "%02d:%02d:%02d,%03d" $(($1 / 3600000)) $(($1 / 60000 % 60)) $(($1 / 1000 % 60)) $(($1 % 1000)); }
ms=$((I * 1000))
cat > "$OUT/V4_片头片尾字幕.srt" <<EOF
1
$(ts $((800 + ms))) --> $(ts $((5400 + ms)))
晴雪之间 · 阜阳师范大学西湖校区
三维重建 · 非实景拍摄

2
$(ts $((114000 + ms))) --> $(ts $((121600 + ms)))
三维校园重建 · 非实景拍摄
配乐：Wholesome – Kevin MacLeod (incompetech.com) · CC BY 4.0
EOF
ffmpeg -hide_banner -i "$OUT/V4_试听音轨_A01配乐_A02风声.wav" -af ebur128=framelog=quiet -f null - 2>&1 | grep -A3 "Integrated loudness" || true

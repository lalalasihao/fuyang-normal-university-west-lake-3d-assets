#!/usr/bin/env bash
# V4 在 Mac（Apple 芯片，Cycles + Metal）上渲染预览、测试视频和 4K 正式片。
# 兼容 macOS 自带的 bash 3.2。所有渲染帧写到仓库外的 OUT 目录，整理后的 JPG / MP4 才进仓库。
#
#   bash render_mac_v4.sh check              # 机器、Blender 版本、Metal 设备、ffmpeg、Pillow
#   bash render_mac_v4.sh bench [SPP]        # 6 个代表性 4K 帧的性能测试（默认 128 spp）
#   bash render_mac_v4.sh stills [SPP]       # 晴天 27 张 + 雪天 27 张 1920×1080 预览（默认 128 spp）
#   bash render_mac_v4.sh weather [SPP]      # 7 张天气变化关键帧（图书馆固定机位，1080p）
#   bash render_mac_v4.sh fml [SPP]          # 26 镜首/中/尾 78 帧（960×540，默认 32 spp）
#   bash render_mac_v4.sh seam [SPP]         # S11/S12 衔接测试，第 1321–1380 帧（1080p，默认 64 spp）
#   bash render_mac_v4.sh test20 [SPP]       # 20 秒晴转雪测试，第 1501–2100 帧（1080p，默认 64 spp）
#   bash render_mac_v4.sh animatic [SPP] [STEP]  # 低清全片 854×480（默认 16 spp，STEP=1 逐帧；2 = 隔帧）
#   bash render_mac_v4.sh previews           # 依次跑 stills weather fml seam test20 animatic，最后 post
#   bash render_mac_v4.sh post               # 整理进仓库：预览图、拼图、联系表、对照图、MP4、闪烁检查、耗时、SHA256SUMS
#   bash render_mac_v4.sh sums               # 只重新生成 16 目录的 SHA256SUMS
#   ---- 下面三项只在样片审核通过后运行 ----
#   bash render_mac_v4.sh shot S05 [SPP]     # 4K 渲染一个镜头（断点续渲）
#   bash render_mac_v4.sh all [SPP]          # 4K 渲染全部 26 镜 3600 帧（断点续渲）
#   bash render_mac_v4.sh encode             # 4K + 1080p MP4（AUDIO=配乐 wav 可选）
#
# 环境变量：BLENDER（默认 /Applications/Blender.app/Contents/MacOS/Blender）、OUT（默认 ~/xihu_v4_render）、
#          DEVICE（默认 METAL，可设 CPU）、PY（整理用的 python3，需要 Pillow 和 numpy）。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SELF="$HERE/$(basename "$0")"
V4="$(cd "$HERE/../.." && pwd)"
SUN="$V4/晴天/西湖校区3D模型_V4_晴天.blend"
SNOW="$V4/雪天/西湖校区3D模型_V4_雪天.blend"
CON="$V4/连续晴转雪/西湖校区3D模型_V4_连续晴转雪_120秒.blend"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
OUT="${OUT:-$HOME/xihu_v4_render}"
DEVICE="${DEVICE:-METAL}"
PY="${PY:-python3}"
LOG="$V4/日志/Mac渲染"
mkdir -p "$OUT" "$LOG"
VIEWS=panorama,north_gate,jingxing,library,duxing,gongxing,south_gate,close_north_gate,close_jingxing,close_library,close_south_gate,close_zhengxing,close_gongxing,close_duxing
MID=S03,S04,S05,S06,S07,S08,S09,S10,S13,S14,S15,S23,S24
ALL=$(seq -f "S%02g" 1 26 | paste -sd, -)
cmd="${1:-check}"

r() {   # $1 = blend，其余参数传给 render_v4.py；--resume 让中断后重跑时跳过已有帧
  local b="$1"; shift
  "$BLENDER" -b --factory-startup --python-exit-code 1 -P "$HERE/render_v4.py" -- "$b" "$@" --device "$DEVICE" --resume
}
stamp() { date '+%Y-%m-%d %H:%M:%S'; }

case "$cmd" in
  check)
    {
      echo "date: $(stamp)"
      echo "machine: $(sysctl -n machdep.cpu.brand_string 2>/dev/null || uname -m)"
      echo "memory_GB: $(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1073741824 ))"
      { sw_vers 2>/dev/null || true; } | tr '\n' ' '; echo
      "$BLENDER" --version 2>/dev/null | head -1 || echo "blender: 找不到 $BLENDER"
      "$BLENDER" -b --factory-startup --python-expr 'import bpy
p=bpy.context.preferences.addons["cycles"].preferences
try:
    p.compute_device_type="METAL"
    p.refresh_devices()
    print("cycles METAL:", [d.name for d in p.devices if d.type=="METAL"] or "没有 Metal 设备")
except TypeError:
    print("cycles METAL: 这台机器的 Blender 不支持 Metal")' 2>/dev/null | grep '^cycles' || true
      ffmpeg -version 2>/dev/null | head -1 || echo "ffmpeg: 未安装（brew install ffmpeg）"
      "$PY" -c 'import PIL, numpy; print("Pillow", PIL.__version__, "numpy", numpy.__version__)' 2>/dev/null \
        || echo "Pillow/numpy: 未安装（$PY -m pip install pillow numpy）"
    } | tee "$LOG/mac_versions.txt"
    v=$("$BLENDER" --version 2>/dev/null | head -1 | awk '{print $2}')
    case "$v" in 5.[3-9]*|5.[1-9][0-9]*|[6-9].*) echo "Blender $v 可以打开 V4 工程（工程用 5.3.1 保存）";;
      *) echo "警告：Blender $v 低于 5.3，V4 工程用 5.3.1 保存，请装 5.3 或更新版本" >&2;; esac
    ;;
  bench)
    spp="${2:-128}"
    # 晴天高空 S02、晴天近景 S07、转阴 S13、降雪最大 S16、雪后近景 S20、雪后高空 S26
    r "$CON" "$OUT/bench" --frame-list 300,960,1560,1950,2700,3450 --res 3840x2160 --samples "$spp" \
      --prefix "bench_${spp}spp_" 2>&1 | tee "$LOG/bench_${spp}spp.log"
    "$PY" - "$OUT/bench/bench_${spp}spp_render_log.json" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1]))
t = [i["seconds"] for i in d["items"]]
m = sum(t) / len(t)
print(f"设备 {d['device']}，4K {d['samples']} spp：平均每帧 {m:.1f} 秒，最慢 {max(t):.1f} 秒")
print(f"按平均值估算 3600 帧约 {m * 3600 / 3600:.1f} 小时")
PYEOF
    ;;
  stills)
    spp="${2:-128}"
    r "$SUN" "$OUT/sun" --views "$VIEWS" --shot-mid "$MID" --res 1920x1080 --samples "$spp" 2>&1 | tee -a "$LOG/stills_sun.log"
    r "$SNOW" "$OUT/snow" --views "$VIEWS" --shot-mid "$MID" --res 1920x1080 --samples "$spp" 2>&1 | tee -a "$LOG/stills_snow.log"
    ;;
  weather)
    spp="${2:-128}"
    r "$CON" "$OUT/weather" --still-view library --frame-list 1350,1440,1590,1650,1800,1950,2100 \
      --res 1920x1080 --samples "$spp" 2>&1 | tee -a "$LOG/weather.log"
    ;;
  fml)
    spp="${2:-32}"
    r "$CON" "$OUT/fml" --shot-fml "$ALL" --res 960x540 --samples "$spp" 2>&1 | tee -a "$LOG/fml.log"
    ;;
  seam)
    spp="${2:-64}"
    r "$CON" "$OUT/seam" --frames 1321-1380 --res 1920x1080 --samples "$spp" 2>&1 | tee -a "$LOG/seam.log"
    ;;
  test20)
    spp="${2:-64}"
    r "$CON" "$OUT/test20" --frames 1501-2100 --res 1920x1080 --samples "$spp" 2>&1 | tee -a "$LOG/test20.log"
    ;;
  animatic)
    spp="${2:-16}"; step="${3:-1}"
    r "$CON" "$OUT/animatic" --frames "1-3600:$step" --res 854x480 --samples "$spp" 2>&1 | tee -a "$LOG/animatic.log"
    echo "$step" > "$OUT/animatic/STEP"
    ;;
  previews)
    for s in stills weather fml seam test20 animatic post; do bash "$SELF" "$s"; done
    ;;
  post)
    "$PY" -c 'import PIL, numpy' || { echo "先安装：$PY -m pip install pillow numpy" >&2; exit 1; }
    "$PY" "$HERE/organize_v4.py" "$OUT"
    T="$HERE/tools_v4.py"; V="$V4/测试视频"; A="$V/V4_试听音轨_A01配乐_A02风声.wav"
    mkdir -p "$V4/日志/闪烁检查" "$V4/日志/渲染耗时"
    if [ -d "$OUT/seam" ]; then
      "$PY" "$T" animatic "$OUT/seam" "$V/V4_S11-S12衔接测试_1080p_第1321-1380帧.mp4" 1
      "$PY" "$T" flicker "$OUT/seam" "$V4/日志/闪烁检查/S11-S12衔接_第1321-1380帧.json"
    fi
    if [ -d "$OUT/test20" ]; then
      "$PY" "$T" animatic "$OUT/test20" "$V/V4_晴转雪20秒测试_1080p_第1501-2100帧.mp4" 1 "" "$A" 50
      "$PY" "$T" flicker "$OUT/test20" "$V4/日志/闪烁检查/晴转雪20秒_第1501-2100帧.json"
    fi
    if [ -d "$OUT/animatic" ]; then
      step=$(cat "$OUT/animatic/STEP" 2>/dev/null || echo 1)
      # Mac 版 ffmpeg 通常没有 libass（subtitles 滤镜），所以先出无字幕片，再用 captions_v4.py 的 overlay 方式叠字幕
      "$PY" "$T" animatic "$OUT/animatic" "$OUT/_animatic_nocap.mp4" "$step" "" "$A" 0
      if [ -f "$V4/公共资源/字幕/V4_字幕.json" ]; then
        "$PY" "$HERE/captions_v4.py" burn "$OUT/_animatic_nocap.mp4" "$V/V4_全片低清分镜动画_480p_120秒.mp4"
      else
        cp "$OUT/_animatic_nocap.mp4" "$V/V4_全片低清分镜动画_480p_120秒.mp4"
      fi
    fi
    for d in bench sun snow weather fml seam test20 animatic; do
      for f in "$OUT/$d"/*render_log.json; do [ -f "$f" ] && cp "$f" "$V4/日志/渲染耗时/${d}_$(basename "$f")"; done
    done
    find "$V4" -type f -size +95M -print | sed 's/^/超过 95 MB，不能提交：/' || true
    bash "$SELF" sums
    ;;
  sums)   # 16 目录全部文件的 SHA256
    if command -v shasum >/dev/null; then H="shasum -a 256"; else H="sha256sum"; fi
    ( cd "$V4" && find . -type f ! -name SHA256SUMS ! -name .DS_Store ! -name '*.blend1' ! -path '*/__pycache__/*' -print0 \
        | sort -z | xargs -0 $H > SHA256SUMS && echo "SHA256SUMS：$(wc -l < SHA256SUMS) 个文件" )
    ;;
  shot)
    sid="$2"; spp="${3:-128}"
    rng=$("$PY" -c 'import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
s=next(x for x in d["shots"] if x["id"]==sys.argv[2]); print("%d-%d" % (s["start_frame"], s["end_frame"]))' \
      "$V4/公共资源/相机轨迹/V4_实际相机轨迹_分镜汇总.json" "$sid")
    r "$CON" "$OUT/4K/$sid" --frames "$rng" --res 3840x2160 --samples "$spp" 2>&1 | tee -a "$LOG/4K_$sid.log"
    ;;
  all)
    spp="${2:-128}"
    for i in $(seq -w 1 26); do bash "$SELF" shot "S$i" "$spp"; done
    ;;
  encode)
    OUT="$OUT/4K" bash "$HERE/render_server_v4.sh" encode
    ;;
  *) echo "unknown command $cmd" >&2; exit 2 ;;
esac

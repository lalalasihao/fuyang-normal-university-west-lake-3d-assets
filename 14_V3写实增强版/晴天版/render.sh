#!/usr/bin/env bash
# 阜阳师范大学西湖校区 V3 写实增强版 —— 晴天版 服务器渲染脚本（无图形界面 Linux）
# Cycles + OptiX；默认只用 GPU 1（不占用跑科研任务的 GPU 0）；支持单帧测试、分段渲染、断点续渲、FFmpeg 合成。
# 用法见  ./render.sh --help
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BLEND="$HERE/西湖校区3D模型_V3_晴天版.blend"
BLENDER="${BLENDER:-blender}"
OUT="$HERE/render_output"
GPUS="1"                 # 用哪几张卡：1 = 只用 GPU 1；0,1 = 两张卡各渲一半帧
DEVICE="OPTIX"           # OPTIX / CUDA / CPU
START=1; END=1980        # 动画起止帧（30 帧/秒，66 秒，9 个镜头）
FPS=30
RES="3840x2160"          # 4K UHD
SAMPLES=256
TEST_FRAME=""
DO_RENDER=1; DO_ENCODE=1
CODEC="h264"             # h264 / h265
CRF=16

usage() {
cat <<'TXT'
用法: ./render.sh [选项]

  --test N            只渲染第 N 帧，存到 render_output/test/，用来先看效果和测速度
  --start N --end M   分段渲染第 N–M 帧（默认 1–1980）
  --shot 编号          只渲染一个镜头，例如 --shot 02（镜头表见下）
  --clip              只渲染 10 秒验收片段（第 151–450 帧：北门外推近 → 穿过北门看景行楼）
  --gpus 1            只用 GPU 1（默认）
  --gpus 0,1          两张卡同时渲染（GPU 0 渲奇数帧、GPU 1 渲偶数帧，互不重复）
  --device OPTIX      OPTIX（默认）、CUDA 或 CPU
  --samples N         每像素采样数（默认 256，开启自适应采样和 OptiX 降噪；树叶多的镜头低于 128 容易闪烁）
  --res WxH           分辨率（默认 3840x2160）
  --out DIR           输出目录（默认 ./render_output）
  --blender PATH      Blender 可执行文件（默认 PATH 里的 blender，或环境变量 BLENDER）
  --encode-only       不渲染，只把已有帧合成视频
  --no-encode         只渲染帧，不合成视频
  --codec h264|h265   视频编码（默认 h264），--crf N 画质（默认 16，越小越清晰）

镜头表（30 帧/秒，镜头之间硬切）：
  01 北门外推近        1–240      02 穿过北门看景行楼  241–450    03 景行楼侧移升高   451–660
  04 中轴线推向正行楼  661–900    05 逸夫图书馆        901–1110   06 南门             1111–1320
  07 笃行楼环绕        1321–1530  08 躬行楼组团        1531–1740  09 全景拉远         1741–1980

断点续渲：直接再次运行同样的命令。已渲染完成的帧会跳过；上次中断时留下的空白占位帧会先被删掉重渲。
TXT
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --test) TEST_FRAME="$2"; shift 2;;
    --start) START="$2"; shift 2;;
    --clip) START=151; END=450; shift;;
    --shot)
      case "$2" in
        01|1) START=1; END=240;; 02|2) START=241; END=450;; 03|3) START=451; END=660;;
        04|4) START=661; END=900;; 05|5) START=901; END=1110;; 06|6) START=1111; END=1320;;
        07|7) START=1321; END=1530;; 08|8) START=1531; END=1740;; 09|9) START=1741; END=1980;;
        *) echo "镜头编号应为 01–09"; exit 1;;
      esac; shift 2;;
    --end) END="$2"; shift 2;;
    --gpus) GPUS="$2"; shift 2;;
    --device) DEVICE="${2^^}"; shift 2;;
    --samples) SAMPLES="$2"; shift 2;;
    --res) RES="$2"; shift 2;;
    --out) OUT="$2"; shift 2;;
    --blender) BLENDER="$2"; shift 2;;
    --encode-only) DO_RENDER=0; shift;;
    --no-encode) DO_ENCODE=0; shift;;
    --codec) CODEC="$2"; shift 2;;
    --crf) CRF="$2"; shift 2;;
    -h|--help) usage; exit 0;;
    *) echo "未知选项: $1"; usage; exit 1;;
  esac
done

RES_X="${RES%x*}"; RES_Y="${RES#*x}"
mkdir -p "$OUT/frames" "$OUT/logs" "$OUT/test"
OUT="$(cd "$OUT" && pwd)"

# ---------------------------------------------------------------- 设备和渲染参数（每个 Blender 进程启动时执行）
SETUP="$OUT/logs/server_setup.py"
cat > "$SETUP" <<PY
import bpy
sc = bpy.context.scene
device = "$DEVICE"
sc.render.engine = "CYCLES"
sc.render.resolution_x, sc.render.resolution_y = $RES_X, $RES_Y
sc.render.resolution_percentage = 100
sc.render.fps = $FPS
sc.cycles.samples = $SAMPLES
sc.cycles.use_adaptive_sampling = True
sc.cycles.use_denoising = True
sc.render.use_persistent_data = True          # 动画逐帧复用场景数据，省去每帧重建
sc.render.compositor_device = "CPU"           # 合成器（远景雾化）走 CPU，无图形界面服务器也能用
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGB"
sc.render.image_settings.color_depth = "8"
sc.render.use_overwrite = False               # 镜头表（30 帧/秒，镜头之间硬切）：
  01 北门外推近        1–240      02 穿过北门看景行楼  241–450    03 景行楼侧移升高   451–660
  04 中轴线推向正行楼  661–900    05 逸夫图书馆        901–1110   06 南门             1111–1320
  07 笃行楼环绕        1321–1530  08 躬行楼组团        1531–1740  09 全景拉远         1741–1980

断点续渲：已存在的帧不重渲
sc.render.use_placeholder = True              # 开始渲染某帧时先放占位文件
sc.cycles.use_animated_seed = False           # 固定噪点种子，降噪后逐帧更稳定，减少闪烁
if device == "CPU":
    sc.cycles.device = "CPU"
else:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = device
    prefs.refresh_devices()
    gpus = [d for d in prefs.devices if d.type == device]
    if not gpus:
        raise SystemExit(f"没有找到 {device} 设备：请检查 NVIDIA 驱动、CUDA_VISIBLE_DEVICES，或改用 --device CUDA")
    for d in prefs.devices:
        d.use = d.type == device
    sc.cycles.device = "GPU"
    try:
        sc.cycles.denoiser = "OPTIX" if device == "OPTIX" else "OPENIMAGEDENOISE"
    except Exception:
        pass
    print("渲染设备:", [d.name for d in gpus])
print("分辨率", sc.render.resolution_x, "x", sc.render.resolution_y, "采样", sc.cycles.samples)
PY

[[ -f "$BLEND" ]] || { echo "找不到工程文件: $BLEND"; exit 1; }

run_blender() {   # $1 = GPU 编号（CPU 时忽略），其余为 Blender 参数
  local gpu="$1"; shift
  if [[ "$DEVICE" == "CPU" ]]; then
    "$BLENDER" -b "$BLEND" --python-exit-code 1 --python "$SETUP" "$@"
  else
    CUDA_VISIBLE_DEVICES="$gpu" "$BLENDER" -b "$BLEND" --python-exit-code 1 --python "$SETUP" "$@"
  fi
}

IFS=',' read -r -a GPU_LIST <<< "$GPUS"

# ---------------------------------------------------------------- 单帧测试
if [[ -n "$TEST_FRAME" ]]; then
  t0=$(date +%s)
  run_blender "${GPU_LIST[0]}" -o "$OUT/test/test_#####" -F PNG -x 1 -f "$TEST_FRAME" 2>&1 | tee "$OUT/logs/test_$TEST_FRAME.log"
  echo "单帧测试完成：第 $TEST_FRAME 帧，用时 $(( $(date +%s) - t0 )) 秒，图片在 $OUT/test/"
  exit 0
fi

# ---------------------------------------------------------------- 分段 / 续渲
if [[ $DO_RENDER -eq 1 ]]; then
  # 清掉上次中断留下的 0 字节占位帧（本脚本启动前没有渲染进程在写这个目录）
  find "$OUT/frames" -name '*.png' -size 0 -print -delete | sed 's/^/删除未完成的占位帧: /' || true
  n=${#GPU_LIST[@]}
  pids=()
  for i in "${!GPU_LIST[@]}"; do
    s=$(( START + i ))
    if [[ $s -gt $END ]]; then continue; fi
    log="$OUT/logs/render_gpu${GPU_LIST[$i]}_${START}-${END}.log"
    echo "GPU ${GPU_LIST[$i]}：渲染第 $s–$END 帧（每 $n 帧一张），日志 $log"
    run_blender "${GPU_LIST[$i]}" -o "$OUT/frames/#####" -F PNG -x 1 -s "$s" -e "$END" -j "$n" -a > "$log" 2>&1 &
    pids+=($!)
  done
  fail=0
  for p in "${pids[@]}"; do wait "$p" || fail=1; done
  [[ $fail -eq 0 ]] || { echo "有渲染进程出错，请看 $OUT/logs/ 下的日志；修好后重新运行同一命令即可续渲"; exit 1; }
fi

# ---------------------------------------------------------------- 检查帧是否齐全并合成视频
missing=0
for ((f=START; f<=END; f++)); do
  p=$(printf "%s/frames/%05d.png" "$OUT" "$f")
  if [[ ! -s "$p" ]]; then
    missing=$((missing+1))
    if [[ $missing -le 10 ]]; then echo "缺帧: $p"; fi
  fi
done
if [[ $missing -gt 0 ]]; then
  echo "第 $START–$END 帧中还缺 $missing 帧，先不合成视频。重新运行同一命令即可续渲。"
  exit 1
fi
echo "第 $START–$END 帧已全部渲染完成。"

if [[ $DO_ENCODE -eq 1 ]]; then
  command -v ffmpeg >/dev/null || { echo "未安装 ffmpeg：sudo apt install ffmpeg"; exit 1; }
  name="$(basename "$BLEND" .blend)_${RES}_${FPS}fps_${START}-${END}"
  if [[ "$CODEC" == "h265" ]]; then
    venc=(-c:v libx265 -preset slow -crf "$CRF" -tag:v hvc1)
  else
    venc=(-c:v libx264 -preset slow -crf "$CRF")
  fi
  ffmpeg -y -framerate "$FPS" -start_number "$START" -i "$OUT/frames/%05d.png" -frames:v $(( END - START + 1 )) \
         -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" "${venc[@]}" -pix_fmt yuv420p -movflags +faststart "$OUT/$name.mp4" \
    || { rm -f "$OUT/$name.mp4"; echo "FFmpeg 合成失败，帧文件都还在，可修正后用 --encode-only 重试"; exit 1; }
  echo "视频已生成：$OUT/$name.mp4"
  ( cd "$OUT" && sha256sum "$name.mp4" > "$name.mp4.sha256" )
fi

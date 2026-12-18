#!/usr/bin/env bash
# V4 宣传片服务器渲染（Cycles + OptiX，单卡）。不会结束或抢占任何已有 GPU 进程。
#
#   bash render_server_v4.sh check                  # 只检查：显卡、显存、占用进程、Blender / 驱动 / CUDA 版本
#   bash render_server_v4.sh bench [GPU] [SPP]      # 代表性帧性能测试（4K，默认 GPU1、128 spp）
#   bash render_server_v4.sh shot S05 [GPU] [SPP]   # 渲染一个镜头（断点续渲）
#   bash render_server_v4.sh all [GPU] [SPP]        # 渲染全部 26 镜 3600 帧（断点续渲）——需样片审核通过后再运行
#   bash render_server_v4.sh encode                 # 4K + 1080p MP4 无字幕母版 + 字幕版（可选配乐，见 AUDIO 变量）
#
# 环境变量：BLENDER=blender 可执行文件；OUT=输出目录（默认 ../../测试视频/4K_正式渲染）；FORMAT=PNG|EXR；
#          FORCE=1 允许在有其他进程的卡上渲染（默认拒绝）；MIN_FREE_GIB=显存下限（默认 18）
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
V4="$(cd "$HERE/../.." && pwd)"
BLEND="${BLEND:-$V4/连续晴转雪/西湖校区3D模型_V4_连续晴转雪_120秒.blend}"
BLENDER="${BLENDER:-blender}"
OUT="${OUT:-$V4/测试视频/4K_正式渲染}"
FORMAT="${FORMAT:-PNG}"
MIN_FREE_GIB="${MIN_FREE_GIB:-18}"
LOG="$V4/日志"
mkdir -p "$OUT" "$LOG"
cmd="${1:-check}"

versions() {
  {
    echo "date: $(date -Is)"
    echo "host: $(hostname)"
    "$BLENDER" --version 2>/dev/null | head -3 || echo "blender: not found ($BLENDER)"
    nvidia-smi --query-gpu=index,name,driver_version,memory.total,memory.used,utilization.gpu --format=csv || true
    nvidia-smi | grep -i "CUDA Version" || true
    nvcc --version 2>/dev/null | tail -1 || true
    ffmpeg -version 2>/dev/null | head -1 || true
  } | tee "$LOG/server_versions.txt"
}

gpu_ok() {   # $1 = nvidia-smi 序号
  local g="$1" used total free procs
  read -r used total < <(nvidia-smi -i "$g" --query-gpu=memory.used,memory.total --format=csv,noheader,nounits | tr -d ',')
  free=$(( (total - used) / 1024 ))
  procs=$(nvidia-smi -i "$g" --query-compute-apps=pid,process_name,used_memory --format=csv,noheader || true)
  echo "GPU$g: used ${used} MiB / ${total} MiB, free ≈ ${free} GiB"
  [ -n "$procs" ] && echo "  正在运行的进程：" && echo "$procs" | sed 's/^/    /'
  if [ -n "$procs" ] && [ "${FORCE:-0}" != "1" ]; then
    echo "GPU$g 上有其他任务，未渲染（不会结束这些进程）。换一张空闲卡，或确认后用 FORCE=1。" >&2
    return 1
  fi
  if [ "$free" -lt "$MIN_FREE_GIB" ]; then
    echo "GPU$g 空闲显存 ${free} GiB < ${MIN_FREE_GIB} GiB，未渲染。注意两张卡的显存不会合并。" >&2
    return 1
  fi
}

run() {   # $1 = GPU，其余参数传给 render_v4.py
  local g="$1"; shift
  gpu_ok "$g"
  CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="$g" \
    "$BLENDER" -b --factory-startup -P "$HERE/render_v4.py" -- "$BLEND" "$@" --device OPTIX --gpu 0
}

shot_range() {   # 从分镜 JSON 读出镜头帧范围
  python3 - "$1" <<'EOF'
import json, sys, os
p = os.path.join(os.path.dirname(os.environ.get("V4", ".")), "15_V4宣传片制作执行包", "02_相机分镜参数.json")
d = json.load(open(p, encoding="utf-8"))
s = next(x for x in d["shots"] if x["id"] == sys.argv[1])
print(f'{s["start_frame"]}-{s["end_frame"]}')
EOF
}
export V4

case "$cmd" in
  check)
    versions
    for g in $(nvidia-smi --query-gpu=index --format=csv,noheader); do gpu_ok "$g" || true; done
    ;;
  bench)
    g="${2:-1}"; spp="${3:-128}"
    versions
    # 代表性帧：晴天高空 S02、晴天近景 S07、转阴 S13、降雪最大 S16、雪后近景 S20、雪后高空 S26
    run "$g" "$OUT/bench" --frame-list 300,960,1560,1950,2700,3450 --res 3840x2160 --samples "$spp" \
      --prefix "bench_${spp}spp_" 2>&1 | tee "$LOG/bench_${spp}spp.log"
    python3 - "$OUT/bench/bench_${spp}spp_render_log.json" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
t = [i["seconds"] for i in d["items"]]
m = sum(t) / len(t)
print(f"平均每帧 {m:.1f} s → 3600 帧约 {m*3600/3600:.1f} 小时（单卡）")
EOF
    ;;
  shot)
    sid="$2"; g="${3:-1}"; spp="${4:-128}"
    r=$(shot_range "$sid")
    ext=""; [ "$FORMAT" = "EXR" ] && ext="--exr"
    run "$g" "$OUT/$sid" --frames "$r" --res 3840x2160 --samples "$spp" --resume $ext 2>&1 | tee -a "$LOG/render_$sid.log"
    ;;
  all)
    g="${2:-1}"; spp="${3:-128}"
    for i in $(seq -w 1 26); do "$0" shot "S$i" "$g" "$spp"; done
    ;;
  encode)
    # 所有镜头帧按帧号排好后编码。AUDIO 为空则无声；配乐 A01 为 CC BY 4.0，需在片尾和说明中署名。
    list="$OUT/frames.txt"; : > "$list"
    for i in $(seq -w 1 26); do for f in "$OUT/S$i"/*.png; do echo "file '$f'" >> "$list"; echo "duration 0.0333333" >> "$list"; done; done
    a=(); [ -n "${AUDIO:-}" ] && a=(-i "$AUDIO" -c:a aac -b:a 256k -shortest)
    ffmpeg -y -f concat -safe 0 -i "$list" "${a[@]}" -r 30 -c:v libx265 -preset slow -crf 16 -pix_fmt yuv420p10le \
      -tag:v hvc1 "$OUT/西湖校区_V4_晴雪之间_4K_30fps.mp4"
    ffmpeg -y -i "$OUT/西湖校区_V4_晴雪之间_4K_30fps.mp4" -vf scale=1920:1080:flags=lanczos -c:v libx264 -preset slow \
      -crf 18 -pix_fmt yuv420p -c:a copy "$OUT/西湖校区_V4_晴雪之间_1080p_30fps.mp4"
    # 字幕版（片名、楼名、片尾说明）：上面两个是无字幕母版。字幕图已在仓库（公共资源/字幕/），只需要 python3 标准库
    if [ -f "$V4/公共资源/字幕/V4_字幕.json" ]; then
      python3 "$HERE/captions_v4.py" burn "$OUT/西湖校区_V4_晴雪之间_4K_30fps.mp4" "$OUT/西湖校区_V4_晴雪之间_4K_30fps_字幕版.mp4"
      python3 "$HERE/captions_v4.py" burn "$OUT/西湖校区_V4_晴雪之间_1080p_30fps.mp4" "$OUT/西湖校区_V4_晴雪之间_1080p_30fps_字幕版.mp4"
    fi
    ;;
  *) echo "unknown command $cmd" >&2; exit 2 ;;
esac

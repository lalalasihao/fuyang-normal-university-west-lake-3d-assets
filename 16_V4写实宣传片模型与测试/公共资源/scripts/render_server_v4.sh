#!/usr/bin/env bash
# V4 宣传片服务器渲染（Cycles + OptiX，单卡，可在同一张卡上并行多个 Blender 进程）。不会结束或抢占任何已有 GPU 进程。
# 第八轮：14 s 片头（420 帧）+ 28 镜正片 122 s（3660 帧），全片 136 s、30 fps。
#
#   bash render_server_v4.sh check                  # 只检查：显卡、显存、占用进程、Blender / 驱动 / CUDA 版本
#   bash render_server_v4.sh bench [GPU] [SPP]      # 代表性帧性能测试（4K，默认 GPU1、128 spp）
#   bash render_server_v4.sh intro [GPU] [SPP]      # 片头：白模第 1–270 帧 + 实景第 181–420 帧 + 楼名标注图（断点续渲）
#   bash render_server_v4.sh shot C05 [GPU] [SPP]   # 渲染正片一个镜头 C01–C28（断点续渲）
#   bash render_server_v4.sh all [GPU] [SPP]        # 片头 + 全部 28 镜 3660 帧（断点续渲）——需样片审核通过后再运行
#   bash render_server_v4.sh status                 # 各段已渲帧数 / 应有帧数
#   bash render_server_v4.sh encode                 # 合成 4K + 1080p：无字幕母版、字幕版（片头标注 + 楼名字幕），带配乐
#
# 环境变量：BLENDER=blender 可执行文件；OUT=输出目录（默认 ../../测试视频/4K_正式渲染，建议放仓库外）；FORMAT=PNG|EXR；
#          FORCE=1 允许在有其他进程的卡上渲染（默认拒绝）；MIN_FREE_GIB=显存下限（默认 18）；
#          PY=带 Pillow 的 python（片头标注图要用，默认 python3）；AUDIO=配乐（默认仓库里第八轮 136 s 音轨，AUDIO=none 无声）
#          SLOTS=同一张卡上并行的 Blender 进程数（默认 1；帧按序号交错分给各进程，4K 每个进程约 5 GB 显存）；
#          BENCH_FRAMES=bench 用的帧号列表（逗号分隔）
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
V4="$(cd "$HERE/../.." && pwd)"
SELF=(bash "$HERE/$(basename "$0")")   # 子命令互相调用（不依赖可执行位和当前目录）
BLEND="${BLEND:-$V4/连续晴转雪/西湖校区3D模型_V4_连续晴转雪_120秒.blend}"
SUNNY="$V4/晴天/西湖校区3D模型_V4_晴天.blend"
BLENDER="${BLENDER:-blender}"
OUT="${OUT:-$V4/测试视频/4K_正式渲染}"
FORMAT="${FORMAT:-PNG}"
MIN_FREE_GIB="${MIN_FREE_GIB:-18}"
SLOTS="${SLOTS:-1}"
PY="${PY:-python3}"
AUDIO="${AUDIO:-$V4/测试视频/V4_试听音轨_A01配乐_A02风声.wav}"
SHOTS_JSON="$V4/公共资源/相机轨迹/V4_实际相机轨迹_分镜汇总.json"   # round8 recut 导出的 28 镜帧范围
INTRO_DIR="$V4/晴天"          # 片头工程必须和晴天工程同目录（贴图相对路径），渲完可删
LOG="$V4/日志"
RES=3840x2160
EXT=png; [ "$FORMAT" = "EXR" ] && EXT=exr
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

render_frames() {   # $1 = .blend，$2 = GPU，$3 = 输出目录，$4 = 帧号列表（逗号分隔），其余参数传给 render_v4.py
  # 在同一张卡上起 SLOTS 个 Blender 进程，帧按序号交错分配（第 k 个进程渲第 k, k+SLOTS, … 个），全部结束后返回。
  # 渲染中各进程的输出在 输出目录/.slotK.log（可 tail -f 看进度），结束后并入标准输出。
  local b="$1" g="$2" out="$3" list="$4"; shift 4
  local n="$SLOTS" k sub fails=0 pids=() suffix
  gpu_ok "$g"                      # 只在启动前检查一次（启动后卡上就是我们自己的进程了）
  mkdir -p "$out"
  trap 'kill "${pids[@]}" 2>/dev/null; exit 130' INT TERM   # 中断时只结束本脚本起的 Blender 进程
  for ((k = 0; k < n; k++)); do
    sub=$(tr ',' '\n' <<<"$list" | awk -v n="$n" -v k="$k" 'NF && (NR - 1) % n == k' | paste -sd, -)
    [ -n "$sub" ] || continue
    suffix=""; [ "$n" -gt 1 ] && suffix="_s$k"
    CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="$g" \
      "$BLENDER" -b --factory-startup -P "$HERE/render_v4.py" -- "$b" "$out" --frame-list "$sub" "$@" \
      --device OPTIX --gpu 0 --log-suffix "$suffix" > "$out/.slot$k.log" 2>&1 &
    pids+=($!)
    [ "$n" -gt 1 ] && sleep 3      # 错开加载场景的峰值
  done
  for k in "${!pids[@]}"; do wait "${pids[$k]}" || fails=$((fails + 1)); done
  trap - INT TERM
  for ((k = 0; k < n; k++)); do
    [ -f "$out/.slot$k.log" ] && sed "s/^/[s$k] /" "$out/.slot$k.log" && rm -f "$out/.slot$k.log"
  done
  [ "$fails" -eq 0 ] || { echo "$fails 个渲染进程异常退出（见上面的输出）" >&2; return 1; }
}
frames_of() { seq "$1" "$2" | paste -sd, -; }   # 起止帧 → 逗号分隔列表

shots() {   # 输出 “镜号 起始帧 结束帧”，每镜一行
  python3 - "$SHOTS_JSON" <<'EOF'
import json, sys
for s in json.load(open(sys.argv[1], encoding="utf-8"))["shots"]:
    print(s["id"], s["start_frame"], s["end_frame"])
EOF
}

count() { find "$1" -maxdepth 1 -name "*.$EXT" 2>/dev/null | wc -l | tr -d ' '; }
countpng() { find "$1" -maxdepth 1 -name "*.png" 2>/dev/null | wc -l | tr -d ' '; }

intro_blend() {   # $1 = clay|real：晴天工程或 intro_v4.py 比片头工程新时重新生成
  local ib="$INTRO_DIR/_片头_$1.blend"
  if [ ! -f "$ib" ] || [ "$SUNNY" -nt "$ib" ] || [ "$HERE/intro_v4.py" -nt "$ib" ]; then
    "$BLENDER" -b "$SUNNY" -P "$HERE/intro_v4.py" -- --pass "$1" --out "$ib" 2>&1 | tee "$LOG/intro_build_$1.log" \
      | grep -E "intro_v4:|Error|Traceback" || true
    [ -f "$ib" ] || { echo "片头工程没有生成：$ib（见 $LOG/intro_build_$1.log）" >&2; exit 1; }
  fi
}

case "$cmd" in
  check)
    versions
    for g in $(nvidia-smi --query-gpu=index --format=csv,noheader); do gpu_ok "$g" || true; done
    ;;
  bench)
    g="${2:-1}"; spp="${3:-128}"
    versions
    # 代表性帧（第八轮分镜）：C03 晴天景行楼、C08 南秀园横移、C14 转阴、C17 降雪最大、C22 雪后近景、C27 雪后高空
    bf="${BENCH_FRAMES:-300,960,1560,1950,2700,3450}"
    pre="bench_${spp}spp_${SLOTS}x_"
    rm -f "$OUT/bench/${pre}"*
    mon="$OUT/bench/${pre}vram.csv"; mkdir -p "$OUT/bench"
    nvidia-smi -i "$g" --query-gpu=timestamp,memory.used,utilization.gpu --format=csv,noheader,nounits -l 2 > "$mon" &
    mp=$!
    t0=$(date +%s)
    render_frames "$BLEND" "$g" "$OUT/bench" "$bf" --res "$RES" --samples "$spp" --prefix "$pre" \
      2>&1 | tee "$LOG/bench_${spp}spp_${SLOTS}x.log" || true
    t1=$(date +%s); kill "$mp" 2>/dev/null || true; wait "$mp" 2>/dev/null || true
    python3 - "$OUT/bench" "$pre" "$bf" $((t1 - t0)) "$SLOTS" "$mon" <<'EOF'
import glob, json, os, sys
d, pre, bf, wall, slots, mon = sys.argv[1], sys.argv[2], sys.argv[3].split(","), int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
items = [i for f in glob.glob(os.path.join(d, pre + "render_log*.json")) for i in json.load(open(f))["items"]]
done = [f for f in bf if os.path.exists(q := os.path.join(d, f"{pre}{int(f):04d}.png")) and os.path.getsize(q) > 0]
vram = [int(l.split(",")[1]) for l in open(mon) if l.count(",") >= 2] or [0]
m = sum(i["seconds"] for i in items) / max(1, len(items))
print(f"{slots} 个进程：{len(done)}/{len(bf)} 帧完成，墙钟 {wall} s，单帧平均渲染 {m:.1f} s，"
      f"吞吐 {wall / max(1, len(done)):.1f} s/帧 → 4170 帧约 {wall / max(1, len(done)) * 4170 / 3600:.1f} 小时；显存峰值 {max(vram)} MiB")
EOF
    ;;
  intro)
    g="${2:-1}"; spp="${3:-128}"
    ext=""; [ "$FORMAT" = "EXR" ] && ext="--exr"
    intro_blend clay; intro_blend real
    # 白模第 1–270 帧，实景第 181–420 帧：两段在 6–9 s 交叉淡化（encode 时做）
    render_frames "$INTRO_DIR/_片头_clay.blend" "$g" "$OUT/intro_clay" "$(frames_of 1 270)" --res "$RES" --samples "$spp" \
      --resume $ext 2>&1 | tee -a "$LOG/render_intro_clay.log"
    render_frames "$INTRO_DIR/_片头_real.blend" "$g" "$OUT/intro_real" "$(frames_of 181 420)" --res "$RES" --samples "$spp" \
      --resume $ext 2>&1 | tee -a "$LOG/render_intro_real.log"
    # 楼名标注：透明 PNG 序列 420 张，锚点投影来自实景片头工程
    lj="$INTRO_DIR/_片头_real.labels.json"
    if [ "$(countpng "$OUT/intro_labels")" -ne 420 ] || [ "$lj" -nt "$OUT/intro_labels" ]; then
      "$PY" "$HERE/captions_v4.py" intro_labels "$lj" "$OUT/intro_labels" "$RES"
    fi
    ;;
  shot)
    sid="${2:?镜号 C01–C28}"; g="${3:-1}"; spp="${4:-128}"
    r=$(shots | awk -v s="$sid" '$1==s{print $2" "$3}')
    [ -n "$r" ] || { echo "没有镜头 $sid（第八轮镜号是 C01–C28，见 $SHOTS_JSON）" >&2; exit 2; }
    ext=""; [ "$FORMAT" = "EXR" ] && ext="--exr"
    render_frames "$BLEND" "$g" "$OUT/$sid" "$(frames_of $r)" --res "$RES" --samples "$spp" --resume $ext \
      2>&1 | tee -a "$LOG/render_$sid.log"
    ;;
  all)
    g="${2:-1}"; spp="${3:-128}"
    "${SELF[@]}" intro "$g" "$spp"
    for sid in $(shots | awk '{print $1}'); do "${SELF[@]}" shot "$sid" "$g" "$spp"; done
    "${SELF[@]}" status
    ;;
  status)
    bad=0
    chk() { local n; n=$(count "$1"); printf '%-12s %5s / %5s\n' "$(basename "$1")" "$n" "$2"; [ "$n" -eq "$2" ] || bad=1; }
    chk "$OUT/intro_clay" 270; chk "$OUT/intro_real" 240
    n=$(countpng "$OUT/intro_labels"); printf '%-12s %5s / %5s\n' intro_labels "$n" 420; [ "$n" -eq 420 ] || bad=1
    tot=0
    while read -r sid a b; do chk "$OUT/$sid" $((b - a + 1)); tot=$((tot + $(count "$OUT/$sid"))); done < <(shots)
    echo "正片合计 $tot / 3660"
    [ "$bad" -eq 0 ] && echo "全部齐全" || { echo "还有缺帧" >&2; exit 1; }
    ;;
  encode)
    [ "$EXT" = "png" ] || { echo "encode 只接 PNG 帧（FORMAT=EXR 的帧需先调色转 PNG）" >&2; exit 2; }
    "${SELF[@]}" status
    a=(); amap=(); acodec=(-an)
    if [ "$AUDIO" != "none" ]; then
      [ -f "$AUDIO" ] || { echo "找不到配乐 $AUDIO（AUDIO=none 可出无声版）" >&2; exit 1; }
      a=(-i "$AUDIO"); amap=(-map 4:a); acodec=(-c:a aac -b:a 256k -shortest)
    fi
    # 输入：0 白模片头、1 实景片头、2 正片 C01–C28（目录名和帧号都按顺序，glob 排序即播放顺序）、3 片头标注、4 配乐
    ins=(-framerate 30 -pattern_type glob -i "$OUT/intro_clay/*.png"
         -framerate 30 -pattern_type glob -i "$OUT/intro_real/*.png"
         -framerate 30 -pattern_type glob -i "$OUT/C[0-9][0-9]/*.png"
         -framerate 30 -i "$OUT/intro_labels/%04d.png")
    F="format=yuv444p10le,settb=1/30"
    base="[0]$F[c];[1]$F[r];[c][r]xfade=transition=fade:offset=6:duration=3[i];[2]$F[m]"
    X265=(-c:v libx265 -preset slow -pix_fmt yuv420p10le -tag:v hvc1)
    M4K="$OUT/西湖校区_V4_晴雪之间_4K_30fps.mp4"
    S4K="$OUT/西湖校区_V4_晴雪之间_4K_30fps_字幕版.mp4"
    TMP="$OUT/_tmp_片头标注.mp4"
    # 1. 无字幕母版：片头（白模→实景 6–9 s 交叉淡化）+ 正片
    ffmpeg -y -loglevel warning -stats "${ins[@]}" "${a[@]}" -filter_complex "$base;[i][m]concat=n=2:v=1:a=0,format=yuv420p10le[v]" \
      -map "[v]" "${amap[@]}" "${X265[@]}" -crf 16 "${acodec[@]}" "$M4K"
    # 2. 字幕版：片头叠楼名标注（中间文件 CRF 10），再按片头 14 s 偏移烧楼名字幕、片名和片尾署名
    ffmpeg -y -loglevel warning -stats "${ins[@]}" "${a[@]}" -filter_complex \
      "$base;[3]format=rgba[l];[i][l]overlay=0:0:shortest=1,$F[il];[il][m]concat=n=2:v=1:a=0,format=yuv420p10le[v]" \
      -map "[v]" "${amap[@]}" "${X265[@]}" -crf 10 "${acodec[@]}" "$TMP"
    python3 "$HERE/captions_v4.py" burn "$TMP" "$S4K" 14
    rm -f "$TMP"
    # 3. 1080p H.264（由 4K 缩放）
    for s in "" "_字幕版"; do
      ffmpeg -y -loglevel warning -stats -i "$OUT/西湖校区_V4_晴雪之间_4K_30fps$s.mp4" -vf scale=1920:1080:flags=lanczos \
        -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy "$OUT/西湖校区_V4_晴雪之间_1080p_30fps$s.mp4"
    done
    cp "$V4/测试视频/V4_字幕.srt" "$OUT/西湖校区_V4_晴雪之间.srt"   # 发布用外挂字幕（时间已含片头 14 s）
    for f in "$OUT"/西湖校区_V4_晴雪之间_*.mp4; do
      echo "$(basename "$f")  $(ffprobe -v error -show_entries format=duration,size -of csv=p=0 "$f")"
    done
    ;;
  *) echo "unknown command $cmd" >&2; exit 2 ;;
esac

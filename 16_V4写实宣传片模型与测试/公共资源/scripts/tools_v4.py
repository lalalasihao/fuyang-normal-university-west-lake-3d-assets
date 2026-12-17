"""V4 后期小工具（Pillow + numpy + ffmpeg）。

  python tools_v4.py sheet <帧目录> <输出.jpg>                 # 26 镜 × 首/中/尾 联系表
  python tools_v4.py grid <输出.jpg> <列数> <图1> <图2> ...     # 普通拼图（带文件名标签）
  python tools_v4.py pair <左图> <右图> <输出.jpg> <左标签> <右标签>   # 对比图
  python tools_v4.py flicker <帧目录> <输出.json> [起-止]      # 相邻帧亮度差统计（闪烁检查）
  python tools_v4.py animatic <帧目录> <输出.mp4> <步长> [字幕.srt|''] [音频] [音频起始秒]   # 每 N 帧一张，重复成 30 fps
"""
import glob
import json
import os
import re
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FONT = os.path.join(REPO, "14_V3写实增强版", "公共资源", "fonts", "wqy-zenhei.ttc")


def font(sz):
    try:
        return ImageFont.truetype(FONT, sz)
    except OSError:
        return ImageFont.load_default()


def label(im, text, sz=22):
    d = ImageDraw.Draw(im)
    f = font(sz)
    x0, y0, x1, y1 = d.textbbox((0, 0), text, font=f)
    d.rectangle((0, 0, x1 - x0 + 12, y1 - y0 + 10), fill=(0, 0, 0))
    d.text((6, 4 - y0), text, font=f, fill=(255, 255, 255))
    return im


def grid(paths, cols, out, w=640, labels=None):
    ims = [Image.open(p).convert("RGB") for p in paths]
    h = int(w * ims[0].height / ims[0].width)
    rows = (len(ims) + cols - 1) // cols
    g = Image.new("RGB", (cols * w, rows * h), (20, 20, 20))
    for i, im in enumerate(ims):
        im = im.resize((w, h), Image.LANCZOS)
        label(im, (labels or [os.path.splitext(os.path.basename(p))[0] for p in paths])[i], max(14, w // 32))
        g.paste(im, ((i % cols) * w, (i // cols) * h))
    g.save(out, quality=88)


def sheet(d, out):
    fs = sorted(glob.glob(os.path.join(d, "S??_*_????.png")))
    by = {}
    for p in fs:
        m = re.match(r"(S\d\d)_(first|mid|last)_(\d{4})", os.path.basename(p))
        by.setdefault(m.group(1), {})[m.group(2)] = (p, int(m.group(3)))
    paths, labels = [], []
    for sid in sorted(by):
        for wch in ("first", "mid", "last"):
            p, f = by[sid][wch]
            paths.append(p)
            labels.append(f"{sid} {dict(first='首', mid='中', last='尾')[wch]} 帧{f} {f / 30:.1f}s")
    grid(paths, 6, out, 427, labels)


def pair(a, b, out, la, lb):
    A, B = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    B = B.resize(A.size, Image.LANCZOS)
    g = Image.new("RGB", (A.width * 2 + 8, A.height), (255, 255, 255))
    g.paste(label(A, la, A.width // 40), (0, 0))
    g.paste(label(B, lb, A.width // 40), (A.width + 8, 0))
    g.save(out, quality=90)


def flicker(d, out, rng=None):
    fs = sorted(glob.glob(os.path.join(d, "[0-9][0-9][0-9][0-9].png")))
    if rng:
        a, b = map(int, rng.split("-"))
        fs = [p for p in fs if a <= int(os.path.basename(p)[:4]) <= b]
    prev = None
    rows = []
    for p in fs:
        x = np.asarray(Image.open(p).convert("L"), np.float32)
        if prev is not None:
            dif = np.abs(x - prev[1])
            rows.append(dict(frame=int(os.path.basename(p)[:4]), mean_luma=round(float(x.mean()), 2),
                             d_mean=round(float(x.mean() - prev[1].mean()), 3), mad=round(float(dif.mean()), 3),
                             p99=round(float(np.percentile(dif, 99)), 2)))
        prev = (p, x)
    dm = [abs(r["d_mean"]) for r in rows]
    summ = dict(frames=len(fs), max_abs_mean_luma_step=max(dm) if dm else 0,
                mean_abs_mean_luma_step=round(sum(dm) / len(dm), 4) if dm else 0,
                worst=sorted(rows, key=lambda r: -abs(r["d_mean"]))[:10], rows=rows)
    json.dump(summ, open(out, "w"), ensure_ascii=False, indent=1)
    print({k: v for k, v in summ.items() if k not in ("rows",)})


def animatic(d, out, step, srt=None, audio=None, start=None):
    fs = sorted(glob.glob(os.path.join(d, "[0-9][0-9][0-9][0-9].png")))
    lst = out + ".txt"
    with open(lst, "w") as f:
        for p in fs:
            f.write(f"file '{os.path.abspath(p)}'\nduration {int(step) / 30:.6f}\n")
        f.write(f"file '{os.path.abspath(fs[-1])}'\n")
    vf = "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30,format=yuv420p"
    if srt:
        vf = (f"subtitles='{srt}':fontsdir='{os.path.dirname(FONT)}'"
              ":force_style='FontName=WenQuanYi Zen Hei,FontSize=18',scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30,format=yuv420p")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst]
    if audio:   # 从第 start 秒截取配乐，与画面对齐
        cmd += ["-ss", str(start or 0), "-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    subprocess.check_call(cmd + ["-vf", vf, "-c:v", "libx264", "-crf", "20", "-preset", "medium", out])
    os.remove(lst)


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "sheet":
        sheet(sys.argv[2], sys.argv[3])
    elif c == "grid":
        grid(sys.argv[4:], int(sys.argv[3]), sys.argv[2])
    elif c == "pair":
        pair(*sys.argv[2:7])
    elif c == "flicker":
        flicker(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    elif c == "animatic":
        x = sys.argv[5:] + [None] * 3
        animatic(sys.argv[2], sys.argv[3], sys.argv[4], x[0] or None, x[1] or None, x[2])

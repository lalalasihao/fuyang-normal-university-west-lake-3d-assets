"""V4 字幕：片头片名、楼名字幕（左下角，随镜头淡入淡出）、片尾说明。

  python captions_v4.py make                       # 由下方 CAPTIONS 生成 公共资源/字幕/*.png（3840×2160 透明图，需要 Pillow）
                                                    # 同时写 V4_字幕.json（时间表）和 测试视频/V4_字幕.srt（发布用字幕文件）
  python captions_v4.py burn <输入.mp4> <输出.mp4>   # 把字幕叠进视频（只用标准库 + ffmpeg 的 overlay/fade，不需要 libass）

字幕只标注已核实的楼名（09_补充核对资料/校门与楼宇定位核对说明.md、15 目录分镜表的 subject 栏）；
同一栋楼只在第一次出现时标注，晴转雪过渡段（S12–S16）和雪后重复镜头不再标，避免画面一直有字。
burn 先把 PNG 缩放到视频尺寸，所以 480p 分镜动画、1080p、4K 用同一套字幕图。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(V4)
FONT = os.path.join(REPO, "14_V3写实增强版", "公共资源", "fonts", "wqy-zenhei.ttc")
DIR = os.path.join(V4, "公共资源", "字幕")
TABLE = os.path.join(DIR, "V4_字幕.json")
SRT = os.path.join(V4, "测试视频", "V4_字幕.srt")
W, H = 3840, 2160
FPS = 30

# (镜头, 文字, 类型)。时间取镜头起止（分镜表 02_逐镜头执行表.csv）：楼名在切入后 0.5 s 淡入，切出前 0.4 s 淡出完毕
SHOTS = {"S02": (6, 10), "S04": (13, 17), "S06": (21, 25), "S07": (25, 29), "S08": (29, 33), "S09": (33, 37),
         "S10": (37, 41), "S11": (41, 50), "S23": (100, 105), "S24": (105, 110)}
NAMES = [("S02", "北门"), ("S04", "景行楼"), ("S06", "正行楼"), ("S07", "逸夫图书馆"), ("S08", "田径场"),
         ("S09", "追梦桥"), ("S10", "笃行楼"), ("S11", "南门"), ("S23", "躬行楼"), ("S24", "南操场")]
TITLE = (0.8, 5.4, ["晴雪之间", "阜阳师范大学西湖校区", "三维重建 · 非实景拍摄"])
CREDIT = (114.0, 119.5, ["三维校园重建 · 非实景拍摄",
                         "配乐：Wholesome – Kevin MacLeod（incompetech.com），CC BY 4.0"])


def _entries():
    out = [dict(id="title", start=TITLE[0], end=TITLE[1], lines=TITLE[2], kind="title", fade=0.8)]
    for sid, name in NAMES:
        a, b = SHOTS[sid]
        hold_end = min(b, a + 4.0) - 0.4          # S11 连续到 50 s，字只留 3.5 s 左右
        out.append(dict(id=f"name_{sid}", start=a + 0.5, end=hold_end, lines=[name], kind="name", fade=0.45))
    out.append(dict(id="credit", start=CREDIT[0], end=CREDIT[1], lines=CREDIT[2], kind="credit", fade=0.8))
    return out


def make():
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    os.makedirs(DIR, exist_ok=True)
    f = lambda s: ImageFont.truetype(FONT, s)
    rows = []
    for e in _entries():
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        if e["kind"] == "name":
            # 左下角：细横线 + 楼名，字距稍宽
            x, y = 240, H - 330
            d.rectangle((x, y, x + 120, y + 6), fill=(255, 255, 255, 235))
            fx = f(104)
            cx = x
            for ch in e["lines"][0]:
                d.text((cx, y + 40), ch, font=fx, fill=(255, 255, 255, 255))
                cx += d.textlength(ch, font=fx) + 18
        else:
            sizes = [176, 84, 52] if e["kind"] == "title" else [84, 50]
            gaps = [70, 52, 0] if e["kind"] == "title" else [44, 0]
            hs = [f(s).getbbox(t)[3] for t, s in zip(e["lines"], sizes)]
            y = (H - sum(hs) - sum(gaps[:len(hs) - 1])) // 2
            for t, s, g, h in zip(e["lines"], sizes, gaps, hs):
                tw = d.textlength(t, font=f(s))
                d.text(((W - tw) / 2, y), t, font=f(s), fill=(255, 255, 255, 255))
                y += h + g
        # 柔和投影 + 文字后面一片很淡的暗色晕染：雪地、白墙、天空上都看得清，又不像一个底框
        a = im.split()[3]
        bb = a.getbbox()
        scrim = Image.new("L", (W, H), 0)
        if bb:
            ds = ImageDraw.Draw(scrim)
            pad = (220, 160) if e["kind"] == "name" else (420, 200)
            ds.ellipse((bb[0] - pad[0], bb[1] - pad[1], bb[2] + pad[0], bb[3] + pad[1]),
                       fill=95 if e["kind"] != "title" else 70)
            scrim = scrim.filter(ImageFilter.GaussianBlur(150))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glow = a.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.8))
        sh.putalpha(Image.fromarray(__import__("numpy").maximum(__import__("numpy").asarray(scrim),
                                                                __import__("numpy").asarray(glow))))
        out = Image.alpha_composite(sh, im)
        p = os.path.join(DIR, e["id"] + ".png")
        out.save(p, optimize=True)
        rows.append(dict(e, png=os.path.relpath(p, DIR)))
    json.dump(rows, open(TABLE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(SRT, "w", encoding="utf-8") as fh:
        for i, e in enumerate(rows, 1):
            ts = lambda t: "%02d:%02d:%02d,%03d" % (t // 3600, t % 3600 // 60, int(t % 60), round(t % 1 * 1000))
            fh.write(f"{i}\n{ts(e['start'])} --> {ts(e['end'])}\n" + "\n".join(e["lines"]) + "\n\n")
    print("captions:", len(rows), "->", DIR)


def burn(src, dst):
    rows = json.load(open(TABLE, encoding="utf-8"))
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                     "stream=width,height:format=duration", "-of", "json", src])
    pj = json.loads(probe)
    vw, vh = pj["streams"][0]["width"], pj["streams"][0]["height"]
    dur = float(pj["format"]["duration"])
    rows = [r for r in rows if r["start"] < dur]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", src]
    chain, last = [], "0:v"
    for k, r in enumerate(rows, 1):
        a, b, fd = r["start"], min(r["end"], dur), r["fade"]
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{b + 0.1:.3f}", "-i", os.path.join(DIR, r["png"])]
        chain.append(f"[{k}:v]scale={vw}:{vh}:flags=lanczos,format=rgba,"
                     f"fade=t=in:st={a:.3f}:d={fd}:alpha=1,fade=t=out:st={b - fd:.3f}:d={fd}:alpha=1[c{k}]")
        chain.append(f"[{last}][c{k}]overlay=0:0:enable='between(t,{a:.3f},{b:.3f})'[v{k}]")
        last = f"v{k}"
    chain.append(f"[{last}]format=yuv420p[vout]")
    enc = ["-c:v", "libx264", "-crf", "18", "-preset", "medium"]
    if vh >= 2000:
        enc = ["-c:v", "libx265", "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1"]
        chain[-1] = f"[{last}]format=yuv420p10le[vout]"
    cmd += ["-filter_complex", ";".join(chain), "-map", "[vout]", "-map", "0:a?", "-c:a", "copy"] + enc + [dst]
    subprocess.check_call(cmd)
    print("burned", len(rows), "captions ->", dst)


if __name__ == "__main__":
    if sys.argv[1] == "make":
        make()
    elif sys.argv[1] == "burn":
        burn(sys.argv[2], sys.argv[3])

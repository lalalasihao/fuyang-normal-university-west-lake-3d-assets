"""V4 字幕：片头片名、楼名字幕（左下角，随镜头淡入淡出）、片尾说明。

  python captions_v4.py make                       # 由下方 CAPTIONS 生成 公共资源/字幕/*.png（3840×2160 透明图，需要 Pillow）
                                                    # 同时写 V4_字幕.json（时间表）和 测试视频/V4_字幕.srt（发布用字幕文件）
  python captions_v4.py burn <输入.mp4> <输出.mp4>   # 把字幕叠进视频（只用标准库 + ffmpeg 的 overlay/fade，不需要 libass）
  python captions_v4.py burn <全片.mp4> <输出.mp4> 14  # 第三个参数 = 正片在输入视频里的起始秒（全片含 14 s 片头时填 14）

字幕只标注已核实的楼名（09_补充核对资料/校门与楼宇定位核对说明.md、15 目录分镜表的 subject 栏）；
同一栋楼只在第一次出现时标注，晴转雪过渡段（S12–S16）和雪后重复镜头不再标，避免画面一直有字。
第五轮把 S13、S20、S21、S22 改拍新地点（汉风楼、南秀园、博雅东苑、体育馆），都是第一次出现，照常标注。
第七轮重排为 36 镜（round7_v4.py），楼名按新镜头时间重标；学院楼下面加一行小字写所在学院（学校官网「道路楼宇命名」页，
https://www.fynu.edu.cn/xywh1/dllymm.htm，个别学院在搬迁，正式发布前请学校核对）。谨园按官方平面图位置推定为扇形楼。
片头 16 s 另渲（intro_v4.py），字幕时间表仍以正片 0 s 起算；SRT 发布字幕整体加 INTRO 秒。
第八轮：分镜精简为 28 镜（round8_v4.py），片头缩到 14 s，正片 122 s。雪景里白字压在白雪上看不清：所有字幕后面的暗色晕染
加深加大（楼名左下角、片尾整条横带），学院小字放大到 62 px 并加细描边；字幕在镜头里多停一点（切入后 0.25 s 出、切出前 0.25 s 收完）。
片头标注按画面位置自动避让（框不压框、不压别的楼的圆点），更早出现、更久停留。
  python captions_v4.py intro_labels <片头.labels.json> <输出目录> <宽>x<高>   # 片头楼名标注的透明 PNG 序列（第 1–420 帧）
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
# 第八轮：镜头起止秒（round8_v4.SHOTS 的帧号 ÷ 30）
# 第九轮：C02+C03 是北门 → 景行楼一个连续长镜头（round9_v4.gate）：北门字幕只在门外特写段（第 166–255 帧），
#        景行楼字幕在穿过大门、正对景行楼之后（第 292 帧起）
SHOTS = {"C02": (5.5, 8.5), "C03": (9.75, 13.5), "C04": (13.5, 16.5), "C05": (16.5, 20), "C06": (20, 24),
         "C07": (24, 28), "C08": (28, 32.5), "C09": (32.5, 35.5), "C10": (35.5, 38.5), "C11": (38.5, 41.5),
         "C12": (41.5, 47.5), "C13": (47.5, 50.5), "C14": (50.5, 54), "C18": (66, 70), "C23": (90, 95),
         "C25": (100, 105), "C26": (105, 110)}
NAMES = [("C02", "北门"), ("C03", "景行楼", "外国语学院 · 法学院"), ("C04", "体育馆"), ("C05", "西操场"),
         ("C06", "正行楼", "行政办公综合楼"), ("C07", "逸夫图书馆"), ("C08", "南秀园"), ("C09", "追梦桥"),
         ("C10", "博雅西苑", "学生宿舍 · 信园食堂"), ("C11", "笃行楼", "物理与电子工程学院 · 计算机与信息工程学院"),
         ("C12", "南门"), ("C13", "谨园", "学生食堂"), ("C14", "汉风楼", "美术学院 · 历史文化与旅游学院"),
         ("C18", "书林广场"), ("C23", "博雅东苑", "学生宿舍"),
         ("C25", "躬行楼", "数学、计算机、化学、生物等学院教学实验楼"), ("C26", "南操场")]
INTRO = 14.0       # 片头秒数（intro_v4.FRAMES / 30）
MAIN = 122.0       # 正片秒数（round8_v4.END / 30）
TITLE = (0.8, 5.4, ["晴雪之间", "阜阳师范大学西湖校区", "三维重建 · 非实景拍摄"])
CREDIT = (114.0, 121.6, ["三维校园重建 · 非实景拍摄",
                         "配乐：Wholesome – Kevin MacLeod (incompetech.com) · CC BY 4.0"])


def _entries():
    out = [dict(id="title", start=TITLE[0], end=TITLE[1], lines=TITLE[2], kind="title", fade=0.8)]
    for sid, name, *sub in NAMES:
        a, b = SHOTS[sid]
        hold_end = min(b, a + 4.5) - 0.25         # 南门 6 s，字只留 4.25 s
        out.append(dict(id=f"name_{sid}", start=a + 0.25, end=hold_end, lines=[name] + sub, kind="name", fade=0.4))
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
            x, y = 240, H - 330 - (84 if len(e["lines"]) > 1 else 0)
            d.rectangle((x, y, x + 120, y + 6), fill=(255, 255, 255, 235))
            fx = f(104)
            cx = x
            for ch in e["lines"][0]:
                d.text((cx, y + 40), ch, font=fx, fill=(255, 255, 255, 255))
                cx += d.textlength(ch, font=fx) + 18
            if len(e["lines"]) > 1:          # 学院小字：62 px，加 1 px 同色描边（字重近似 Medium）
                d.text((x + 4, y + 184), e["lines"][1], font=f(62), fill=(255, 255, 255, 240),
                       stroke_width=1, stroke_fill=(255, 255, 255, 240))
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
            if e["kind"] == "credit":
                # 片尾：整条横带（雪后高空全景整片发白）
                ds.rectangle((0, bb[1] - 170, W, bb[3] + 170), fill=150)
                scrim = scrim.filter(ImageFilter.GaussianBlur(120))
            else:
                pad = (300, 200) if e["kind"] == "name" else (420, 200)
                ds.ellipse((bb[0] - pad[0], bb[1] - pad[1], bb[2] + pad[0], bb[3] + pad[1]),
                           fill=150 if e["kind"] == "name" else 100)
                scrim = scrim.filter(ImageFilter.GaussianBlur(140))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glow = a.filter(ImageFilter.GaussianBlur(8)).point(lambda v: min(255, int(v * 1.0)))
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
            fh.write(f"{i}\n{ts(e['start'] + INTRO)} --> {ts(e['end'] + INTRO)}\n" + "\n".join(e["lines"]) + "\n\n")
    print("captions:", len(rows), "->", DIR)


def burn(src, dst, offset=0.0):
    """把字幕图叠到 src 上。offset = 正片在 src 里的起始秒（全片含片头时为 INTRO），时间表本身以正片 0 s 起算。"""
    rows = json.load(open(TABLE, encoding="utf-8"))
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                     "stream=width,height:format=duration", "-of", "json", src])
    pj = json.loads(probe)
    vw, vh = pj["streams"][0]["width"], pj["streams"][0]["height"]
    dur = float(pj["format"]["duration"])
    rows = [r for r in rows if r["start"] + offset < dur]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", src]
    chain, last = [], "0:v"
    for k, r in enumerate(rows, 1):
        a, b, fd = r["start"] + offset, min(r["end"] + offset, dur), r["fade"]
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


def _label_layout(labels, font_w, vw, vh, k, frames):
    """给每个标注选一个固定的引线长度和左右偏移：在几个采样帧上都不压别的框、不压别的楼的圆点。"""
    leads = [58, 96, 134, 172]
    dxs = [0, -80, 80, -160, 160, -240, 240]
    cands = [(dx, ld) for ld in leads for dx in dxs]
    placed = []          # (标注序号, dx, lead)

    def box(lb, dx, ld, f):
        x, y, z = lb["screen"][str(f)]
        px, py = x * vw + dx * k, y * vh - ld * k
        w, h = font_w(lb["name"]) + 28 * k, 50 * k
        return (px - w / 2 - 6 * k, py - h - 6 * k, px + w / 2 + 6 * k, py + 6 * k)

    def hit(a, b):
        return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])

    out = {}
    for i, lb in enumerate(labels):
        fs = [f for f in frames if str(f) in lb["screen"] and lb["screen"][str(f)][2] > 0]
        best = cands[0]
        for dx, ld in cands:
            ok = True
            for f in fs:
                bx = box(lb, dx, ld, f)
                if bx[1] < 0.04 * vh or bx[0] < 0 or bx[2] > vw:
                    ok = False
                    break
                for j, (pdx, pld) in out.items():
                    if str(f) in labels[j]["screen"] and hit(bx, box(labels[j], pdx, pld, f)):
                        ok = False
                        break
                for j, lj in enumerate(labels):           # 所有别的楼的圆点（含还没排的）
                    if j == i or not ok:
                        continue
                    x2, y2, _ = lj["screen"].get(str(f), (9, 9, 0))
                    dot = (x2 * vw - 12 * k, y2 * vh - 12 * k, x2 * vw + 12 * k, y2 * vh + 12 * k)
                    if hit(bx, dot):
                        ok = False
                        break
                if not ok:
                    break
            if ok:
                best = (dx, ld)
                break
        out[i] = best
    return out


def intro_labels(src, outdir, res):
    """片头楼名标注：楼顶一个小圆点，细线引出，上面是带半透明深色底的楼名；按顺序淡入、略上浮，最后一起淡出。
    第八轮：片头 14 s（420 帧）。第 255 帧起每 3 帧出一个（最后一个在第 300 帧），9 帧淡入，375–392 帧一起淡出：
    每个标注完整显示至少 2.2 s。引线长度和左右偏移由 _label_layout 选定后全程固定。"""
    from PIL import Image, ImageDraw, ImageFont
    vw, vh = (int(v) for v in res.lower().split("x"))
    k = vw / 1920.0
    d = json.load(open(src, encoding="utf-8"))
    labels = d["labels"]
    font = ImageFont.truetype(FONT, int(34 * k))
    os.makedirs(outdir, exist_ok=True)
    A0, STEP, FIN, OUT0, OUT1 = 255, 3, 9, 375, 392
    meas = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    lay = _label_layout(labels, lambda t: meas.textlength(t, font=font), vw, vh, k, range(A0, OUT1, 15))
    for f in range(1, d["frames"] + 1):
        im = Image.new("RGBA", (vw, vh), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        for i, lb in enumerate(labels):
            t0 = A0 + i * STEP
            if f < t0 or f >= OUT1 or str(f) not in lb["screen"]:
                continue
            x, y, z = lb["screen"][str(f)]
            if z <= 0 or not (0.02 < x < 0.98 and 0.06 < y < 0.98):
                continue
            a = min(1.0, (f - t0 + 1) / FIN) * (1.0 if f < OUT0 else max(0.0, (OUT1 - f) / (OUT1 - OUT0)))
            rise = (1 - min(1.0, (f - t0 + 1) / FIN)) * 12 * k
            dx, ld = lay[i]
            px, py = x * vw, y * vh
            bxc, by1 = px + dx * k, py - ld * k + rise
            al = int(255 * a)
            r = 5 * k
            dr.ellipse((px - r, py - r, px + r, py + r), fill=(255, 255, 255, al))
            dr.line((px, py - r, bxc, by1), fill=(255, 255, 255, int(al * 0.9)), width=max(1, int(2 * k)))
            tw = dr.textlength(lb["name"], font=font)
            pad_x, pad_y = 14 * k, 8 * k
            th = font.getbbox(lb["name"])[3]
            bx0 = bxc - tw / 2 - pad_x
            box = (bx0, by1 - th - 2 * pad_y, bx0 + tw + 2 * pad_x, by1)
            dr.rounded_rectangle(box, radius=8 * k, fill=(18, 28, 42, int(185 * a)))
            dr.text((bx0 + pad_x, box[1] + pad_y - 2 * k), lb["name"], font=font, fill=(255, 255, 255, al))
        im.save(os.path.join(outdir, "%04d.png" % f), optimize=False, compress_level=1)
    print("intro_labels:", len(labels), "labels ->", outdir, "layout", lay)


if __name__ == "__main__":
    if sys.argv[1] == "make":
        make()
    elif sys.argv[1] == "intro_labels":
        intro_labels(sys.argv[2], sys.argv[3], sys.argv[4])
    elif sys.argv[1] == "burn":
        burn(sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 0.0)

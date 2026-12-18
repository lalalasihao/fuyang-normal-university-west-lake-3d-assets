"""details_v4 / polish_v4 用到的贴图（Pillow 生成，结果已提交在 公共资源/textures/v4_details/，重新生成才需要运行）：

  python details_textures_v4.py

  国旗.png      按 GB 12982-2004 绘制：长宽 3:2；左上四分之一按 15×10 等分，大星中心 (5,5)、外接圆半径 3，
                一角朝正上；四颗小星中心 (10,2)(12,4)(12,7)(10,9)、半径 1，各有一角尖正对大星中心。1536×1024。
  景行楼条幅_左.png / 右.png   景行楼两侧红色条幅（3.5 m × 26.5 m）：对照 03_建筑实景/…景行楼_中央玻璃连廊…_080.jpg，
                白色粗黑体、两字一组（厚德 博学 自胜 勤行 / 敦品 励学 明辨 笃行），条幅为偏亮的布面红，
                带横向褶皱的明暗起伏。字体用仓库内 wqy-zenhei（GPL 字体例外条款，可嵌入图片），描边加粗到接近照片里的粗黑体。
  景行楼电子屏.png   景行楼门洞入口上方的红字电子屏（26 m × 1.6 m）：对照 03_建筑实景/…景行楼_街道对面正立面雨雪景_132.jpg，
                深色屏面、红色点阵字“厚德　博学　自胜　勤行”，按约 2.7 cm 一个灯珠画点阵。3900×240。
  P10_diffuse_肤色.jpg / P15_diffuse_肤色.jpg   17 目录 P10（灰色大衣男子）、P15 的脸部贴图偏粉白，近景像面具（Mac 渲染
                test20 时发现）：只对肤色像素（色相 5°–40°、饱和度 0.12–0.55、明度 > 0.55）做软遮罩，
                R×0.93、G×0.86、B×0.76，压暗并偏暖；大衣、头发、裤子不变。用法 python details_textures_v4.py led skin
"""
import math
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(V4)
OUT = os.path.join(V4, "公共资源", "textures", "v4_details")
FONT = os.path.join(REPO, "14_V3写实增强版", "公共资源", "fonts", "wqy-zenhei.ttc")


def star(d, cx, cy, r, ang, fill):
    pts = []
    for k in range(10):
        rr = r if k % 2 == 0 else r * 0.381966
        a = ang + k * math.pi / 5
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)


def flag(path, H=1024, ss=4):
    W = H * 3 // 2
    im = Image.new("RGB", (W * ss, H * ss), (238, 28, 37))
    d = ImageDraw.Draw(im)
    u = H * ss / 20.0                                  # 一格 = 旗高 / 20
    yellow = (255, 222, 0)
    star(d, 5 * u, 5 * u, 3 * u, -math.pi / 2, yellow)
    for cx, cy in ((10, 2), (12, 4), (12, 7), (10, 9)):
        ang = math.atan2(5 - cy, 5 - cx)               # 一角正对大星中心
        star(d, cx * u, cy * u, 1 * u, ang, yellow)
    im.resize((W, H), Image.LANCZOS).save(path)


def banner(path, chars, Wm=3.5, Hm=26.5, ppm=160, seed=1):
    W, H = int(Wm * ppm), int(Hm * ppm)
    rng = np.random.default_rng(seed)
    base = np.array([222, 52, 64], np.float32)         # 照片里条幅偏亮的布面红
    y = np.arange(H, dtype=np.float32)[:, None]
    # 横向褶皱：几条低频正弦叠加，再加一点细布纹
    fold = sum(a * np.sin(y / H * f * 2 * math.pi + p) for a, f, p in
               ((0.05, 7.3, 0.4), (0.035, 17.1, 1.3), (0.02, 41.0, 2.2)))
    xs = np.arange(W, dtype=np.float32)[None, :]
    edge = 1.0 - 0.10 * (np.abs(xs / W - 0.5) * 2) ** 3          # 两边略暗（布边往后卷）
    weave = rng.normal(0, 0.012, (H, W)).astype(np.float32)
    shade = (1 + fold + weave) * edge
    img = np.clip(base[None, None, :] * shade[..., None], 0, 255).astype(np.uint8)
    im = Image.fromarray(img, "RGB")
    # 文字：两字一组，字高 2.1 m（约为条幅宽度的 60%，与照片一致），组内间隔 0.12 m，组间 0.95 m，顶部留 1.2 m
    txt = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(txt)
    ch_h = int(2.1 * ppm)
    sw = int(ch_h * 0.034)
    f = ImageFont.truetype(FONT, ch_h)
    yv = int(1.2 * ppm)
    for i, c in enumerate(chars):
        bb = d.textbbox((0, 0), c, font=f, stroke_width=sw)
        cw = bb[2] - bb[0]
        d.text(((W - cw) / 2 - bb[0], yv - bb[1] + (ch_h - (bb[3] - bb[1])) / 2), c, font=f, fill=255,
               stroke_width=sw, stroke_fill=255)
        yv += ch_h + (int(0.12 * ppm) if i % 2 == 0 else int(0.95 * ppm))
    txt = txt.filter(ImageFilter.GaussianBlur(0.8))
    t = np.asarray(txt, np.float32)[..., None] / 255.0
    white = np.array([246, 242, 236], np.float32) * np.clip(shade[..., None] * 1.02, 0, 1.05)
    out = np.asarray(im, np.float32) * (1 - t) + white * t
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(path, quality=92)


def led(path, Wm=26.0, Hm=1.6, ppm=150, dot=4, groups=("厚德", "博学", "自胜", "勤行"), size=0.62):
    """红色点阵屏：先按点距画低分辨率字，再放大成圆点。groups 每组等分屏宽居中排列。"""
    W, H = int(Wm * ppm), int(Hm * ppm)
    gw, gh = W // dot, H // dot
    W, H = gw * dot, gh * dot
    txt = Image.new("L", (gw, gh), 0)
    d = ImageDraw.Draw(txt)
    ch_h = int(gh * size)
    f = ImageFont.truetype(FONT, ch_h)
    for i, g in enumerate(groups):
        bb = d.textbbox((0, 0), g, font=f)
        cx = gw * (i + 0.5) / len(groups)
        d.text((cx - (bb[2] - bb[0]) / 2 - bb[0], (gh - (bb[3] - bb[1])) / 2 - bb[1]), g, font=f, fill=255)
    t = (np.asarray(txt, np.float32) > 70).astype(np.float32)   # 灯珠只有亮 / 灭
    t = np.repeat(np.repeat(t, dot, 0), dot, 1)
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.hypot((xx % dot) - (dot - 1) / 2, (yy % dot) - (dot - 1) / 2)
    dotmask = np.clip(1.6 - r, 0, 1)                    # 圆点，点间留黑缝
    bg = np.array([16, 17, 21], np.float32)
    off = np.array([34, 22, 22], np.float32)              # 不亮的灯珠，略带红
    on = np.array([255, 36, 24], np.float32)
    px = bg + (off - bg) * dotmask[..., None] * 0.6
    px = px * (1 - t[..., None]) + (bg + (on - bg) * dotmask[..., None]) * t[..., None]
    Image.fromarray(np.clip(px, 0, 255).astype(np.uint8)).save(path)


def skin(src, dst):
    a = np.asarray(Image.open(src).convert("RGB"), np.float32) / 255.0
    mx, mn = a.max(-1), a.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hue = np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) % 360
    m = (np.clip((hue - 2) / 6, 0, 1) * np.clip((44 - hue) / 6, 0, 1)
         * np.clip((sat - 0.08) / 0.06, 0, 1) * np.clip((0.6 - sat) / 0.08, 0, 1)
         * np.clip((mx - 0.5) / 0.08, 0, 1))
    m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.5)), np.float32) / 255
    k = 1 - m[..., None] * (1 - np.array([0.93, 0.86, 0.76], np.float32))
    Image.fromarray(np.clip(a * k * 255, 0, 255).astype(np.uint8)).save(dst, quality=92)
    return float(m.mean())


def main():
    os.makedirs(OUT, exist_ok=True)
    only = set(sys.argv[1:]) or {"flag", "banner", "led", "led_dx", "skin"}
    if "flag" in only:
        flag(os.path.join(OUT, "国旗.png"))
    if "banner" in only:
        banner(os.path.join(OUT, "景行楼条幅_左.jpg"), "厚德博学自胜勤行", seed=1)
        banner(os.path.join(OUT, "景行楼条幅_右.jpg"), "敦品励学明辨笃行", seed=2)
    if "led" in only:
        led(os.path.join(OUT, "景行楼电子屏.png"))
    if "led_dx" in only:   # 笃行楼（新材料工科实验实训中心）入口电子屏，照片 010
        led(os.path.join(OUT, "笃行楼电子屏.png"), Wm=8.4, Hm=0.7, groups=("阜阳师范大学欢迎您",), size=0.7)
    if "skin" in only:
        src = os.path.join(V4, "公共资源", "textures", "v4_cc0_17")
        for p in ("P10", "P15"):
            print(p, "肤色遮罩占比", round(skin(os.path.join(src, f"{p}_diffuse.jpg"),
                                             os.path.join(OUT, f"{p}_diffuse_肤色.jpg")), 4))
    print("textures ->", OUT)


if __name__ == "__main__":
    main()

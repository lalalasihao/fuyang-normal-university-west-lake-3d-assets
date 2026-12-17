"""V4 树叶卡片贴图：从 13_写实渲染素材_CC0 里的真实枝叶贴图（Poly Haven tree_small_02 阔叶、pine_tree_01 松针）
裁出单片叶 / 单根针叶枝，旋转缩放后拼成叶簇卡片（带 alpha），再按树种调色。

为什么要重新拼：两张原图是模型 UV 图集，空白处有大面积外扩像素（白色 / 黄绿色），直接贴到 V3 的叶簇卡片上会出现
方块和色带；所以只取图集里真正的叶片区域（alpha 和颜色同时满足的连通块），其余丢弃。
颜色：保留真实叶片的明暗、叶脉和边缘，平均色换成树种颜色（初冬物候：银杏黄、悬铃木黄褐、水杉锈红，常绿树保持绿色）。
"""
import math
import os
import random

import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
A13 = os.path.join(REPO, "13_写实渲染素材_CC0", "03_绿化与树皮")
BROAD = os.path.join(A13, "06_阔叶枝叶素材_tree_small_02")
PINE = os.path.join(A13, "07_松树针叶素材_pine_tree_01")

# 初冬统一物候（晴天、雪天、晴转雪三版共用，几何完全一致）
SPECIES_COLOR = {
    "plane": ("#8f8a46", "broad"),      # 悬铃木：初冬黄褐、仍有大部分叶
    "camphor": ("#3d5a2c", "broad"),    # 香樟：常绿
    "ginkgo": ("#c4a23a", "broad"),     # 银杏：金黄
    "sequoia": ("#8e5a34", "needle"),   # 水杉：锈红
    "cedar": ("#3f5a43", "needle"),     # 雪松：常绿
    "pine": ("#30492f", "needle"),      # 黑松：常绿
    "willow": ("#8c9548", "broad"),     # 垂柳：黄绿
    "osmanthus": ("#36522b", "broad"),  # 桂花 / 女贞：常绿
    "shrub": ("#3a5a2a", "broad"),      # 海桐、黄杨
}


def _lin(c):
    c = np.asarray(c, np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255.0


def _hex(h):
    h = h.lstrip("#")
    return _lin([int(h[i:i + 2], 16) for i in (0, 2, 4)])


def _components(mask, min_area, max_area):
    """4-连通块（纯 numpy + 扫描，不依赖 scipy）。返回 [(y0,y1,x0,x1,mask)]"""
    H, W = mask.shape
    lab = np.zeros((H, W), np.int32)
    out = []
    cur = 0
    ys, xs = np.nonzero(mask)
    for y, x in zip(ys, xs):
        if lab[y, x]:
            continue
        cur += 1
        stack = [(y, x)]
        lab[y, x] = cur
        pts = []
        while stack:
            cy, cx = stack.pop()
            pts.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < H and 0 <= nx < W and mask[ny, nx] and not lab[ny, nx]:
                    lab[ny, nx] = cur
                    stack.append((ny, nx))
        if min_area <= len(pts) <= max_area:
            p = np.array(pts)
            y0, x0 = p.min(0)
            y1, x1 = p.max(0) + 1
            touches = y0 == 0 or x0 == 0 or y1 == H or x1 == W
            if not touches:
                out.append((y0, y1, x0, x1, lab[y0:y1, x0:x1] == cur))
    return out


def sprites(kind):
    """从真实贴图里取出叶片 / 针叶枝精灵（RGBA）。"""
    if kind == "broad":
        col = np.asarray(Image.open(os.path.join(BROAD, "leaves_diff_1k.jpg")).convert("RGB"))
        al = np.asarray(Image.open(os.path.join(BROAD, "leaves_alpha_1k.png")).convert("I"), np.float32)
        al = al / max(1.0, al.max())
        # 只看图集左侧 0–440 px（叶片区），右侧是外扩色带
        col, al = col[:, :440], al[:, :440]
        lum = col.mean(2) / 255.0
        g = col[..., 1].astype(np.float32) - col[..., 0]
        mask = (al > 0.5) & (lum > 0.15) & (g > 6)
        # 叶片之间被叶柄和外扩像素连成一片：先腐蚀 19 px 断开，得到每片叶的核心，再膨胀回原轮廓
        core = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(19))) > 0
        comps = []
        H, W = mask.shape
        for y0, y1, x0, x1, m in _components(core, 800, 20000):
            Y0, Y1, X0, X1 = max(0, y0 - 14), min(H, y1 + 14), max(0, x0 - 14), min(W, x1 + 14)
            cm = np.zeros((Y1 - Y0, X1 - X0), bool)
            cm[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] = m
            grown = np.asarray(Image.fromarray((cm * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(21))) > 0
            comps.append((Y0, Y1, X0, X1, grown & mask[Y0:Y1, X0:X1]))
    else:
        col = np.asarray(Image.open(os.path.join(PINE, "twig_diff_1k.jpg")).convert("RGB"))
        al = np.asarray(Image.open(os.path.join(PINE, "twig_alpha_1k.png")).convert("L"), np.float32) / 255.0
        comps = []
        # 图集左上、右中两根针叶枝（在黑色底的岛内，岛外是外扩白色）
        for (y0, y1, x0, x1) in ((20, 460, 30, 270), (330, 540, 650, 970)):
            sub = (al[y0:y1, x0:x1] > 0.5)
            for c in _components(sub, 1500, 60000):
                cy0, cy1, cx0, cx1, m = c
                comps.append((y0 + cy0, y0 + cy1, x0 + cx0, x0 + cx1, m))
    out = []
    for y0, y1, x0, x1, m in comps:
        rgb = col[y0:y1, x0:x1]
        a = (m.astype(np.float32) * 255).astype(np.uint8)
        im = Image.fromarray(np.dstack([rgb, a]), "RGBA")
        out.append(im)
    return out


def cluster(kind, species_hex, seed, S=768, n=None):
    """把真实叶片精灵拼成一张叶簇卡片：中心密、边缘稀，随机旋转、缩放和明暗。"""
    rng = random.Random(seed)
    sp = sprites(kind)
    if not sp:
        raise RuntimeError("no leaf sprites extracted for " + kind)
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    n = n or (70 if kind == "broad" else 26)
    for i in range(n):
        s = rng.choice(sp)
        r = math.sqrt(rng.random()) * 0.42
        a = rng.uniform(0, 2 * math.pi)
        cx, cy = S / 2 + r * S * math.cos(a), S / 2 + r * S * math.sin(a)
        size = (rng.uniform(0.11, 0.17) if kind == "broad" else rng.uniform(0.32, 0.48)) * S
        k = size / max(s.size)
        t = s.resize((max(2, int(s.size[0] * k)), max(2, int(s.size[1] * k))), Image.LANCZOS)
        ang = math.degrees(a) - 90 + rng.uniform(-35, 35) if kind == "needle" else rng.uniform(0, 360)
        t = t.rotate(ang, expand=True, resample=Image.BICUBIC)
        arr = np.asarray(t).astype(np.float32)
        arr[..., :3] *= rng.uniform(0.75, 1.15)
        t = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
        canvas.alpha_composite(t, (int(cx - t.size[0] / 2), int(cy - t.size[1] / 2)))
    arr = np.asarray(canvas).astype(np.float32)
    a = arr[..., 3] / 255.0
    lin = _lin(arr[..., :3])
    sel = a > 0.5
    mean = lin[sel].mean(0) if sel.any() else np.array([0.1, 0.2, 0.1])
    target = _hex(species_hex)
    # 保留真实叶片的明暗起伏（亮度比），把平均色换成树种色
    lum = lin @ np.array([0.2126, 0.7152, 0.0722])
    mlum = float(mean @ np.array([0.2126, 0.7152, 0.0722]))
    ratio = np.clip(lum / max(mlum, 1e-4), 0.25, 2.2)[..., None]
    chroma = np.clip(lin / np.maximum(lum[..., None], 1e-4) / (mean / max(mlum, 1e-4)), 0.6, 1.6)
    newc = target[None, None, :] * ratio * (0.75 + 0.25 * chroma)
    rgb = _srgb(newc)
    # 透明处颜色外扩，避免 mipmap 黑边
    out = Image.fromarray(np.dstack([rgb, arr[..., 3]]).astype(np.uint8), "RGBA")
    bg = Image.fromarray(rgb.astype(np.uint8), "RGB").filter(ImageFilter.GaussianBlur(6))
    bga = np.asarray(bg).astype(np.float32)
    w = a[..., None]
    fill = rgb * w + bga * (1 - w)
    out = Image.fromarray(np.dstack([fill, arr[..., 3]]).astype(np.uint8), "RGBA")
    return out


def build_all(outdir):
    os.makedirs(outdir, exist_ok=True)
    paths = {}
    for i, (sp, (hx, kind)) in enumerate(SPECIES_COLOR.items()):
        p = os.path.join(outdir, f"v4_leaf_{sp}.png")
        cluster(kind, hx, 400 + i).save(p)
        paths[sp] = p
    return paths


if __name__ == "__main__":
    import sys
    print(build_all(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(HERE), "textures", "generated")))

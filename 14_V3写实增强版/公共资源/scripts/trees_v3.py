"""V3 多树种程序化植被：按分枝规律生长的树干、枝条和叶簇，多种树形、每种多个变体。

树种（依据仓库实景照片中能辨认的校园常见树）：
  plane    悬铃木（法桐）：宽圆冠，斑驳浅色树皮，行道树
  camphor  香樟：浓密圆冠，深绿有光泽，常绿
  ginkgo   银杏：主干通直，尖塔形冠
  sequoia  水杉：窄塔形，落叶
  cedar    雪松：分层下垂的塔形常绿树
  pine     黑松（景石园林里的造型松）：曲干、片状针叶
  willow   垂柳：水边，枝条下垂
  osmanthus 桂花 / 女贞：小乔木，常绿
  shrub    海桐、黄杨等球形灌木
落叶树在 winter=True 时生成光秃的枝条（多一级细枝），常绿树保留叶子。
树种的具体分布没有逐棵实测，这里只按照片里能看到的大致类型和位置配置。
"""
import math
import os
import random

import bpy
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import realism as R

DECIDUOUS = {"plane", "ginkgo", "sequoia", "willow"}

# 物种参数：levels 分枝级数；n 每级子枝数；ang 子枝与母枝夹角；lr 子枝长度比；rr 半径比；
# start 子枝开始位置；shape 树冠轮廓；height 树高；trunk 主干半径；bend 弯曲；grav 下垂；
# leaf (颜色, 叶簇卡片尺寸, 每根末梢卡片数)；bark 树皮颜色
SPECIES = {
    "plane": dict(height=(13, 17), trunk=0.36, levels=4, n=[6, 5, 4, 4], ang=[48, 40, 38, 35], lr=[0.55, 0.55, 0.5, 0.45],
                  start=[0.32, 0.25, 0.2, 0.2], shape="sphere", bend=0.22, grav=[0.0, 0.05, 0.1, 0.12], mono=False,
                  leaf=("#5c7c34", 1.5, 3), bark=("#8f8b77", "#5f5b4c", "#bdb79c")),
    "camphor": dict(height=(10, 14), trunk=0.34, levels=4, n=[5, 5, 4, 4], ang=[52, 45, 40, 35], lr=[0.6, 0.55, 0.5, 0.45],
                    start=[0.25, 0.2, 0.2, 0.2], shape="dome", bend=0.3, grav=[0.0, 0.08, 0.12, 0.12], mono=False,
                    leaf=("#3e5c2b", 1.4, 4), bark=("#4f463d", "#3a332c", "#625a50")),
    "ginkgo": dict(height=(11, 15), trunk=0.27, levels=3, n=[14, 4, 4], ang=[55, 40, 35], lr=[0.32, 0.5, 0.5],
                   start=[0.2, 0.2, 0.2], shape="cone", bend=0.12, grav=[0.0, 0.0, 0.05], mono=True,
                   leaf=("#78963e", 1.2, 3), bark=("#77706a", "#58524c", "#8d867e")),
    "sequoia": dict(height=(13, 18), trunk=0.28, levels=3, n=[22, 3, 3], ang=[70, 40, 35], lr=[0.2, 0.5, 0.5],
                    start=[0.12, 0.2, 0.2], shape="cone", bend=0.08, grav=[0.0, 0.05, 0.1], mono=True,
                    leaf=("#5f7a38", 1.0, 3), bark=("#7a5b46", "#5b4434", "#8f6c53")),
    "cedar": dict(height=(9, 13), trunk=0.3, levels=3, n=[20, 5, 3], ang=[80, 45, 40], lr=[0.42, 0.45, 0.45],
                  start=[0.08, 0.15, 0.2], shape="cone", bend=0.1, grav=[0.0, 0.25, 0.2], mono=True,
                  leaf=("#445f45", 1.4, 4), bark=("#4b4440", "#38322f", "#5d5550")),
    "pine": dict(height=(5, 7.5), trunk=0.22, levels=3, n=[5, 4, 3], ang=[65, 45, 35], lr=[0.6, 0.5, 0.45],
                 start=[0.35, 0.3, 0.3], shape="flat", bend=0.45, grav=[0.0, 0.0, 0.05], mono=False,
                 leaf=("#304a30", 1.3, 5), bark=("#5a4337", "#3e2f26", "#755a49")),
    "willow": dict(height=(9, 12), trunk=0.32, levels=3, n=[6, 6, 5], ang=[40, 45, 30], lr=[0.6, 0.6, 0.9],
                   start=[0.35, 0.25, 0.2], shape="sphere", bend=0.25, grav=[0.0, 0.15, 1.6], mono=False,
                   leaf=("#7a9a46", 1.6, 4), bark=("#4f4a40", "#3b362e", "#615a4e")),
    "osmanthus": dict(height=(4, 6), trunk=0.13, levels=3, n=[5, 4, 4], ang=[45, 40, 35], lr=[0.6, 0.55, 0.5],
                      start=[0.15, 0.2, 0.2], shape="dome", bend=0.3, grav=[0.0, 0.05, 0.1], mono=False,
                      leaf=("#38552c", 1.0, 5), bark=("#66615a", "#4c4842", "#7a756d")),
}

rng = random.Random(1203)
DENSE_INNER = {"cedar", "sequoia", "pine", "camphor", "osmanthus"}
SPACING = dict(plane=0.75, camphor=0.55, ginkgo=0.45, sequoia=0.4, cedar=0.35, pine=0.32, willow=0.55,
               osmanthus=0.35)


# ------------------------------------------------------------------ leaf-cluster textures
def _leaf_shape(kind, L, r):
    """Outline of one leaf in local coordinates (tip along +x)."""
    pts = []
    if kind == "ginkgo":                       # fan
        for t in range(13):
            a = math.radians(-50 + 100 * t / 12)
            rr = L * (0.9 + 0.1 * math.cos(6 * a))
            pts.append((rr * math.cos(a), rr * math.sin(a)))
        pts.append((0, 0))
    elif kind == "plane":                      # palmate, 5 lobes
        for t in range(30):
            a = 2 * math.pi * t / 30
            rr = L * 0.5 * (0.62 + 0.38 * abs(math.cos(2.5 * a)))
            pts.append((L * 0.45 + rr * math.cos(a), rr * math.sin(a)))
    elif kind in ("cedar", "pine", "sequoia"):  # needles: thin sliver
        w = L * (0.06 if kind != "sequoia" else 0.16)
        pts = [(0, -w), (L, 0), (0, w)]
    elif kind == "willow":
        w = L * 0.1
        pts = [(0, 0), (L * 0.5, -w), (L, 0), (L * 0.5, w)]
    else:                                      # ellipse (camphor, osmanthus, shrub)
        for t in range(12):
            th = 2 * math.pi * t / 12
            pts.append((L / 2 + L / 2 * math.cos(th), L * 0.22 * math.sin(th) * (1 - 0.25 * math.cos(th))))
    return pts


def leaf_texture(path, kind, base, seed, S=768):
    r = random.Random(seed)
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    bc = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    cx = cy = S / 2
    twig = (68, 54, 42, 255)
    if kind == "willow":                       # hanging strands from the top edge
        for k in range(26):
            x0 = r.uniform(S * 0.08, S * 0.92)
            sway = r.uniform(-30, 30)
            prev = (x0, 0)
            for j in range(1, 40):
                t = j / 39
                p = (x0 + sway * t * t, t * S * r.uniform(0.85, 1.0))
                d.line([prev, p], fill=(80, 90, 50, 255), width=2)
                prev = p
                if j % 2 == 0:
                    for side in (-1, 1):
                        L = r.uniform(18, 30)
                        ang = math.radians(90 + side * r.uniform(15, 35))
                        sh = r.uniform(0.75, 1.2)
                        col = tuple(max(0, min(255, int(c * sh))) for c in bc) + (255,)
                        pts = [(p[0] + x * math.cos(ang) - y * math.sin(ang), p[1] + x * math.sin(ang) + y * math.cos(ang))
                               for x, y in _leaf_shape("willow", L, r)]
                        d.polygon(pts, fill=col)
    else:
        needles = kind in ("cedar", "pine", "sequoia")
        nb = 7 if not needles else 9
        # little branched twigs with leaves along them, repeated until the clump is about 40 % covered
        for k in range(nb * 8):
            if k % nb == 0 and k and (np.asarray(im)[..., 3] > 0).mean() > 0.4:
                break
            a = 2 * math.pi * k / nb + r.uniform(-0.3, 0.3)
            L0 = S * r.uniform(0.3, 0.45)
            x1, y1 = cx + L0 * math.cos(a), cy + L0 * math.sin(a)
            d.line([(cx, cy), (x1, y1)], fill=twig, width=4 if not needles else 3)
            nl = {"plane": 10, "ginkgo": 34, "camphor": 26, "osmanthus": 30, "shrub": 40, "sequoia": 70}.get(kind, 30)
            for j in range(nl):
                t = r.uniform(0.15, 1.0)
                px, py = cx + (x1 - cx) * t, cy + (y1 - cy) * t
                L = {"plane": r.uniform(48, 68), "ginkgo": r.uniform(30, 42), "camphor": r.uniform(38, 54),
                     "osmanthus": r.uniform(28, 40), "shrub": r.uniform(18, 28), "pine": r.uniform(60, 90),
                     "cedar": r.uniform(24, 34), "sequoia": r.uniform(16, 22)}[kind]
                ang = a + r.choice([-1, 1]) * r.uniform(0.5, 1.2)
                sh = r.uniform(0.6, 1.25) * (1.08 - 0.3 * t)
                col = tuple(max(0, min(255, int(c * sh + r.uniform(-10, 10)))) for c in bc) + (255,)
                pts = [(px + x * math.cos(ang) - y * math.sin(ang), py + x * math.sin(ang) + y * math.cos(ang))
                       for x, y in _leaf_shape(kind, L, r)]
                d.polygon(pts, fill=col)
                if needles and kind != "sequoia":   # a tuft of needles
                    for q in range(4):
                        ang2 = ang + r.uniform(-0.6, 0.6)
                        pts = [(px + x * math.cos(ang2) - y * math.sin(ang2), py + x * math.sin(ang2) + y * math.cos(ang2))
                               for x, y in _leaf_shape(kind, L * r.uniform(0.7, 1.0), r)]
                        d.polygon(pts, fill=col)
    im = im.filter(ImageFilter.SMOOTH_MORE)
    im.save(path)
    return path


def twig_texture(path, seed, S=768, color=(74, 62, 52)):
    """Fine bare twigs (winter crowns): recursive thin lines, transparent around."""
    r = random.Random(seed)
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def br(x, y, a, L, w, lvl):
        x2, y2 = x + L * math.cos(a), y + L * math.sin(a)
        c = tuple(int(v * r.uniform(0.85, 1.15)) for v in color) + (255,)
        d.line([(x, y), (x2, y2)], fill=c, width=max(1, int(w)))
        if lvl < 6:
            for k in range(2 if lvl < 5 else 3):
                br(x2, y2, a + r.uniform(-0.75, 0.75), L * r.uniform(0.6, 0.8), w * 0.7, lvl + 1)
    for k in range(5):
        br(S / 2 + r.uniform(-60, 60), S - 10, -math.pi / 2 + r.uniform(-0.6, 0.6), S * 0.22, 5, 0)
    im.save(path)
    return path


def twig_mat():
    def make():
        os.makedirs(R.TEXDIR, exist_ok=True)
        p = twig_texture(os.path.join(R.TEXDIR, "v3_twigs.png"), 5)
        b = R.NB("v3_twigs")
        img = bpy.data.images.load(p)
        img.pack()
        tex = b.node("ShaderNodeTexImage")
        tex.image = img
        b.link(b.coords("UV"), tex.inputs["Vector"])
        b.link(tex.outputs["Color"], b.bsdf.inputs["Base Color"])
        b.bsdf.inputs["Roughness"].default_value = 0.85
        tp = b.node("ShaderNodeBsdfTransparent")
        ma = b.node("ShaderNodeMixShader")
        b.link(tex.outputs["Alpha"], ma.inputs[0])
        b.link(tp.outputs[0], ma.inputs[1])
        b.link(b.bsdf.outputs[0], ma.inputs[2])
        b.link(ma.outputs[0], b.out.inputs["Surface"])
        b.m["v3_leaf"] = "twigs"
        return b.m
    return R.cached(("v3twig",), make)


def leaf_mat(kind, base, seed, gloss=0.35):
    def make():
        os.makedirs(R.TEXDIR, exist_ok=True)
        p = leaf_texture(os.path.join(R.TEXDIR, f"v3_leaf_{kind}.png"), kind, base, seed)
        b = R.NB(f"v3_leaf_{kind}")
        img = bpy.data.images.load(p)
        img.pack()
        tex = b.node("ShaderNodeTexImage")
        tex.image = img
        b.link(b.coords("UV"), tex.inputs["Vector"])
        # per-tree and per-card variation so instances never look identical
        oi = b.node("ShaderNodeObjectInfo")
        hsv = b.node("ShaderNodeHueSaturation")
        hue = b.math("ADD", b.math("MULTIPLY", oi.outputs["Random"], 0.05), 0.475)
        b.link(hue, hsv.inputs["Hue"])
        b.link(b.math("ADD", b.math("MULTIPLY", oi.outputs["Random"], 0.35), 0.82), hsv.inputs["Value"])
        hsv.inputs["Saturation"].default_value = 1.0
        b.link(tex.outputs["Color"], hsv.inputs["Color"])
        col = hsv.outputs[0]
        b.link(col, b.bsdf.inputs["Base Color"])
        b.bsdf.inputs["Roughness"].default_value = 0.45 if gloss > 0.4 else 0.62
        b.bsdf.inputs["Specular IOR Level"].default_value = gloss
        tr = b.node("ShaderNodeBsdfTranslucent")
        tcol = b.mix(0.4, col, R.rgba("#c8d65a"))
        b.link(tcol, tr.inputs["Color"])
        tp = b.node("ShaderNodeBsdfTransparent")
        ms = b.node("ShaderNodeMixShader")
        ms.inputs[0].default_value = 0.3
        b.link(b.bsdf.outputs[0], ms.inputs[1])
        b.link(tr.outputs[0], ms.inputs[2])
        ma = b.node("ShaderNodeMixShader")
        b.link(tex.outputs["Alpha"], ma.inputs[0])
        b.link(tp.outputs[0], ma.inputs[1])
        b.link(ms.outputs[0], ma.inputs[2])
        b.link(ma.outputs[0], b.out.inputs["Surface"])
        b.m["v3_leaf"] = kind
        return b.m
    return R.cached(("v3leaf", kind), make)


def bark_mat(kind, cols):
    """Bark: furrows (stretched noise) and, for 悬铃木, flaking pale patches."""
    def make():
        b = R.NB(f"v3_bark_{kind}")
        co = b.coords("Object")
        mp = b.node("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (6.0, 6.0, 1.2)
        b.link(co, mp.inputs["Vector"])
        n = b.node("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = 3.0
        n.inputs["Detail"].default_value = 8.0
        b.link(mp.outputs[0], n.inputs["Vector"])
        col = b.mix(n.outputs["Fac"], R.rgba(cols[1]), R.rgba(cols[0]))
        if kind == "plane":
            v = b.node("ShaderNodeTexVoronoi")
            v.inputs["Scale"].default_value = 2.5
            b.link(co, v.inputs["Vector"])
            patch = b.math("GREATER_THAN", v.outputs["Distance"], 0.55)
            col = b.mix(patch, col, R.rgba(cols[2]))
        b.link(col, b.bsdf.inputs["Base Color"])
        b.bsdf.inputs["Roughness"].default_value = 0.9
        bump = b.node("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.6
        b.link(n.outputs["Fac"], bump.inputs["Height"])
        b.link(bump.outputs[0], b.bsdf.inputs["Normal"])
        b.m["v3_bark"] = kind
        return b.m
    return R.cached(("v3bark", kind), make)


# ------------------------------------------------------------------ geometry
class Mesh:
    def __init__(self):
        self.V, self.F, self.UV, self.M = [], [], [], []

    def tube(self, P, rad, sides):
        P = np.asarray(P, float)
        n = len(P)
        T = np.gradient(P, axis=0)
        T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-9
        up = np.array([0.0, 0.0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        N = np.cross(T[0], up)
        N /= np.linalg.norm(N)
        base = len(self.V)
        L = 0.0
        for i in range(n):
            if i:
                N = N - T[i] * np.dot(N, T[i])          # parallel transport
                N /= np.linalg.norm(N) + 1e-9
                L += np.linalg.norm(P[i] - P[i - 1])
            Bn = np.cross(T[i], N)
            for k in range(sides):
                a = 2 * math.pi * k / sides
                self.V.append(tuple(P[i] + rad[i] * (math.cos(a) * N + math.sin(a) * Bn)))
        for i in range(n - 1):
            for k in range(sides):
                a, b = base + i * sides + k, base + i * sides + (k + 1) % sides
                c, d = base + (i + 1) * sides + (k + 1) % sides, base + (i + 1) * sides + k
                self.F.append((a, b, c, d))
                self.UV.append(((k / sides, i / 4), ((k + 1) / sides, i / 4), ((k + 1) / sides, (i + 1) / 4),
                                (k / sides, (i + 1) / 4)))
                self.M.append(0)

    def card(self, c, size, normal, r, stretch=1.0, hang=False):
        n = np.asarray(normal, float)
        n /= np.linalg.norm(n) + 1e-9
        t = np.cross(n, [0, 0, 1.0])
        if np.linalg.norm(t) < 1e-3:
            t = np.array([1.0, 0, 0])
        t /= np.linalg.norm(t)
        bt = np.cross(n, t)
        if not hang:
            a = r.uniform(0, 2 * math.pi)
            t, bt = t * math.cos(a) + bt * math.sin(a), -t * math.sin(a) + bt * math.cos(a)
        h = size / 2
        c = np.asarray(c, float)
        base = len(self.V)
        if hang:   # top edge at c, hanging down (willow strands)
            for sx, sy in ((-1, -2 * stretch), (1, -2 * stretch), (1, 0), (-1, 0)):
                self.V.append(tuple(c + t * sx * h + np.array([0, 0, 1.0]) * sy * h))
        else:
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                self.V.append(tuple(c + t * sx * h + bt * sy * h * stretch))
        self.F.append((base, base + 1, base + 2, base + 3))
        self.UV.append(((0, 0), (1, 0), (1, 1), (0, 1)))
        self.M.append(1)

    def build(self, name, mats):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.V, [], self.F)
        uvl = me.uv_layers.new(name="UVMap")
        uv = [u for f in self.UV for u in f]
        uvl.data.foreach_set("uv", np.asarray(uv, np.float32).ravel())
        me.polygons.foreach_set("material_index", np.asarray(self.M, np.int32))
        sm = np.asarray([m == 0 for m in self.M], bool)
        me.polygons.foreach_set("use_smooth", sm)
        for m in mats:
            me.materials.append(m)
        me.update()
        return me


def _rot(v, axis, ang):
    axis = axis / (np.linalg.norm(axis) + 1e-9)
    return (v * math.cos(ang) + np.cross(axis, v) * math.sin(ang) + axis * np.dot(axis, v) * (1 - math.cos(ang)))


def _shape(kind, t):
    """Relative length of a first-order branch at height fraction t of the trunk (crown silhouette)."""
    if kind == "sphere":
        return 0.35 + 0.65 * math.sin(math.pi * min(1, t * 1.05))
    if kind == "dome":
        return 0.5 + 0.5 * math.sin(math.pi * (0.25 + 0.6 * t))
    if kind == "cone":
        return max(0.08, 1.0 - t)
    if kind == "flat":
        return 0.6 + 0.4 * t
    return 1.0


def make_tree(name, species, seed, winter=False, lod=0):
    """lod=1: far-distance version (same silhouette and colour, about half the faces: no finest twig
    tubes, fewer but larger leaf cards)."""
    sp = SPECIES[species]
    r = random.Random(seed)
    g = Mesh()
    H = r.uniform(*sp["height"])
    levels = sp["levels"]
    bare = winter and species in DECIDUOUS
    if bare:
        levels += 1
    leaf_col, card, per_tip = sp["leaf"]
    tips = []
    golden = math.radians(137.5)

    def grow(p0, d, length, rad, lvl, phase):
        nseg = max(3, 9 - 2 * lvl)
        P, Rr = [np.array(p0)], []
        d = d / np.linalg.norm(d)
        p = np.array(p0, float)
        grav = sp["grav"][min(lvl, len(sp["grav"]) - 1)]
        for i in range(nseg):
            jitter = np.array([r.gauss(0, 1), r.gauss(0, 1), r.gauss(0, 1)]) * sp["bend"] * (0.5 if lvl == 0 else 1)
            if lvl == 0 and sp["mono"]:
                jitter *= 0.25
            d = d + jitter / nseg * 2 - np.array([0, 0, grav]) / nseg * 2 + np.array([0, 0, 0.04 if lvl else 0.08])
            d /= np.linalg.norm(d)
            p = p + d * length / nseg
            P.append(p.copy())
        taper = np.linspace(1.0, 0.18 if lvl < levels else 0.35, len(P))
        Rr = rad * taper
        sides = [8, 6, 4, 3, 3][min(lvl, 4)]
        if lod:
            sides = max(3, sides - 2)
        if not (lod and lvl >= levels and not bare):
            g.tube(P, Rr, sides)
        if lvl >= levels or (lvl >= levels - 1 and species in DENSE_INNER):
            tips.append((P, lvl))
        if lvl >= levels:
            return
        k = sp["n"][min(lvl, len(sp["n"]) - 1)]
        if bare and lvl >= levels - 1:
            k = 3
        st = sp["start"][min(lvl, len(sp["start"]) - 1)]
        ang = math.radians(sp["ang"][min(lvl, len(sp["ang"]) - 1)])
        lr = sp["lr"][min(lvl, len(sp["lr"]) - 1)]
        for j in range(k):
            t = st + (1 - st) * (j + r.uniform(0.2, 0.8)) / k
            idx = min(len(P) - 2, int(t * (len(P) - 1)))
            pos = P[idx] + (P[idx + 1] - P[idx]) * (t * (len(P) - 1) - idx)
            pd = P[idx + 1] - P[idx]
            pd /= np.linalg.norm(pd) + 1e-9
            side = np.cross(pd, [0, 0, 1.0]) if abs(pd[2]) < 0.95 else np.array([1.0, 0, 0])
            side = _rot(side / np.linalg.norm(side), pd, phase + j * golden + r.uniform(-0.4, 0.4))
            cd = _rot(pd, np.cross(pd, side), ang * r.uniform(0.8, 1.2))
            L = length * lr * r.uniform(0.75, 1.15)
            if lvl == 0:
                L = H * lr * _shape(sp["shape"], (t - st) / (1 - st + 1e-9)) * r.uniform(0.85, 1.15)
            grow(pos, cd, L, rad * (1 - t * 0.6) * 0.55, lvl + 1, r.uniform(0, 6.28))

    trunk_len = H if sp["mono"] else H * r.uniform(0.38, 0.5)
    if species == "pine":
        trunk_len = H * 0.55
    grow((0, 0, 0), np.array([r.gauss(0, 0.05), r.gauss(0, 0.05), 1.0]), trunk_len, sp["trunk"], 0, r.uniform(0, 6))
    # leaf clusters along the outer twigs (spacing per species keeps crowns full without over-filling)
    if not bare:
        gap = SPACING[species] * (2.0 if lod else 1.0)
        for P, lvl in tips:
            seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
            Ltot = float(seg.sum())
            npts = max(per_tip, int(Ltot / gap))
            cum = np.concatenate([[0], np.cumsum(seg)])
            for q in range(npts):
                s_ = Ltot * (0.12 + 0.88 * (q + r.random()) / npts)
                idx = min(len(P) - 2, int(np.searchsorted(cum, s_) - 1))
                f = (s_ - cum[idx]) / (seg[idx] + 1e-9)
                c = P[idx] + (P[idx + 1] - P[idx]) * f + np.array([r.gauss(0, 0.12), r.gauss(0, 0.12), r.gauss(0, 0.08)])
                out = c - np.array([0, 0, H * 0.6])
                out[2] *= 0.6
                if species in ("cedar", "pine", "sequoia"):
                    nrm = np.array([r.gauss(0, 0.5), r.gauss(0, 0.5), 1.0])   # flat needle pads
                    g.card(c, card * (1.4 if lod else 1.0) * r.uniform(0.8, 1.2), nrm, r, stretch=0.8)
                elif species == "willow":
                    g.card(c, card * (1.4 if lod else 1.0) * r.uniform(0.7, 1.1), out + np.array([r.gauss(0, 1), r.gauss(0, 1), 0]), r,
                           stretch=r.uniform(1.2, 2.2), hang=True)
                else:
                    nrm = out / (np.linalg.norm(out) + 1e-9) + np.array([r.gauss(0, 0.5), r.gauss(0, 0.5), 0.5])
                    g.card(c, card * (1.4 if lod else 1.0) * r.uniform(0.75, 1.25), nrm, r)
    if bare:   # fine-twig cards around the outer crown read as the grey-brown haze of a winter tree
        for P, lvl in tips:
            if r.random() < 0.18:
                c = P[-1]
                out = c - np.array([0, 0, H * 0.5])
                g.card(c, r.uniform(1.4, 2.2), out + np.array([r.gauss(0, 1), r.gauss(0, 1), 0]), r)
    leafm = twig_mat() if bare else leaf_mat(species, leaf_col, seed % 7 + 1,
                                               0.5 if species in ("camphor", "osmanthus") else 0.3)
    mats = [bark_mat(species, sp["bark"]), leafm]
    me = g.build(name, mats)
    me["species"] = species
    me["bare"] = bare
    return me


def make_shrub(name, seed, kind="shrub", color="#3f5f2d", size=1.0):
    """Clipped round shrub (海桐 / 黄杨): short stems inside a dense ball of small leaf cards."""
    r = random.Random(seed)
    g = Mesh()
    rx, rz = 1.0 * size, 0.75 * size
    for k in range(70):
        while True:
            x, y, z = r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(-1, 1)
            if 0.55 < x * x + y * y + z * z <= 1:
                break
        g.card((x * rx, y * rx, rz + z * rz), 0.75 * size * r.uniform(0.8, 1.2),
               (x, y, z + 0.4), r)
    g.tube([(0, 0, 0), (0, 0, rz)], np.array([0.05, 0.04]), 4)
    me = g.build(name, [bark_mat("osmanthus", SPECIES["osmanthus"]["bark"]), leaf_mat("shrub", color, 9, 0.4)])
    me["species"] = "shrub"
    me["bare"] = False
    return me


def tree_set(winter=False, variants=4, lod_variants=3):
    """Prototype meshes per species (several variants each) plus far-distance LOD variants.
    Returns {species: [mesh, ...], species + "_lod": [mesh, ...], "shrub": [...]}."""
    out = {}
    for i, sp in enumerate(SPECIES):
        out[sp] = [make_tree(f"树_{sp}_{k}", sp, 100 * i + k + 7, winter) for k in range(variants)]
        out[sp + "_lod"] = [make_tree(f"树_{sp}_LOD_{k}", sp, 100 * i + k + 57, winter, lod=1)
                            for k in range(lod_variants)]
    out["shrub"] = [make_shrub(f"灌木_{k}", 900 + k, size=rng.uniform(0.8, 1.2)) for k in range(3)]
    return out


def place(protos, species, pts, coll, scale=(0.85, 1.15), name=None, far=None):
    """Linked duplicates (instancing: one mesh in memory per variant), random turn and size.
    far(x, y) -> True picks the LOD variants for trees no camera comes near."""
    n = 0
    for x, y in pts:
        key = species + "_lod" if far is not None and species + "_lod" in protos and far(x, y) else species
        me = rng.choice(protos[key])
        ob = bpy.data.objects.new(name or me.name.split(".")[0], me)
        coll.objects.link(ob)
        s = rng.uniform(*scale)
        ob.scale = (s * rng.uniform(0.92, 1.08), s * rng.uniform(0.92, 1.08), s * rng.uniform(0.9, 1.1))
        ob.rotation_euler = (rng.gauss(0, 0.02), rng.gauss(0, 0.02), rng.uniform(0, 6.28))
        ob.location = (x, y, 0)
        n += 1
    return n

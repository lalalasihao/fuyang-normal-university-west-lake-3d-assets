"""V3 外围城市：按小区成组布置住宅（同一小区同色、同高度、南北朝向、按日照间距成排），
多层住宅带坡屋顶，高层带屋顶机房和顶部收口，主干道沿街两三层商业裙房，西侧城中村低层房屋，
远处天际线按片区分组。外围城市是“示意性城区”：小区位置来自卫星图，具体楼栋、层数、颜色未逐栋核实。
"""
import math
import random

import bpy
from shapely.geometry import box as sbox

import build_campus as bc
import realism as R
import xihu_px as X

m = X.m
rng = random.Random(31)
SX0, SY1 = m(0, 0)
SX1, SY0 = m(2400, 2400)

# (wall, trim) pairs seen in the aerial photos around the campus: beige, peach, warm grey, light grey, brick-red trim
PALETTES = [("#d1bc98", "#9c7b5c"), ("#d9c0a6", "#a8775f"), ("#c4bdb1", "#7f7a72"), ("#d9d4cb", "#8d8f92"),
            ("#cba98e", "#8f5f4a"), ("#bdb3a2", "#6f6a62"), ("#ddcfb6", "#a8875f"), ("#b3aa9e", "#5f6468"),
            ("#c7a993", "#7d5848"), ("#a8a59f", "#55595c")]
ROOF_TILE = ["#8a5a47", "#6f6a66", "#7b4c3c", "#5d6670"]


def _mats():
    fac_res = R.facade("fac_res_v3", 2.9, 3.3, (0.14, 0.86), (0.26, 0.86), glass_c="#2b3640", frame="#c8c6c0",
                       band=(0.0, 0.07, "#d8d4ca"))
    fac_tower = R.facade("fac_tower_v3", 2.95, 3.0, (0.12, 0.88), (0.22, 0.88), glass_c="#2d3a45", frame="#9ea3a6",
                         band=(0.0, 0.06, "#d4d1c9"))
    fac_shop = R.facade("fac_shop_v3", 4.2, 4.5, (0.06, 0.94), (0.1, 0.72), glass_c="#33434d", frame="#6b6f73")
    fac_vill = R.facade("fac_village_v3", 3.0, 3.5, (0.3, 0.6), (0.35, 0.75), glass_c="#2c3236", frame="#6e6b66")
    return fac_res, fac_tower, fac_shop, fac_vill


def roof_sat():
    """Roofs of the buildings inside the satellite image take their colour from the image itself
    (top-down projection), so roof colours and rooftop clutter match the real city."""
    import os
    def make():
        b = R.NB("roof_sat")
        x0, y1 = m(0, 0)
        x1, y0 = m(2400, 2400)
        P = b.xyz(b.node("ShaderNodeTexCoord").outputs["Object"])
        u = b.math("DIVIDE", b.math("SUBTRACT", P[0], x0), x1 - x0)
        v = b.math("DIVIDE", b.math("SUBTRACT", P[1], y0), y1 - y0)
        tex = b.node("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                      "textures", "sat_full.jpg"), check_existing=True)
        tex.interpolation = "Cubic"
        tex.extension = "EXTEND"
        b.link(b.combine(u, v, 0), tex.inputs["Vector"])
        hs = b.node("ShaderNodeHueSaturation")
        hs.inputs["Saturation"].default_value = 0.85
        hs.inputs["Value"].default_value = 1.05
        b.link(tex.outputs["Color"], hs.inputs["Color"])
        b.link(hs.outputs["Color"], b.bsdf.inputs["Base Color"])
        b.bsdf.inputs["Roughness"].default_value = 0.85
        return b.m
    return R.cached(("roof_sat",), make)


def gable(C, x0, y0, x1, y1, z, rise, mat, name="坡屋顶"):
    """Gable roof along the long side of an axis-aligned rectangle (small overhang)."""
    o = 0.5
    x0, y0, x1, y1 = x0 - o, y0 - o, x1 + o, y1 + o
    if x1 - x0 >= y1 - y0:
        ym = (y0 + y1) / 2
        v = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z), (x0, ym, z + rise), (x1, ym, z + rise)]
        f = [[0, 1, 5, 4], [2, 3, 4, 5], [0, 4, 3], [1, 2, 5]]
    else:
        xm = (x0 + x1) / 2
        v = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z), (xm, y0, z + rise), (xm, y1, z + rise)]
        f = [[0, 4, 5, 3], [1, 2, 5, 4], [0, 1, 4], [2, 3, 5]]
    return R.mesh_obj(name, v, f, [mat], C)


def city(C, keepout):
    fac_res, fac_tower, fac_shop, fac_vill = _mats()
    roof_flat = R.roof_mat("roof_city", "#8e8b84")
    roof_img = roof_sat()
    tiles = [R.stone_panels("tile_%d" % i, c, 0.35, 0.25, 0.01, 0.12, 0.75) for i, c in enumerate(ROOF_TILE)]
    trim_m = {}
    tin = R.roof_mat("roof_tin", "#6f8fb3")
    n = 0

    def tmat(c):
        if c not in trim_m:
            trim_m[c] = R.plain("trim_" + c[1:], c, 0.75)
        return trim_m[c]

    def slab(x, y, w, d, floors, pal, roof="flat", fac=None):
        nonlocal n
        p = sbox(x, y, x + w, y + d)
        if p.intersects(keepout):
            return False
        fh = 2.95
        h = floors * fh
        inside = SX0 < x < SX1 - w and SY0 < y < SY1 - d
        rf = roof_img if inside else roof_flat
        ob = bc.prism(p, 0, h, "城区住宅", fac or fac_res, rf, C)
        ob["wall"] = R.srgb(pal[0])
        # top storey / parapet in the trim colour (most 小区 finish the top this way)
        cap = bc.prism(sbox(x - 0.25, y - 0.25, x + w + 0.25, y + d + 0.25), h, h + 1.2, "檐口", tmat(pal[1]),
                       roof_flat, C)
        if roof == "gable":
            gable(C, x, y, x + w, y + d, h + 1.2, min(w, d) * 0.32, rng.choice(tiles))
        elif roof == "crown":
            cw = min(w * 0.4, 9)
            cx = x + w / 2
            bc.prism(sbox(cx - cw / 2, y + d * 0.2, cx + cw / 2, y + d * 0.8), h + 1.2, h + 7.5, "屋顶机房",
                     tmat(pal[1]), roof_flat, C)
            for k in range(rng.randint(1, 2)):
                tx = x + rng.uniform(2, w - 4)
                R.box(C, "水箱", tx, y + 2, h + 1.2, tx + 2.4, y + 4, h + 3.4, tmat("#b8b6b0"))
        n += 1
        return True

    # residential districts from the satellite (pixel rectangles) split into 小区 of ~160–230 m
    districts = [((1905, 870, 2400, 1480), (6, 11), 0.15), ((1920, 0, 2400, 800), (6, 11), 0.2),
                 ((760, 1990, 1650, 2400), (6, 18), 0.35), ((1670, 2020, 2400, 2400), (6, 18), 0.3),
                 ((0, 1880, 720, 2400), (6, 18), 0.3), ((1300, 0, 1880, 640), (4, 8), 0.1),
                 ((0, 820, 560, 1150), (6, 11), 0.1)]
    for (x0, y0, x1, y1), (fmin, fmax), towers in districts:
        X0, Y1 = m(x0, y0)
        X1, Y0 = m(x1, y1)
        bw = rng.uniform(160, 230)
        bx = X0
        while bx < X1 - 40:
            by = Y0
            cw = min(bw, X1 - bx)
            while by < Y1 - 40:
                ch = min(rng.uniform(150, 220), Y1 - by)
                pal = rng.choice(PALETTES)
                tall = rng.random() < towers * 1.6
                if tall:
                    fl = rng.choice([18, 18, 24, 26, 30, 33])
                    w, d, gap = rng.uniform(26, 34), rng.uniform(15, 18), fl * 2.95 * 0.9
                    kind = "crown"
                else:
                    fl = rng.randint(fmin, fmax)
                    w, d, gap = rng.uniform(42, 66), rng.uniform(11.5, 13.5), max(fl * 2.95 * 1.25, 22)
                    kind = "gable" if fl <= 7 and rng.random() < 0.7 else "flat"
                y = by + 10
                while y + d < by + ch - 8:
                    x = bx + 10 + rng.uniform(0, 6)
                    while x + w < bx + cw - 8:
                        f2 = max(4, fl + rng.choice([0, 0, 0, -1, 1])) if not tall else fl
                        slab(x, y, w, d, f2, pal, kind, fac_tower if tall else fac_res)
                        x += w + rng.uniform(9, 16)
                    y += d + gap
                by += ch + rng.uniform(16, 26)       # city street between 小区
            bx += cw + rng.uniform(16, 26)
            bw = rng.uniform(160, 230)
    # shops along the three city roads facing the campus (2–3 floors, deep plan)
    for pts, w in X.ROADS[:3]:
        from shapely.geometry import LineString
        line = LineString([m(*p) for p in pts])
        for side in (1, -1):
            l2 = line.offset_curve(side * (w / 2 + 16))
            d = 10.0
            while d < l2.length - 30:
                a = l2.interpolate(d)
                b = l2.interpolate(d + 1)
                ang = math.atan2(b.y - a.y, b.x - a.x)
                if abs(math.sin(ang)) < 0.25 or abs(math.cos(ang)) < 0.25:
                    ln = rng.uniform(25, 60)
                    if abs(math.sin(ang)) < 0.25:
                        bx0, by0 = a.x, a.y - 7
                        bx1, by1 = a.x + ln * math.copysign(1, math.cos(ang)), a.y + 7
                    else:
                        bx0, by0 = a.x - 7, a.y
                        bx1, by1 = a.x + 7, a.y + ln * math.copysign(1, math.sin(ang))
                    p = sbox(min(bx0, bx1), min(by0, by1), max(bx0, bx1), max(by0, by1))
                    if not p.intersects(keepout):
                        ob = bc.prism(p, 0, rng.choice([2, 2, 3]) * 4.2, "沿街商铺", fac_shop, roof_img, C)
                        ob["wall"] = R.srgb(rng.choice(["#d6d1c7", "#c8beb0", "#dcd6cb", "#b9b2a6"]))
                        n += 1
                    d += ln + rng.uniform(6, 14)
                else:
                    d += 20
    # 城中村 / old low houses west and north-west of the campus: aligned to a local grid, flat or tin roofs
    for x0, y0, x1, y1 in ((0, 150, 1080, 820), (0, 1150, 600, 1850), (300, 820, 950, 1150)):
        X0, Y1 = m(x0, y0)
        X1, Y0 = m(x1, y1)
        y = Y0 + 4
        while y < Y1 - 10:
            x = X0 + rng.uniform(0, 8)
            row_d = rng.uniform(9, 12)
            while x < X1 - 12:
                w = rng.uniform(8, 15)
                if rng.random() < 0.7:
                    p = sbox(x, y, x + w, y + row_d)
                    if not p.intersects(keepout):
                        fl = rng.choice([2, 2, 3, 3, 3, 4, 5])
                        ob = bc.prism(p, 0, fl * 3.0, "低层民房", fac_vill, roof_img, C)
                        ob["wall"] = R.srgb(rng.choice(["#c9c0b2", "#b9ad9c", "#d2cabd", "#a99a87", "#b3aa9e", "#9d958b"]))
                        n += 1
                x += w + rng.uniform(0.5, 3.5)
            y += row_d + rng.uniform(3, 7)
    # skyline beyond the satellite image: groups of 6–14 towers, one palette and height range per group
    for k in range(38):
        a = rng.uniform(0, 2 * math.pi)
        rr = rng.uniform(1150, 3000)
        cx, cy = rr * math.cos(a), rr * math.sin(a)
        pal = rng.choice(PALETTES)
        fl0 = rng.choice([11, 18, 26, 32])
        for i in range(rng.randint(3, 4)):
            for j in range(rng.randint(2, 4)):
                x = cx + i * rng.uniform(42, 52)
                y = cy + j * rng.uniform(60, 80)
                slab(x, y, rng.uniform(26, 34), rng.uniform(15, 18), fl0 + rng.randint(-2, 2), pal, "crown",
                     fac_tower)
    print("city v3 buildings:", n)

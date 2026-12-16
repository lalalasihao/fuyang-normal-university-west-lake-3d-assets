"""阜阳师范大学西湖校区 — v2 realistic model (Blender 5, Cycles).

Layout: satellite tracing in xihu_px.py (0.662 m/px, north up), corrected with the
building names on the school's naming page and jim's photos. Landmarks are hand-built in
landmarks_v2.py; everything else uses procedural PBR materials from realism.py.

Run:
  bvenv/bin/python xihu_v2.py OUTDIR --stills north_gate south_gate ... [--res 1920x1080] [--samples 64]
  bvenv/bin/python xihu_v2.py OUTDIR --blend-only
"""
import argparse
import json
import math
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import bpy  # noqa: E402
import build_campus as bc  # noqa: E402
import realism as R  # noqa: E402
import landmarks_v2 as LM  # noqa: E402
import xihu_px as X  # noqa: E402
from shapely import affinity  # noqa: E402
from shapely.geometry import LineString, Point, Polygon, box as sbox  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

m, S = X.m, X.S
rng = random.Random(5)
SAT = os.path.join(os.path.dirname(HERE), "textures", "sat_full.jpg")


def mrect(x0, y0, x1, y1):
    return Polygon([m(x0, y1), m(x1, y1), m(x1, y0), m(x0, y0)])


def mpoly(pts):
    return Polygon([m(*p) for p in pts])


# ------------------------------------------------------------------ key positions (metres)
JX = m(*X.JINGXING)
NG = m(*X.NORTH_GATE)
SG = m(*X.SOUTH_GATE)
ZX = m(1431.5, 1277.5)                       # 正行楼 footprint centre
LIB = m(1411, 1336)                          # 逸夫图书馆: middle of its north face
LIB_ROT = math.degrees(math.atan2(-(1357 - 1315) * S, (1535 - 1287) * S))
FOUNTAIN = m(1392, 1472)
FLAG = (FOUNTAIN[0] + 1.5, FOUNTAIN[1] + 17)
DX_BLOCKS_PX = [(1015, 1647), (1154.5, 1674.5), (997, 1722.5), (1138.5, 1747.5)]   # 笃行楼 four blocks
DX_ROT = -10.0
BR = [m(*p) for p in X.BRIDGE]
TRACK_N = X.TRACKS[0]
GYM_PX = (1150, 790, 1350, 890)
STAND_PX = (1131, 935, 1161, 1080)

REPLACED = {"正行楼", "正行楼裙楼", "正行楼连廊", "西南楼4", "西南楼5", "西南楼6", "西南楼7", "西南中庭",
            "体育馆", "田径场看台", "中部小楼", "轴线东侧楼"}   # the last two are really the water axis
WATER_AXIS_PX = [(1374, 1522), (1352, 1645), (1328, 1795)]   # stepped pools from the 日晷 plaza to the south gate
# v2.1: traced boxes of 躬行5/4号楼 overlapped; the satellite shows a courtyard between them
FIXED_PX = {"西中楼4": (978, 1471, 1108, 1515), "西南楼1": (960, 1527, 1096, 1580)}
BUILDINGS = [(b[0],) + FIXED_PX.get(b[0], b[1:5]) + tuple(b[5:]) for b in X.BUILDINGS]
TILTED = {"西南楼1", "西南楼2", "西南楼3", "西中楼3", "西中楼4", "西中楼5"}   # follow the -8° grid of the SW quarter
WALLS = {"东北": "#dfe1e2", "东侧": "#e4ded2", "东楼": "#ebe9e4", "西中": "#e2e3e2", "西南": "#e9e8e4",
         "东南": "#ebe9e3", "扇形": "#e8e3d8", "中部": "#e6e1d6", "轴线": "#e6e1d6"}

CAPTIONS = {}   # name -> world (x, y, z) anchor for the 2-D captions


# ------------------------------------------------------------------ ground
def ground(C):
    # far ground: the same satellite image mirrored outward, so the city continues to the horizon
    x0, y1 = m(0, 0)
    x1, y0 = m(2400, 2400)
    E = 6000
    sw, sh = x1 - x0, y1 - y0
    v = [(-E, -E, -0.3), (E, -E, -0.3), (E, E, -0.3), (-E, E, -0.3)]
    ob = R.mesh_obj("远景地面", v, [[0, 1, 2, 3]], [R.image_mat("sat_far", SAT, desat=0.35, gain=0.85, mirror=True)], C)
    uv = ob.data.uv_layers.new(name="UVMap")
    for i, (x, y, _) in enumerate(v):
        uv.data[i].uv = ((x - x0) / sw, (y - y0) / sh)
    # satellite photo under everything outside the modelled campus (same image as the tracing)
    x0, y1 = m(0, 0)
    x1, y0 = m(2400, 2400)
    v = [(x0, y0, -0.1), (x1, y0, -0.1), (x1, y1, -0.1), (x0, y1, -0.1)]
    ob = R.mesh_obj("卫星底图", v, [[0, 1, 2, 3]], [R.image_mat("sat", SAT, desat=0.2, gain=0.92)], C)
    uv = ob.data.uv_layers.new(name="UVMap")
    for i, (u, w) in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[i].uv = (u, w)


def campus_surfaces(C):
    roads = [(LineString([m(*p) for p in pts]), w) for pts, w in X.ROADS]
    lawns = unary_union([mpoly(p) for p in X.LAWNS])
    road_geom = unary_union([l.buffer(w / 2, cap_style="flat", join_style="round") for l, w in roads])
    walk = unary_union([l.buffer(w / 2 + (4.5 if w >= 20 else 1.8), cap_style="flat", join_style="round")
                        for l, w in roads])
    plazas = unary_union([mpoly(p) for p in X.PLAZAS]
                         + [Point(*m(*c)).buffer(r * S + 1, quad_segs=24) for c, r in X.CIRCLES])
    bc.geom_to_mesh(lawns, 0.02, "草坪", R.grass(), C)
    bc.geom_to_mesh(walk.difference(road_geom), 0.05, "人行道", R.paving("sidewalk", "#aaa69d", "#9d988f", "#7f7b74",
                                                                          0.5, 0.25), C)
    bc.geom_to_mesh(road_geom, 0.07, "道路", R.asphalt(), C)
    bc.geom_to_mesh(plazas, 0.09, "广场", R.paving("plaza", "#c3beb3", "#b1ab9f", "#918b80", 0.8, 0.8), C)
    ring = R.paving("plaza_ring", "#9b8f80", "#8c8173", "#6f665b", 0.4, 0.4)
    for c, r in X.CIRCLES:
        g = Point(*m(*c)).buffer(r * S, quad_segs=32)
        bc.geom_to_mesh(g.difference(g.buffer(-2.4)), 0.1, "圆形铺装", ring, C)
        bc.geom_to_mesh(Point(*m(*c)).buffer(r * S * 0.22, quad_segs=24), 0.1, "圆心铺装", ring, C)
    # stepped water axis (pools with stone weirs) running south from the 日晷 plaza
    axis = LineString([m(*p) for p in WATER_AXIS_PX])
    bc.geom_to_mesh(axis.buffer(7.5, cap_style="flat"), 0.085, "水轴铺装",
                    R.paving("axis_paving", "#a29d92", "#938e84", "#78736b", 0.6, 0.3), C)
    pools = []
    d = 0.0
    while d < axis.length - 10:
        seg = LineString([axis.interpolate(d), axis.interpolate(d + 10.5)])
        pools.append(seg.buffer(3.0, cap_style="flat"))
        d += 12.0
    pools = unary_union(pools)
    bc.geom_to_mesh(pools.buffer(0.6), 0.3, "水池石沿", R.plain("pool_stone", "#bdb8ad", 0.6), C)
    bc.geom_to_mesh(pools, 0.36, "水轴水面", R.water(), C)
    water = unary_union([mpoly(p) for p in X.WATER] + [axis.buffer(7.5, cap_style="flat")])
    bc.geom_to_mesh(water.buffer(1.5), 0.08, "池岸", R.plain("pool_edge", "#cfcac0", 0.7), C)
    bc.geom_to_mesh(water, 0.11, "水池", R.water(), C)
    courts = unary_union([mpoly(p) for p in X.COURTS])
    bc.geom_to_mesh(courts, 0.08, "球场", R.rubber("court_acrylic", "#3f7d6c"), C)
    for p in X.COURTS:          # court line grid
        q = mpoly(p)
        x0, y0, x1, y1 = q.bounds
        lines = []
        for k in range(1, int((x1 - x0) // 19) + 1):
            lines.append(LineString([(x0 + 19 * k, y0), (x0 + 19 * k, y1)]).buffer(0.06))
        for k in range(1, int((y1 - y0) // 32) + 1):
            lines.append(LineString([(x0, y0 + 32 * k), (x1, y0 + 32 * k)]).buffer(0.06))
        lines.append(q.exterior.buffer(0.06))
        bc.geom_to_mesh(unary_union(lines), 0.085, "球场线", R.plain("line_white", "#eeeeea", 0.6), C)
    # lane markings on the three city roads
    white = R.plain("marking_white", "#e9e8e2", 0.6)
    yellow = R.plain("marking_yellow", "#d9b23a", 0.6)
    for line, w in roads[:3]:
        bc.geom_to_mesh(unary_union([line.offset_curve(d).buffer(0.08, cap_style="flat") for d in (0.2, -0.2)]),
                        0.08, "黄线", yellow, C)
        bc.geom_to_mesh(unary_union([line.offset_curve(d).buffer(0.1, cap_style="flat")
                                     for d in (w / 2 - 1.0, -(w / 2 - 1.0))]), 0.08, "边线", white, C)
        dashes = []
        for d in (4.4, 8.4, -4.4, -8.4):
            l2 = line.offset_curve(d)
            t = 0
            while t < l2.length - 6:
                seg = LineString([l2.interpolate(t), l2.interpolate(t + 6)])
                dashes.append(seg.buffer(0.08, cap_style="flat"))
                t += 15
        bc.geom_to_mesh(unary_union(dashes), 0.08, "车道虚线", white, C)
    return dict(roads=roads, road_geom=road_geom, walk=walk, plazas=plazas, lawns=lawns, water=water, courts=courts)


def tracks(C):
    out = []
    for i, t in enumerate(X.TRACKS):
        c = m(*t["center"])
        W, L = t["size_px"][0] * S, t["size_px"][1] * S
        r_ap = W / 2
        st = max(0.0, L - W)
        r_out, r_in = r_ap - 3.0, r_ap - 3.0 - 9.8
        inner, outer, apron = (bc.stadium(c, 90, r, st) for r in (r_in, r_out, r_ap))
        bc.geom_to_mesh(apron.difference(outer), 0.06, "跑道外圈", R.rubber("apron" + t["apron"], t["apron"]), C)
        bc.geom_to_mesh(outer.difference(inner), 0.09, "跑道", R.rubber("track" + t["color"], t["color"]), C)
        bc.geom_to_mesh(inner, 0.09, "足球场", R.turf("turf%d" % i, stripe=5.5, axis=1), C)
        lines = [bc.stadium(c, 90, r_in + (r_out - r_in) / 8 * k, st).exterior.buffer(0.05) for k in range(0, 9)]
        bc.geom_to_mesh(unary_union(lines), 0.1, "跑道线", R.plain("line_white", "#eeeeea", 0.6), C)
        # field markings
        fx, fy = c
        fl = [sbox(fx - 30, fy - 48, fx + 30, fy + 48).exterior.buffer(0.07),
              LineString([(fx - 30, fy), (fx + 30, fy)]).buffer(0.07),
              Point(fx, fy).buffer(9.15).exterior.buffer(0.07)]
        bc.geom_to_mesh(unary_union(fl), 0.1, "球场标线", R.plain("line_white", "#eeeeea", 0.6), C)
        out.append(apron)
    return out


# ------------------------------------------------------------------ generic campus buildings
def footprint(name, x0, y0, x1, y1):
    p = mrect(x0, y0, x1, y1)
    if name in TILTED:
        p = affinity.rotate(p, -8, origin="centroid")
    return p


def roof_clutter(C, poly, h, k=1):
    """Stair/lift housing and AC units on a flat roof."""
    inner = poly.buffer(-3)
    if inner.is_empty:
        return
    x0, y0, x1, y1 = inner.bounds
    st = R.plain("roof_box", "#d8d6cf", 0.7)
    ac = R.metal("ac_unit", "#b9bcbd", 0.5, 0.3)
    placed = 0
    k = max(k, int(inner.area // 1500) + 1)          # V3: more stair / lift housings on big roofs
    for _ in range(160):
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if not inner.contains(Point(x, y)):
            continue
        if placed < k:
            R.box(C, "楼梯间", x - 3, y - 2.2, h, x + 3, y + 2.2, h + 3.2, st, R.roof_mat())
        elif placed < k + 6 + int(inner.area // 400):
            R.box(C, "空调外机", x - 0.5, y - 0.35, h, x + 0.5, y + 0.35, h + 0.9, ac)
        else:
            break
        placed += 1


def generic_buildings(C):
    fac_a = R.facade("fac_generic", 3.6, 3.3, (0.2, 0.8), (0.27, 0.84))
    fac_dorm = R.facade("fac_dorm", 3.2, 3.6, (0.12, 0.62), (0.22, 0.86), frame="#8c9196")
    rim_m = R.plain("parapet", "#dcdad4", 0.7)
    roof = R.roof_mat()
    prints = []

    def make(name, poly, floors, fh, wall, fac, roofm=None):
        h = floors * fh
        ob = bc.prism(poly, 0, h, name, fac, roofm or roof, C)
        ob["wall"] = R.srgb(wall)
        rim = poly.difference(poly.buffer(-0.45))
        if not rim.is_empty:
            bc.prism(rim, h, h + 1.0, name + "_女儿墙", rim_m, rim_m, C)
        roof_clutter(C, poly, h)
        prints.append(poly)

    for name, x0, y0, x1, y1, floors, wall, glass, extra in BUILDINGS:
        if name in REPLACED:
            continue
        w = next((v for k, v in WALLS.items() if name.startswith(k)), wall)
        fac = fac_a
        if name == "东北玻璃楼":
            ob = bc.prism(footprint(name, x0, y0, x1, y1), 0, 13, name, LM.mats()["glass_big"], roof, C)
            prints.append(footprint(name, x0, y0, x1, y1))
            continue
        make(name, footprint(name, x0, y0, x1, y1), floors, extra.get("floor_h", 3.6), w, fac)
    for i, r in enumerate(X.DORMS):
        make(f"学生公寓{i + 1}", mrect(*r), 6, 3.2, "#efeeea", fac_dorm)
    make("公寓区综合楼", mrect(*X.DORM_BLOCK), 4, 4.0, "#e6e1d6", fac_a)
    fan = mrect(*X.FAN["rect"]).union(Point(*m(*X.FAN["disc"][0])).buffer(X.FAN["disc"][1] * S, quad_segs=24))
    make("扇形楼", fan, 4, 4.0, "#e8e3d8", fac_a)
    # gym: big hall with a ribbed light-blue metal roof
    gym = mrect(*GYM_PX)
    ob = bc.prism(gym, 0, 19, "体育馆", R.facade("fac_gym", 6.3, 4.0, (0.06, 0.94), (0.55, 0.9), wall="#e1e4e7",
                                                   glass_c="#2d4150"),
                  R.turf("roof_blue", "#7da6d6", "#8db1dc", 0.45, axis=1), C)
    prints.append(gym)
    # glass link between 正行楼 and the library
    lx0, _ = m(1418, 0)
    lx1, _ = m(1446, 0)
    R.box(C, "正行楼连廊", lx0, 5.0, 0, lx1, 36.0, 15.0, LM.mats()["glass"], roof)
    prints.append(sbox(lx0, 5, lx1, 36))
    return prints


# ------------------------------------------------------------------ city around the campus
CITY_PALETTE = ["#c9b190", "#b8977a", "#d8c7a8", "#a98d76", "#d5cfc4", "#9e8571", "#c4b49b", "#b5aa9b", "#a6978a", "#cfc0a6"]


def city(C, keepout):
    fac = R.facade("fac_city", 3.0, 3.0, (0.18, 0.78), (0.3, 0.8), glass_c="#2a3640", frame="#9a9890")
    roof = R.roof_mat("roof_city", "#8e8b84")
    roof_red = R.roof_mat("roof_red", "#8d5a48")
    roof_blue = R.roof_mat("roof_tin", "#6f8fb3")
    vill = R.facade("fac_village", 3.0, 3.5, (0.3, 0.6), (0.35, 0.75), glass_c="#2c3236", frame="#6e6b66")
    n = 0

    def add(poly, floors, kind="slab"):
        nonlocal n
        if poly.intersects(keepout):
            return
        h = floors * 3.0
        f = fac if kind != "village" else vill
        r = roof if kind != "village" else (roof_blue if rng.random() < 0.6 else roof)
        if kind == "slab" and floors <= 7 and rng.random() < 0.4:
            r = roof_red
        ob = bc.prism(poly, 0, h, "城区楼", f, r, C)
        ob["wall"] = R.srgb(rng.choice(CITY_PALETTE) if kind != "village" else rng.choice(["#d8d0c4", "#cfc6b8", "#e2ddd3"]))
        n += 1

    # residential districts traced from the satellite (pixel rectangles), rows of slabs + some towers
    districts = [((1905, 870, 2400, 1480), (6, 11), 0.15), ((1920, 0, 2400, 800), (6, 11), 0.2),
                 ((760, 1990, 1650, 2400), (6, 18), 0.35), ((1670, 2020, 2400, 2400), (6, 18), 0.3),
                 ((0, 1880, 720, 2400), (6, 18), 0.3), ((1300, 0, 1880, 640), (4, 8), 0.1),
                 ((0, 820, 560, 1150), (6, 11), 0.1)]
    for (x0, y0, x1, y1), (fmin, fmax), towers in districts:
        X0, Y1 = m(x0, y0)
        X1, Y0 = m(x1, y1)
        y = Y0 + 8
        while y < Y1 - 10:
            x = X0 + rng.uniform(4, 20)
            while x < X1 - 20:
                if rng.random() < towers:
                    w, d, fl = rng.uniform(18, 30), rng.uniform(16, 20), rng.randint(18, 30)
                else:
                    w, d, fl = rng.uniform(40, 70), rng.uniform(11, 14), rng.randint(fmin, fmax)
                if rng.random() < 0.9:
                    add(sbox(x, y, x + w, y + d), fl)
                x += w + rng.uniform(8, 18)
            y += rng.uniform(36, 48)
    # villages with low houses west/north-west of the campus
    for x0, y0, x1, y1 in ((0, 150, 1080, 820), (0, 1150, 600, 1850), (300, 820, 950, 1150)):
        X0, Y1 = m(x0, y0)
        X1, Y0 = m(x1, y1)
        for _ in range(int((X1 - X0) * (Y1 - Y0) / 900)):
            x, y = rng.uniform(X0, X1), rng.uniform(Y0, Y1)
            w, d = rng.uniform(9, 16), rng.uniform(8, 12)
            add(sbox(x, y, x + w, y + d), rng.choice([2, 2, 3, 3, 4]), "village")
    # high-rise clusters on the skyline beyond the satellite image
    for k in range(34):
        a = rng.uniform(0, 2 * math.pi)
        rr = rng.uniform(1150, 2900)
        cx, cy = rr * math.cos(a), rr * math.sin(a)
        for j in range(rng.randint(6, 14)):
            x, y = cx + rng.uniform(-150, 150), cy + rng.uniform(-150, 150)
            w, d = rng.uniform(24, 36), rng.uniform(16, 20)
            add(sbox(x, y, x + w, y + d), rng.randint(18, 33))
    print("city buildings:", n)


# ------------------------------------------------------------------ trees & lamps
def poisson(poly, spacing, limit):
    """Even random points in poly at least `spacing` apart (grid-accelerated)."""
    x0, y0, x1, y1 = poly.bounds
    cell = spacing / math.sqrt(2)
    grid = {}
    out = []
    tries = 0
    from shapely.prepared import prep
    P = prep(poly)
    while len(out) < limit and tries < limit * 30:
        tries += 1
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        gx, gy = int(x / cell), int(y / cell)
        ok = True
        for i in range(gx - 2, gx + 3):
            for j in range(gy - 2, gy + 3):
                q = grid.get((i, j))
                if q and (q[0] - x) ** 2 + (q[1] - y) ** 2 < spacing ** 2:
                    ok = False
                    break
            if not ok:
                break
        if ok and P.contains(Point(x, y)):
            grid[(gx, gy)] = (x, y)
            out.append((x, y))
    return out


def along(line, spacing, offset):
    pts = []
    for side in (offset, -offset):
        l2 = line.offset_curve(side)
        d = spacing / 2
        while d < l2.length:
            p = l2.interpolate(d)
            pts.append((p.x, p.y))
            d += spacing
    return pts


def vegetation(C, surf, prints, track_geoms, protos):
    from shapely.prepared import prep
    keep = [Point(*NG).buffer(48), sbox(NG[0] - 24, NG[1], NG[0] + 24, NG[1] + 70),
            affinity.rotate(sbox(SG[0] - 72, SG[1] - 62, SG[0] + 72, SG[1] + 24), -8, origin=(SG[0], SG[1])),
            sbox(NG[0] - 62, NG[1] - 27, NG[0] + 57, NG[1] + 42), sbox(JX[0] - 80, JX[1] - 30, JX[0] + 80, JX[1] + 6),
            Point(*FOUNTAIN).buffer(16), Point(*LIB).buffer(25),
            LineString(BR).buffer(10)]
    blocked = unary_union([p.buffer(4) for p in prints] + [surf["walk"].buffer(0.8), surf["plazas"].buffer(1),
                                                          surf["water"].buffer(2), surf["courts"].buffer(2)]
                          + [t.buffer(3) for t in track_geoms] + keep)
    B = prep(blocked)
    tot = 0

    def put(kind, pts, scale=(0.85, 1.2)):
        nonlocal tot
        pts = [p for p in pts if not B.contains(Point(p))]
        tot += R.place(protos, kind, pts, C, scale)

    # street trees
    for line, w in surf["roads"][:3]:
        pts = along(line, 8.0, w / 2 + 2.2)
        put("broad", pts[0::2], (0.75, 0.95))
        put("young", pts[1::2], (0.9, 1.1))
    for line, w in surf["roads"][3:]:
        put("broad" if w > 8 else "young", along(line, 9.0, w / 2 + 2.6), (0.8, 1.05))
        put("shrub", along(line, 2.4, w / 2 + 1.3), (0.8, 1.0))
    # rows of trees along both sides of the water axis
    axis = LineString([m(*p) for p in WATER_AXIS_PX])
    R.place(protos, "broad", along(axis, 7.0, 11.0), C, (0.8, 1.0))
    # axis plaza between 景行楼 and 正行楼: tree grid both sides (photo 03_111)
    ax = mpoly(X.PLAZAS[1])
    x0, y0, x1, y1 = ax.bounds
    for x in (x0 + 4, x0 + 11, x1 - 11, x1 - 4):
        R.place(protos, "young", [(x, y) for y in range(int(y0) + 6, int(y1) - 4, 8)], C, (0.9, 1.1))
    # parkland: mixed broadleaf, upright and evergreen trees
    lawn = surf["lawns"]
    pts = poisson(lawn, 7.0, 4200)
    pts = [p for p in pts if not B.contains(Point(p))]
    rng.shuffle(pts)
    n = len(pts)
    put("broad", pts[: int(n * 0.55)])
    put("oval", pts[int(n * 0.55): int(n * 0.8)])
    put("pine", pts[int(n * 0.8): int(n * 0.9)], (0.8, 1.1))
    put("shrub", pts[int(n * 0.9):], (1.2, 1.8))
    # hedges along building aprons
    hedge = []
    for p in prints:
        hedge += [(q.x, q.y) for q in (p.buffer(5).exterior.interpolate(d) for d in range(0, int(p.length + 40), 3))]
    hb = prep(unary_union([p.buffer(4.5) for p in prints] + [surf["walk"], surf["plazas"]]))
    hedge = [h for h in hedge if not hb.contains(Point(h)) and lawn.contains(Point(h)) and rng.random() < 0.7]
    tot += R.place(protos, "shrub", hedge, C, (0.7, 1.0))
    print("trees and shrubs:", tot)


def lamps(C, surf):
    n = 0
    for line, w in surf["roads"][:3]:
        n += R.lamps_along(line, 36, w / 2 + 0.6, C)
    for line, w in surf["roads"][3:]:
        n += R.lamps_along(line, 28, w / 2 + 0.8, C)
    sq = mpoly(X.PLAZAS[0])
    x0, y0, x1, y1 = sq.bounds
    me = R.lamp_mesh()
    for x, rot in ((x0 + 3, 0.0), (x1 - 3, math.pi)):
        for y in range(int(y0) + 8, int(y1) - 4, 18):
            ob = bpy.data.objects.new("lamp", me)
            C.objects.link(ob)
            ob.location = (x, y, 0)
            ob.rotation_euler.z = rot
            n += 1
    print("lamps:", n)


# ------------------------------------------------------------------ landmarks
def landmarks(C):
    prints = []
    LM.north_gate(C, NG, 180)
    CAPTIONS["北门"] = (NG[0] - 5, NG[1], 25)
    LM.south_gate(C, SG, -8)
    CAPTIONS["南门"] = (SG[0], SG[1], 15)
    prints.append(affinity.rotate(sbox(SG[0] - 52, SG[1] - 8, SG[0] + 52, SG[1] + 8), -8, origin="centroid"))
    LM.jingxing(C, JX, 180)
    CAPTIONS["景行楼"] = (JX[0], JX[1] - 8, 48)
    prints.append(sbox(JX[0] - 73, JX[1] - 44, JX[0] + 73, JX[1] + 9))
    LM.zhengxing(C, ZX, 0)
    CAPTIONS["正行楼"] = (ZX[0], ZX[1], 58)
    prints.append(sbox(ZX[0] - 76, ZX[1] - 15, ZX[0] + 76, ZX[1] + 19))
    LM.library(C, LIB, LIB_ROT, FOUNTAIN, FLAG)
    a = math.radians(LIB_ROT)
    lc = (LIB[0] + 22 * math.sin(a), LIB[1] - 22 * math.cos(a))
    CAPTIONS["逸夫图书馆"] = (lc[0], lc[1], 24)
    prints.append(affinity.rotate(sbox(LIB[0] - 88, LIB[1] - 52, LIB[0] + 88, LIB[1] + 1), LIB_ROT,
                                  origin=(LIB[0], LIB[1])))
    # 笃行楼: blocks in a frame rotated DX_ROT around their centroid
    W = [m(*p) for p in DX_BLOCKS_PX]
    cx, cy = sum(p[0] for p in W) / 4, sum(p[1] for p in W) / 4
    a = math.radians(-DX_ROT)
    local = [((x - cx) * math.cos(a) - (y - cy) * math.sin(a), (x - cx) * math.sin(a) + (y - cy) * math.cos(a))
             for x, y in W]
    LM.duxing(C, (cx, cy), DX_ROT, local)
    CAPTIONS["笃行楼"] = (cx, cy, 30)
    prints.append(affinity.rotate(sbox(cx - 100, cy - 45, cx + 100, cy + 45), DX_ROT, origin=(cx, cy)))
    LM.bridge(C, BR[0], BR[1])
    CAPTIONS["追梦桥"] = ((BR[0][0] + BR[1][0]) / 2, (BR[0][1] + BR[1][1]) / 2, 10)
    # track grandstand and light masts
    sx0, sy1 = m(STAND_PX[0], STAND_PX[1])
    sx1, sy0 = m(STAND_PX[2], STAND_PX[3])
    LM.grandstand(C, sx0, sy0, sx1, sy1, face_east=True)
    prints.append(sbox(sx0 - 2, sy0, sx1 + 6, sy1))
    tc = m(*TRACK_N["center"])
    for dx in (-60, 60):
        for dy in (-82, 82):
            LM.light_mast(C, tc[0] + dx, tc[1] + dy)
    # names below follow the official campus plan (09_补充核对资料), matched building by building
    # against the satellite traces; 励行楼 / 汉风楼 A–C stay unlabelled until verified
    CAPTIONS["西操场"] = (tc[0], tc[1], 4)
    CAPTIONS["南操场"] = tuple(m(*X.TRACKS[1]["center"])) + (4,)
    CAPTIONS["体育馆"] = tuple(m(1250, 840)) + (22,)
    CAPTIONS["汉风楼"] = tuple(m(1772, 926)) + (24,)
    CAPTIONS["躬行楼组团"] = tuple(m(1105, 1500)) + (24,)
    CAPTIONS["博雅西苑"] = tuple(m(770, 1440)) + (22,)
    CAPTIONS["博雅东苑（宿舍区1）"] = tuple(m(1740, 1210)) + (22,)
    CAPTIONS["博雅东苑（宿舍区2）"] = tuple(m(1565, 1608)) + (22,)
    gx = {"躬行6号楼（实验楼F）": "西中楼3", "躬行5号楼（实验楼E）": "西中楼4", "躬行4号楼（实验楼D）": "西南楼1",
          "躬行3号楼（实验楼C）": "西中楼5", "躬行2号楼（实验楼B）": "西南楼2", "躬行1号楼（实验楼A）": "西南楼3"}
    for label, nm in gx.items():
        b = next(b for b in BUILDINGS if b[0] == nm)
        CAPTIONS[label] = tuple(m((b[1] + b[3]) / 2, (b[2] + b[4]) / 2)) + (19,)
    return prints


# ------------------------------------------------------------------ views
# name: (camera position, look-at point, lens mm, sun azimuth, sun elevation, captions)
def views():
    a = math.radians(LIB_ROT)

    def lib_local(x, y):
        return (LIB[0] + x * math.cos(a) - y * math.sin(a), LIB[1] + x * math.sin(a) + y * math.cos(a))
    lc = lib_local(-20, -300)
    lt = lib_local(0, -25)
    W = [m(*p) for p in DX_BLOCKS_PX]
    dc = (sum(p[0] for p in W) / 4, sum(p[1] for p in W) / 4)
    gc = m(1110, 1520)
    return {
        "north_gate": ((NG[0] + 22, NG[1] + 62, 9), (NG[0] - 4, NG[1] - 30, 14), 24, 62, 36, ["北门", "景行楼"]),
        "south_gate": ((SG[0] - 22, SG[1] - 96, 24), (SG[0] - 3, SG[1] + 10, 5), 30, 140, 42, ["南门"]),
        "jingxing": ((JX[0] + 4, JX[1] + 92, 9), (JX[0], JX[1] - 20, 20), 20, 62, 36, ["景行楼"]),
        "library": ((lc[0], lc[1], 58), (lt[0], lt[1], 14), 32, 140, 42, ["逸夫图书馆", "正行楼"]),
        "duxing": ((dc[0] - 150, dc[1] - 210, 95), (dc[0] + 5, dc[1] + 5, 8), 30, 140, 42, ["笃行楼", "躬行楼组团"]),
        "panorama": ((-110, -900, 470), (10, -10, 0), 30, 130, 42,
                     ["景行楼", "正行楼", "逸夫图书馆", "笃行楼", "汉风楼", "躬行楼组团", "追梦桥", "西操场",
                      "南门", "博雅西苑", "南操场"]),
        "gongxing": ((gc[0] + 110, gc[1] - 215, 250), (gc[0] - 5, gc[1] + 10, 0), 30, 140, 42,
                     ["躬行1号楼（实验楼A）", "躬行2号楼（实验楼B）", "躬行3号楼（实验楼C）", "躬行4号楼（实验楼D）",
                      "躬行5号楼（实验楼E）", "躬行6号楼（实验楼F）"]),
    }


def setup_camera():
    sc = bpy.context.scene
    cd = bpy.data.cameras.new("drone")
    cd.clip_end = 12000
    cd.clip_start = 0.5
    cam = bpy.data.objects.new("drone", cd)
    sc.collection.objects.link(cam)
    tgt = bpy.data.objects.new("drone_target", None)
    sc.collection.objects.link(tgt)
    con = cam.constraints.new("TRACK_TO")
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    sc.camera = cam
    return cam, tgt


def set_view(cam, tgt, sun, v):
    pos, look, lens, az, el, _ = v
    cam.location = pos
    tgt.location = look
    cam.data.lens = lens
    sun.rotation_euler = (math.radians(90 - el), 0, math.radians(180 - az))
    sky = bpy.context.scene.world.node_tree.nodes.get("Sky Texture")
    if sky:
        sky.sun_rotation = math.radians(az)
        sky.sun_elevation = math.radians(el)
    bpy.context.view_layer.update()


def caption_points(cam, names):
    from bpy_extras.object_utils import world_to_camera_view
    sc = bpy.context.scene
    out = []
    for n in names:
        p = CAPTIONS.get(n)
        if not p:
            continue
        from mathutils import Vector
        co = world_to_camera_view(sc, cam, Vector(p))
        if co.z > 0 and 0.03 < co.x < 0.97 and 0.05 < co.y < 0.95:
            out.append([n, co.x, 1 - co.y, 0.0])
    # lift a caption whose box would overlap one already placed
    out.sort(key=lambda c: -c[2])
    for i, c in enumerate(out):
        for d in out[:i]:
            while abs((c[2] - c[3]) - (d[2] - d[3])) < 0.05 and abs(c[1] - d[1]) < 0.09:
                c[3] += 0.05
    return [tuple(c) for c in out]


def draw_captions(src, dst, caps):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(src).convert("RGBA")
    W, H = im.size
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f = ImageFont.truetype(R.FONT, int(H * 0.026))
    for n, x, y, lift in caps:
        px, py = x * W, y * H
        ly = py - H * (0.06 + lift)
        tw = d.textlength(n, font=f)
        pad = H * 0.008
        d.line([(px, py), (px, ly)], fill=(255, 255, 255, 220), width=max(2, H // 500))
        d.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(255, 255, 255, 240))
        d.rounded_rectangle([px - tw / 2 - pad * 1.6, ly - H * 0.026 - pad * 2, px + tw / 2 + pad * 1.6, ly],
                            radius=pad * 1.4, fill=(20, 32, 44, 170))
        d.text((px, ly - pad - H * 0.013), n, font=f, fill=(255, 255, 255, 255), anchor="mm")
    Image.alpha_composite(im, ov).convert("RGB").save(dst)


# ------------------------------------------------------------------ main
def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    C_g = R.collection("地面与道路")
    C_b = R.collection("校园建筑")
    C_l = R.collection("重点建筑")
    C_t = R.collection("树木")
    C_f = R.collection("路灯")
    C_c = R.collection("周边城区")
    C_p = R.collection("树木原型")
    t0 = time.time()
    ground(C_g)
    surf = campus_surfaces(C_g)
    tg = tracks(C_g)
    prints = generic_buildings(C_b)
    prints += landmarks(C_l)
    keepout = unary_union([surf["lawns"].buffer(15), surf["road_geom"].buffer(6)])
    city(C_c, keepout)
    protos = R.tree_set(C_p)
    vegetation(C_t, surf, prints, tg, protos)
    lamps(C_f, surf)
    C_p.hide_render = True
    bpy.context.view_layer.layer_collection.children[C_p.name].exclude = True
    sun = R.sun_and_sky(125, 42, strength=0.8, sun_energy=6.0, haze=0.0)
    R.haze_compositor("#9fb6cf", 0.16)
    cam, tgt = setup_camera()
    print("built in %.0fs" % (time.time() - t0))
    return cam, tgt, sun


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--stills", nargs="*", default=[])
    ap.add_argument("--res", default="1920x1080")
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--blend-only", action="store_true")
    ap.add_argument("--save-blend", action="store_true")
    ap.add_argument("--snow", action="store_true", help="snow scene (snow cover, overcast, falling flakes)")
    ap.add_argument("--blend-name", default="西湖校区3D模型_v2.blend")
    ap.add_argument("--animate", action="store_true", help="加入 54 秒无人机镜头动画（30 帧/秒）")
    ap.add_argument("--track-dir", default="", help="把相机轨迹 camera_path.json / .csv 写到这个目录")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    os.makedirs(a.outdir, exist_ok=True)
    cam, tgt, sun = build()
    if a.snow:
        import snow
        snow.apply(sun)
    w, h = map(int, a.res.split("x"))
    R.render_settings(a.samples, (w, h))
    V = views()
    set_view(cam, tgt, sun, V["panorama"])
    if a.snow:
        sun.rotation_euler = (math.radians(62), 0, math.radians(20))
    if a.animate:
        import animation
        animation.apply(cam, tgt)
        if a.snow:
            fl = snow.flakes(cam, count=20000, lens=20.0)
            snow.animate_flakes(fl)
        if a.track_dir:
            os.makedirs(a.track_dir, exist_ok=True)
            animation.export(cam, os.path.join(a.track_dir, "camera_path.json"),
                             os.path.join(a.track_dir, "camera_path.csv"))
    if a.blend_only or a.save_blend:
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(a.outdir, a.blend_name), compress=True)
    if a.blend_only:
        return
    sc = bpy.context.scene
    info = {}
    for name in a.stills:
        set_view(cam, tgt, sun, V[name])
        if a.snow:
            sun.rotation_euler = (math.radians(62), 0, math.radians(20))
            snow.flakes(cam)
        raw = os.path.join(a.outdir, f"{name}_raw.png")
        sc.render.filepath = raw
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        caps = caption_points(cam, V[name][5])
        draw_captions(raw, os.path.join(a.outdir, f"{name}.png"), caps)
        info[name] = dict(seconds=round(time.time() - t0), captions=caps)
        print("rendered", name, info[name])
        json.dump(info, open(os.path.join(a.outdir, "render_info.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

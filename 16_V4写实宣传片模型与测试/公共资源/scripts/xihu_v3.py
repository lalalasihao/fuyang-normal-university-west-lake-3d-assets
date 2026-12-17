"""阜阳师范大学西湖校区 V3 写实增强版：总入口。

在 V2（xihu_v2.py）的校园布局和标志建筑基础上，替换 / 增加：
  trees_v3   多树种程序化植被（冬季落叶树为光枝）
  sky_v3     晴天积云天空 / 雪天阴天天空
  city_v3    分小区布置、立面多样的外围城市
  props_v3   车辆、自行车、行人、广场铺装纹样、校园附属设施
  mats_v3    建筑 PBR 材质升级（石材、涂料、玻璃、金属、接缝、污渍、随机变化）
  snow_v3    雪景：积雪厚度、道路车辙与融雪、树木挂雪、冬季天空
用法（Blender 5.3.1）：
  blender -b --python xihu_v3.py -- 输出目录 [--snow] [--stills 名称 ...] [--res 1920x1080] [--samples 128]
                                    [--animate] [--blend-only] [--blend-name 文件名] [--track-dir 目录]
"""
import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import bpy  # noqa: E402
from shapely.geometry import LineString, Point  # noqa: E402
from shapely.ops import unary_union  # noqa: E402
from shapely.prepared import prep  # noqa: E402
from shapely import affinity  # noqa: E402
from shapely.geometry import box as sbox  # noqa: E402

import realism as R  # noqa: E402
import xihu_v2 as V2  # noqa: E402
import xihu_px as X  # noqa: E402
import trees_v3 as T  # noqa: E402
import sky_v3  # noqa: E402

rng = T.rng


# ------------------------------------------------------------------ vegetation
def camera_points():
    """Every place a camera goes: the flight path (sampled) and all still / close-up positions."""
    import animation_v3
    pts = list(animation_v3.camera_points(step=6))
    for v in list(V2.views().values()) + list(close_views().values()):
        pts.append(v[0])
    return pts


LOD_DIST = 320.0     # metres from the nearest camera position beyond which trees use the LOD variants


def far_test():
    import numpy as np
    P = np.array(camera_points())

    def far(x, y):
        d = np.sqrt((P[:, 0] - x) ** 2 + (P[:, 1] - y) ** 2 + P[:, 2] ** 2)
        return bool(d.min() > LOD_DIST)
    return far


def vegetation(C, surf, prints, track_geoms, protos):
    NG, SG, JX = V2.NG, V2.SG, V2.JX
    FAR = far_test()
    keep = [Point(*NG).buffer(48), sbox(NG[0] - 24, NG[1], NG[0] + 24, NG[1] + 70),
            affinity.rotate(sbox(SG[0] - 72, SG[1] - 62, SG[0] + 72, SG[1] + 24), -8, origin=(SG[0], SG[1])),
            sbox(NG[0] - 62, NG[1] - 27, NG[0] + 57, NG[1] + 42), sbox(JX[0] - 80, JX[1] - 30, JX[0] + 80, JX[1] + 6),
            Point(*V2.FOUNTAIN).buffer(16), Point(*V2.LIB).buffer(25), LineString(V2.BR).buffer(10)]
    blocked = unary_union([p.buffer(4) for p in prints] + [surf["walk"].buffer(0.8), surf["plazas"].buffer(1),
                                                          surf["water"].buffer(2), surf["courts"].buffer(2)]
                          + [t.buffer(3) for t in track_geoms] + keep)
    B = prep(blocked)
    tot = 0

    def put(sp, pts, scale=(0.85, 1.15)):
        nonlocal tot
        pts = [p for p in pts if not B.contains(Point(p))]
        tot += T.place(protos, sp, pts, C, scale, far=FAR)

    roads = surf["roads"]
    # city streets: 悬铃木 rows (the common street tree in 阜阳), a few 香樟
    for line, w in roads[:3]:
        pts = V2.along(line, 8.0, w / 2 + 2.2)
        put("plane", [p for i, p in enumerate(pts) if i % 5], (0.75, 0.95))
        put("camphor", pts[::5], (0.7, 0.9))
    # campus roads: 香樟 on the wide ones, 银杏 / 桂花 on lanes, clipped shrubs at the kerb
    for i, (line, w) in enumerate(roads[3:]):
        pts = V2.along(line, 9.0, w / 2 + 2.6)
        put("camphor" if w > 8 else ("ginkgo" if i % 2 else "osmanthus"), pts, (0.75, 1.0))
        put("shrub", V2.along(line, 2.6, w / 2 + 1.3), (0.6, 0.85))
    # water axis: ginkgo rows (yellow-crowned rows in the snow aerial 137)
    axis = LineString([V2.m(*p) for p in V2.WATER_AXIS_PX])
    tot += T.place(protos, "ginkgo", V2.along(axis, 7.0, 11.0), C, (0.7, 0.9), far=FAR)
    # axis plaza between 景行楼 and 正行楼: rows of small deciduous trees in the lawn panels
    ax = V2.mpoly(X.PLAZAS[1])
    x0, y0, x1, y1 = ax.bounds
    for x in (x0 + 4, x0 + 11, x1 - 11, x1 - 4):
        tot += T.place(protos, "ginkgo", [(x, y) for y in range(int(y0) + 6, int(y1) - 4, 8)], C, (0.5, 0.65), far=FAR)
    # willows along the lake edges
    for poly in getattr(surf["water"], "geoms", [surf["water"]]):
        if poly.area < 400:
            continue
        ring = poly.exterior
        pts = [ring.interpolate(d) for d in range(0, int(ring.length), 11)]
        put("willow", [(p.x + rng.uniform(-2, 2), p.y + rng.uniform(-2, 2)) for p in pts], (0.8, 1.05))
    # pines in the rock gardens beside the 景行楼 plaza (photo 128)
    lawn = surf["lawns"]
    near_jx = lawn.intersection(sbox(JX[0] - 110, JX[1] + 5, JX[0] + 110, JX[1] + 95))
    if not near_jx.is_empty:
        put("pine", V2.poisson(near_jx, 9.0, 60), (0.8, 1.2))
    # parkland: mixed species with clusters (same species tends to be planted together)
    pts = V2.poisson(lawn, 6.5, 5200)
    pts = [p for p in pts if not B.contains(Point(p))]
    mix = [("camphor", 0.34), ("plane", 0.14), ("osmanthus", 0.14), ("cedar", 0.1), ("sequoia", 0.08),
           ("ginkgo", 0.08), ("pine", 0.04), ("shrub", 0.08)]
    groups = {k: [] for k, _ in mix}
    import random
    gr = random.Random(77)
    names = [k for k, _ in mix]
    weights = [w for _, w in mix]
    cell = 38.0
    pick = {}
    for p in pts:
        key = (int(p[0] // cell), int(p[1] // cell))
        if key not in pick or gr.random() < 0.25:
            sp = gr.choices(names, weights)[0]
            if key not in pick:
                pick[key] = sp
        else:
            sp = pick[key]
        groups[sp].append(p)
    for sp, ps in groups.items():
        put(sp, ps, (1.1, 1.7) if sp == "shrub" else (0.8, 1.15))
    # hedges along building aprons
    hedge = []
    for p in prints:
        hedge += [(q.x, q.y) for q in (p.buffer(5).exterior.interpolate(d) for d in range(0, int(p.length + 40), 3))]
    hb = prep(unary_union([p.buffer(4.5) for p in prints] + [surf["walk"], surf["plazas"]]))
    hedge = [h for h in hedge if not hb.contains(Point(h)) and lawn.contains(Point(h)) and rng.random() < 0.7]
    tot += T.place(protos, "shrub", hedge, C, (0.6, 0.85))
    lod = sum(1 for o in C.objects if "LOD" in o.data.name)
    print("trees and shrubs:", tot, "of which LOD:", lod)


# ------------------------------------------------------------------ build
def build(snow=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    C_g = R.collection("地面与道路")
    C_b = R.collection("校园建筑")
    C_l = R.collection("重点建筑")
    C_t = R.collection("树木")
    C_f = R.collection("路灯")
    C_c = R.collection("周边城区")
    C_p = R.collection("树木原型")
    C_x = R.collection("车辆行人与设施")
    t0 = time.time()
    V2.ground(C_g)
    surf = V2.campus_surfaces(C_g)
    tg = V2.tracks(C_g)
    prints = V2.generic_buildings(C_b)
    prints += V2.landmarks(C_l)
    keepout = unary_union([surf["lawns"].buffer(15), surf["road_geom"].buffer(6)])
    # V3: keep the low parts of the drone path clear of the (illustrative) city blocks, so no shot flies through a roof
    import animation_v3
    from shapely.geometry import Point as _P
    cps = list(animation_v3.camera_points(step=3)) + [v[0] for v in list(V2.views().values()) + list(close_views().values())]
    low = [_P(p[0], p[1]).buffer(18) for p in cps if p[2] < 120]
    keepout = unary_union([keepout] + low)
    try:
        import city_v3
        city_v3.city(C_c, keepout)
    except ImportError:
        V2.city(C_c, keepout)
    protos = T.tree_set(winter=snow, variants=4)
    vegetation(C_t, surf, prints, tg, protos)
    V2.lamps(C_f, surf)
    try:
        import props_v3
        props_v3.add_all(C_x, surf, prints, snow=snow)
    except ImportError:
        pass
    try:
        import mats_v3
        mats_v3.upgrade(snow=snow)
    except ImportError:
        pass
    if snow:
        sun = sky_v3.overcast()
    else:
        sun = sky_v3.sunny()
    R.haze_compositor("#a9bccd" if not snow else "#dfe3e7", 0.14 if not snow else 0.3)
    cam, tgt = V2.setup_camera()
    print("built in %.0fs" % (time.time() - t0))
    return cam, tgt, sun, surf


def set_view(cam, tgt, sun, v, snow=False):
    pos, look, lens = v[0], v[1], v[2]
    cam.location = pos
    tgt.location = look
    cam.data.lens = lens
    if not snow and len(v) > 4:
        az, el = v[3], v[4]
        sun.rotation_euler = (math.radians(90 - el), 0, math.radians(180 - az))
        sky = bpy.context.scene.world.node_tree.nodes.get("Sky Texture")
        if sky:
            sky.sun_rotation = math.radians(az)
            sky.sun_elevation = math.radians(el)
    bpy.context.view_layer.update()


def close_views():
    """Key-building close-ups (camera height 1.6–45 m), framed like the reference photos where possible."""
    NG, JX, SG, LIB, ZX = V2.NG, V2.JX, V2.SG, V2.LIB, V2.ZX
    a = math.radians(V2.LIB_ROT)

    def lib_local(x, y):
        return (LIB[0] + x * math.cos(a) - y * math.sin(a), LIB[1] + x * math.sin(a) + y * math.cos(a))
    lc, lt = lib_local(-14, -92), lib_local(0, -22)
    gc = V2.m(1110, 1520)
    W = [V2.m(*p) for p in V2.DX_BLOCKS_PX]
    dc = (sum(p[0] for p in W) / 4, sum(p[1] for p in W) / 4)
    return {
        # 03_083 / 03_121: the pillar and canopy from outside the gate, looking up
        "close_north_gate": ((NG[0] - 4, NG[1] + 20, 1.7), (NG[0] + 9, NG[1] - 2, 13), 20, 62, 36, ["北门"]),
        # 03_080: 景行楼 central glass link and the two columns with the red banners
        "close_jingxing": ((JX[0] + 6, JX[1] + 46, 2.0), (JX[0], JX[1] - 6, 17), 24, 62, 36, ["景行楼"]),
        # 03_117: 逸夫图书馆 on the axis behind the sundial / fountain
        "close_library": ((lc[0], lc[1], 6.0), (lt[0], lt[1], 13), 28, 140, 42, ["逸夫图书馆"]),
        # 03 南大门 入口构造（宣传片 00:05:50）: entrance from the city side
        "close_south_gate": ((SG[0] + 18, SG[1] - 48, 3.0), (SG[0] - 2, SG[1] + 2, 8), 24, 140, 42, ["南门"]),
        # 03_111: 正行楼 seen down the central road
        "close_zhengxing": ((ZX[0] + 4, ZX[1] + 125, 10), (ZX[0], ZX[1], 24), 30, 62, 36, ["正行楼"]),
        # 躬行楼组团 at roof height, east side
        "close_gongxing": ((gc[0] + 70, gc[1] - 95, 38), (gc[0] - 10, gc[1] + 10, 10), 28, 140, 42,
                           ["躬行1号楼（实验楼A）", "躬行2号楼（实验楼B）", "躬行3号楼（实验楼C）"]),
        # 笃行楼 four blocks, low oblique
        "close_duxing": ((dc[0] - 70, dc[1] - 105, 30), (dc[0], dc[1], 10), 28, 140, 42, ["笃行楼"]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--stills", nargs="*", default=[])
    ap.add_argument("--res", default="1920x1080")
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--blend-only", action="store_true")
    ap.add_argument("--snow", action="store_true")
    ap.add_argument("--blend-name", default="西湖校区3D模型_V3.blend")
    ap.add_argument("--animate", action="store_true")
    ap.add_argument("--track-dir", default="")
    ap.add_argument("--no-captions", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    os.makedirs(a.outdir, exist_ok=True)
    cam, tgt, sun, surf = build(snow=a.snow)
    if a.snow:
        import snow_v3
        snow_v3.apply(surf)
    w, h = map(int, a.res.split("x"))
    R.render_settings(a.samples, (w, h), exposure=-0.6 if not a.snow else -0.9)
    V = V2.views()
    V.update(close_views())
    set_view(cam, tgt, sun, V["panorama"], a.snow)
    if a.animate:
        import animation_v3 as animation
        animation.apply(cam, tgt)
        if a.snow:
            import snow_v3
            fl = snow_v3.flakes(cam, count=20000, lens=20.0)
            snow_v3.animate_flakes(fl)
        if a.track_dir:
            os.makedirs(a.track_dir, exist_ok=True)
            animation.export(cam, os.path.join(a.track_dir, "camera_path.json"),
                             os.path.join(a.track_dir, "camera_path.csv"))
    if a.blend_only:
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(a.outdir, a.blend_name), compress=True)
        return
    sc = bpy.context.scene
    info = {}
    for name in a.stills:
        v = V[name]
        set_view(cam, tgt, sun, v, a.snow)
        if a.snow:
            import snow_v3
            snow_v3.flakes(cam)
        raw = os.path.join(a.outdir, f"{name}_raw.png")
        sc.render.filepath = raw
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        caps = V2.caption_points(cam, v[5]) if len(v) > 5 and not a.no_captions else []
        if caps:
            V2.draw_captions(raw, os.path.join(a.outdir, f"{name}.png"), caps)
        info[name] = dict(seconds=round(time.time() - t0), captions=caps)
        print("rendered", name, info[name])
        json.dump(info, open(os.path.join(a.outdir, "render_info.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

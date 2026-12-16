"""V3 无人机镜头：按真实航拍宣传片的做法拆成 9 个镜头（硬切），每个镜头一段平稳运动。

V2 是一条 54 秒的连续路线，为了一口气飞完整个校园，局部速度超过 100 m/s，转向也偏急。
V3 改成分镜头：
- 每个镜头 6–8 秒，相机和注视点沿各自的平滑曲线（向心 Catmull-Rom）按弧长匀速运动，
  水平速度大多在 5–15 m/s，只有最后的高空拉远约 20 m/s（离地 400 m 以上，画面上看是慢的）；
- 整片第一帧淡入式缓起、最后一帧缓停，镜头之间直接切换；
- 关键帧逐帧烘焙（LINEAR），导出的轨迹与渲染完全一致；每个镜头最后一帧用 CONSTANT 插值，
  打开运动模糊时也不会把切点前后两个机位糊在一起；
- 时间线上有每个镜头的标记（marker），方便在剪辑软件或 Blender 里分段渲染。

坐标单位为米，+X 东，+Y 北，原点同 xihu_v2.py。30 帧/秒。
"""
import csv
import json
import math

import bpy

import xihu_v2 as V2

FPS = 30


def _lib(x, y):
    a = math.radians(V2.LIB_ROT)
    L = V2.LIB
    return (L[0] + x * math.cos(a) - y * math.sin(a), L[1] + x * math.sin(a) + y * math.cos(a))


def _centres():
    W = [V2.m(*p) for p in V2.DX_BLOCKS_PX]
    dc = (sum(p[0] for p in W) / 4, sum(p[1] for p in W) / 4)
    gc = V2.m(1110, 1520)
    return dc, gc


def shots():
    """(名称, 秒数, 相机控制点, 注视点控制点, 焦距 mm)。控制点个数可以不同，各自按弧长匀速。"""
    NG, JX, SG, ZX = V2.NG, V2.JX, V2.SG, V2.ZX
    dc, gc = _centres()
    l0, l1, lt = _lib(-14, -175), _lib(-6, -112), _lib(0, -22)
    return [
        ("01_北门外推近", 8.0,
         [(NG[0] + 12, NG[1] + 160, 48), (NG[0] + 20, NG[1] + 100, 22), (NG[0] + 19, NG[1] + 64, 11)],
         [(NG[0] - 2, NG[1] - 10, 12), (NG[0] - 4, NG[1] - 30, 14)], 24),
        ("02_穿过北门看景行楼", 7.0,
         [(NG[0] - 12, NG[1] + 34, 8.0), (NG[0] - 13, NG[1] + 2, 8.5), (NG[0] - 13, NG[1] - 40, 10.5)],
         [(JX[0] + 1, JX[1] + 4, 15), (JX[0], JX[1] - 20, 20)], 22),
        ("03_景行楼侧移升高", 7.0,
         [(JX[0] - 38, JX[1] + 70, 12), (JX[0] - 5, JX[1] + 78, 32), (JX[0] + 30, JX[1] + 70, 58)],
         [(JX[0], JX[1] - 8, 18), (JX[0], JX[1] - 30, 16)], 22),
        ("04_中轴线推向正行楼", 8.0,
         [(ZX[0] + 3, ZX[1] + 150, 28), (ZX[0] + 2, ZX[1] + 95, 40)],
         [(ZX[0], ZX[1], 24), (ZX[0], ZX[1], 30)], 28),
        ("05_逸夫图书馆", 7.0,
         [(l0[0], l0[1], 34), (l1[0], l1[1], 20)],
         [(lt[0], lt[1], 12), (lt[0], lt[1], 13)], 28),
        ("06_南门", 7.0,
         [(SG[0] - 52, SG[1] - 118, 40), (SG[0] - 28, SG[1] - 104, 28), (SG[0] - 2, SG[1] - 98, 22)],
         [(SG[0] - 3, SG[1] + 10, 6), (SG[0] - 3, SG[1] + 8, 5)], 30),
        ("07_笃行楼环绕", 7.0,
         [(dc[0] - 190, dc[1] - 150, 92), (dc[0] - 160, dc[1] - 195, 88), (dc[0] - 115, dc[1] - 225, 84)],
         [(dc[0], dc[1], 8), (dc[0] + 5, dc[1] + 5, 8)], 30),
        ("08_躬行楼组团", 7.0,
         [(gc[0] + 150, gc[1] - 160, 150), (gc[0] + 115, gc[1] - 195, 145), (gc[0] + 75, gc[1] - 215, 140)],
         [(gc[0], gc[1], 0), (gc[0] - 5, gc[1] + 10, 0)], 30),
        ("09_全景拉远", 8.0,
         [(-92, -745, 372), (-110, -900, 470)],
         [(10, -10, 0), (10, -10, 0)], 30),
    ]


def _catmull(P, t):
    """向心 Catmull-Rom，t∈[0,1] 是沿折线的弧长比例；两端外推一个点。"""
    if len(P) == 1:
        return P[0]
    pts = [tuple(2 * a - b for a, b in zip(P[0], P[1]))] + list(P) + [tuple(2 * a - b for a, b in zip(P[-1], P[-2]))]
    seg = [math.dist(P[i], P[i + 1]) for i in range(len(P) - 1)]
    tot = sum(seg) or 1.0
    s = t * tot
    i = 0
    while i < len(seg) - 1 and s > seg[i]:
        s -= seg[i]
        i += 1
    u = s / (seg[i] or 1.0)
    p0, p1, p2, p3 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]

    def tj(ti, a, b):
        return ti + max(math.dist(a, b), 1e-6) ** 0.5
    t0 = 0.0
    t1 = tj(t0, p0, p1)
    t2 = tj(t1, p1, p2)
    t3 = tj(t2, p2, p3)
    tt = t1 + (t2 - t1) * u

    def lerp(a, b, ta, tb):
        w = (tt - ta) / (tb - ta)
        return tuple(x + (y - x) * w for x, y in zip(a, b))
    A1, A2, A3 = lerp(p0, p1, t0, t1), lerp(p1, p2, t1, t2), lerp(p2, p3, t2, t3)
    B1, B2 = lerp(A1, A2, t0, t2), lerp(A2, A3, t1, t3)
    return lerp(B1, B2, t1, t2)


def _arc_table(P, n=400):
    """把样条参数重新按真实弧长均匀化（Catmull-Rom 的参数不是严格匀速）。"""
    pts = [_catmull(P, k / n) for k in range(n + 1)]
    acc = [0.0]
    for a, b in zip(pts, pts[1:]):
        acc.append(acc[-1] + math.dist(a, b))
    tot = acc[-1] or 1.0
    return pts, [x / tot for x in acc]


def _at(table, s):
    pts, acc = table
    lo, hi = 0, len(acc) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if acc[mid] < s:
            lo = mid
        else:
            hi = mid
    w = (s - acc[lo]) / ((acc[hi] - acc[lo]) or 1.0)
    return tuple(a + (b - a) * w for a, b in zip(pts[lo], pts[hi]))


def _ease(s, first, last, tot):
    """整片开头 0.8 秒缓起、结尾 0.8 秒缓停；中间的切点保持匀速。"""
    e = 0.8 / tot
    if first and s < e:
        return (s * s / (2 * e)) / (1 - e / 2)
    if last and s > 1 - e:
        r = 1 - s
        return 1 - (r * r / (2 * e)) / (1 - e / 2)
    if first and last:
        return s
    if first:
        return (s - e / 2) / (1 - e / 2)
    if last:
        return s / (1 - e / 2)
    return s


def frames():
    """逐帧 (帧号, 镜头名, 相机位置, 注视点, 焦距)。"""
    out = []
    f = 1
    S = shots()
    for k, (name, sec, cp, tp, lens) in enumerate(S):
        n = int(round(sec * FPS))
        ct, tt = _arc_table(cp), _arc_table(tp)
        for i in range(n):
            s = i / (n - 1)
            s = min(1.0, max(0.0, _ease(s, k == 0, k == len(S) - 1, sec)))
            out.append((f, name, _at(ct, s), _at(tt, s), lens))
            f += 1
    return out


FRAME_START = 1
FRAME_END = sum(int(round(s[1] * FPS)) for s in shots())


def camera_points(step=10):
    """供 LOD 判断用的相机位置样本。"""
    return [r[2] for r in frames()[::step]]


def apply(cam, tgt, scene=None):
    sc = scene or bpy.context.scene
    sc.render.fps = FPS
    sc.render.motion_blur_position = "START"   # 快门从帧起点开，切镜帧不会混入上一镜头
    rows = frames()
    sc.frame_start, sc.frame_end = rows[0][0], rows[-1][0]
    for ob in (cam, tgt):
        ob.animation_data_clear()
    cam.data.animation_data_clear()
    for mk in list(sc.timeline_markers):
        sc.timeline_markers.remove(mk)
    last_of_shot = set()
    prev = None
    for f, name, c, t, lens in rows:
        if name != prev:
            sc.timeline_markers.new(name, frame=f)
            if prev is not None:
                last_of_shot.add(f - 1)
            prev = name
        cam.location = c
        tgt.location = t
        cam.data.lens = lens
        cam.keyframe_insert("location", frame=f)
        tgt.keyframe_insert("location", frame=f)
        cam.data.keyframe_insert("lens", frame=f)
    for idb in (cam, tgt, cam.data):
        for fc in _fcurves(idb.animation_data.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT" if int(round(kp.co[0])) in last_of_shot else "LINEAR"
            fc.update()
    sc.frame_set(rows[0][0])


def _fcurves(act):
    if hasattr(act, "layers") and act.layers:
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    yield from bag.fcurves
    else:
        yield from act.fcurves


def export(cam, path_json, path_csv, scene=None):
    rows = frames()
    shots_meta = []
    for name, sec, cp, tp, lens in shots():
        fs = [r[0] for r in rows if r[1] == name]
        shots_meta.append(dict(name=name, frame_start=fs[0], frame_end=fs[-1], seconds=sec, lens_mm=lens,
                               camera_control_points=cp, target_control_points=tp))
    json.dump(dict(fps=FPS, frame_start=rows[0][0], frame_end=rows[-1][0],
                   units="metre, +X east, +Y north, +Z up; target = camera look-at point (Track To)",
                   note="hard cuts between shots; keys are baked per frame (LINEAR, CONSTANT on each shot's last frame)",
                   shots=shots_meta), open(path_json, "w"), ensure_ascii=False, indent=1)
    with open(path_csv, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "time_s", "shot", "cam_x", "cam_y", "cam_z", "target_x", "target_y", "target_z", "lens_mm"])
        for f, name, c, t, lens in rows:
            w.writerow([f, round((f - 1) / FPS, 3), name, *(round(v, 3) for v in c), *(round(v, 3) for v in t), lens])

"""V4 第九轮（4K 开渲后按你的意见改）。作为 upgrade_v4.py 的第 14 步 round9 应用。

  gate     北门 → 景行楼改成一个连续长镜头（第 166–405 帧，8 s）：先在门外东北侧低机位（约 6 m）给北门门柱和竖向校名牌特写、
           慢慢推近，再从门柱西侧约 11 m 处穿过大门（顶棚下、伸缩门上方约 6 m），沿中轴穿过北广场，边走边抬高，停在景行楼正面。
           仍拆成 C02（166–285）和 C03（286–405）两个相机，轨迹在第 285/286 帧首尾相接、速度连续，看起来是一个镜头；
           镜号和 28 镜编号不变（4K 输出目录、字幕都按镜号）。景行楼正面朝北，原来 C03 把太阳转到 330°（第 286 帧起），
           现在整个长镜头都要用这个太阳，所以太阳关键帧从第 286 帧提前到第 166 帧（切 C01 → C02 时换，切点看不出）。
  traffic  校外三条马路 12 条车道：原来每辆车速度各不相同，同一车道上快车会直接穿过慢车（C27 雪后南门、C14 汉风楼看得到
           两辆车叠在一起），还有车在车道起点叠成一堆等着出发。改为同一车道所有车同速（取该车道原速度中位数），
           每辆车保留原来的出发时间（很多车先隐藏在车道起点，到出发帧才显示开出），按同速推算位置，\n           再把同车道相邻两车拉开到至少 14 m，到车道尽头回到起点循环，全片（1–3660 帧）不会再重叠。
           校内 5 辆单车道车辆不变。
"""
import bisect
import csv
import json
import math
import os

import bpy
from mathutils import Vector

import camera_v4 as C
import round7_v4 as R7

STEPS = ("gate", "traffic")
F0, SPLIT, F1 = 166, 286, 405
LENS = 24
# 相机航点（m）：门外东北侧低机位 → 门柱西侧穿门 → 北广场 → 景行楼正面前上方
CAM = [(90.0, 362.0, 6.0), (72.0, 344.0, 6.0), (64.0, 332.0, 6.5), (58.0, 312.0, 10.0), (56.0, 300.0, 14.0)]
# 注视点随行进距离比例变化：先看校名牌中部，接近大门时转向中轴前方，最后落在景行楼正门（两立柱之间）
TGT = [(0.00, (78.0, 335.2, 10.0)), (0.18, (77.0, 334.0, 10.5)), (0.42, (62.0, 280.0, 11.0)), (1.00, (55.0, 232.0, 17.0))]
# 时间 → 行进距离比例：前 25% 时间只走 10%（特写慢推），中段穿门，最后 15% 缓停
EASE = [(0.0, 0.0), (0.25, 0.10), (0.85, 0.92), (1.0, 1.0)]
MIN_GAP_M = 14.0


def _mono(knots):
    """单调三次插值（Fritsch–Carlson），用于时间 → 距离比例。"""
    xs, ys = [k[0] for k in knots], [k[1] for k in knots]
    d = [(ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]) for i in range(len(xs) - 1)]
    m = [d[0]] + [0.0 if a * b <= 0 else 2 / (1 / a + 1 / b) for a, b in zip(d, d[1:])] + [d[-1]]

    def f(x):
        i = max(0, min(len(xs) - 2, bisect.bisect_right(xs, x) - 1))
        h = xs[i + 1] - xs[i]
        t = (x - xs[i]) / h
        return (ys[i] * (2 * t ** 3 - 3 * t ** 2 + 1) + m[i] * h * (t ** 3 - 2 * t ** 2 + t)
                + ys[i + 1] * (-2 * t ** 3 + 3 * t ** 2) + m[i + 1] * h * (t ** 3 - t ** 2))
    return f


def gate_track():
    """返回 {帧: (位置, 注视点)}，第 F0–F1 帧。"""
    ck = [(i, Vector(p)) for i, p in enumerate(CAM)]
    N = 4000
    pts = [C.hermite(ck, (len(CAM) - 1) * i / N) for i in range(N + 1)]
    S = [0.0]
    for a, b in zip(pts, pts[1:]):
        S.append(S[-1] + (b - a).length)
    L = S[-1]
    tk = [(u, Vector(p)) for u, p in TGT]
    ease = _mono(EASE)
    out = {}
    for f in range(F0, F1 + 1):
        u = ease((f - F0) / (F1 - F0))
        d = u * L
        j = min(max(bisect.bisect_left(S, d), 1), len(S) - 1)
        t = (d - S[j - 1]) / max(1e-9, S[j] - S[j - 1])
        out[f] = (pts[j - 1].lerp(pts[j], t), C.hermite(tk, u))
    return out, L


def _key_camera(cam, tr, a, b):
    if cam.animation_data:
        cam.animation_data_clear()
    cam.data.lens = LENS
    cam.rotation_mode = "QUATERNION"
    q0 = None
    for f in range(a, b + 1):
        loc, tgt = tr[f]
        q = (tgt - loc).to_track_quat("-Z", "Y")
        if q0 is not None and q.dot(q0) < 0:
            q.negate()
        q0 = q
        cam.location, cam.rotation_quaternion = loc, q
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_quaternion", frame=f)
    for fc in R7._fcurves(cam):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def _export(tr):
    """改写导出的逐帧轨迹 CSV 和分镜汇总 JSON 里第 F0–F1 帧（C02、C03）。"""
    p_csv = os.path.join(R7.TRACK_DIR, "V4_实际相机轨迹_逐帧.csv")
    p_js = os.path.join(R7.TRACK_DIR, "V4_实际相机轨迹_分镜汇总.json")
    rows = list(csv.DictReader(open(p_csv, encoding="utf-8-sig")))
    sp = {}
    for r in rows:
        f = int(r["frame"])
        if F0 <= f <= F1:
            loc, tgt = tr[f]
            v = 0.0 if f in (F0, SPLIT) else (loc - tr[f - 1][0]).length * 30
            sp[f] = v
            r.update(x=round(loc.x, 4), y=round(loc.y, 4), z=round(loc.z, 4), tx=round(tgt.x, 4), ty=round(tgt.y, 4),
                     tz=round(tgt.z, 4), lens=LENS, speed_m_s=round(v, 3))
    with open(p_csv, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    d = json.load(open(p_js, encoding="utf-8"))
    for s in d["shots"]:
        if s["id"] in ("C02", "C03"):
            a, b = s["start_frame"], s["end_frame"]
            v = [sp[f] for f in range(a + 1, b + 1)]
            s.update(lens_mm=LENS, min_height_m=round(min(tr[f][0].z for f in range(a, b + 1)), 1),
                     max_speed_m_s=round(max(v), 2), mean_speed_m_s=round(sum(v) / len(v), 2),
                     source="第九轮新机位：北门特写 → 穿门 → 景行楼，一个连续长镜头（C02+C03）",
                     subject="北门门柱竖向校名牌特写，从门柱西侧穿过大门，沿中轴穿过北广场到景行楼正面"
                     if s["id"] == "C02" else "接 C02：北广场 → 景行楼正面，边走边抬高")
    d["note"] = "第九轮：C02+C03 改为北门 → 景行楼连续长镜头；其余同第八轮"
    json.dump(d, open(p_js, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def gate(export=True):
    sc = bpy.context.scene
    if sc.get("v4_gate9"):
        return dict(skipped=True)
    tr, L = gate_track()
    for sid, a, b in (("C02", F0, SPLIT - 1), ("C03", SPLIT, F1)):
        cam = bpy.data.objects["V4_" + sid]
        _key_camera(cam, tr, a, b)
        mk = next(m for m in sc.timeline_markers if m.name == sid)
        assert mk.frame == a and mk.camera == cam, (sid, mk.frame)
    nsun = R7._move_sun_keys(F0, F1 + 1, SPLIT, F1 + 1)
    shots = json.loads(sc["v4_shots"])
    for s in shots:
        if s["id"] in ("C02", "C03"):
            s["adjust"] = "第九轮新机位：北门 → 景行楼连续长镜头"
    sc["v4_shots"] = json.dumps(shots, ensure_ascii=False)
    if export:
        _export(tr)
    sp = [(tr[f][0] - tr[f - 1][0]).length * 30 for f in range(F0 + 1, F1 + 1)]
    sc["v4_gate9"] = 1
    sc.frame_set(1)
    return dict(path_m=round(L, 1), max_speed=round(max(sp), 2), min_z=round(min(p.z for p, _ in tr.values()), 1),
                sun_fcurves=nsun)


# ------------------------------------------------------------------------------------------------ traffic
def _lane_len(curve_obj):
    s = curve_obj.matrix_world.to_scale()
    return curve_obj.data.splines[0].calc_length() * (abs(s.x) + abs(s.y)) / 2


def _hide_fc(o):
    return next((f for f in R7._fcurves(o) if f.data_path == "hide_render"), None)


def _rekey(fc, a, xa, vel, end):
    """保留第 a 帧之前的关键帧，从 (a, xa) 起以 vel 匀速行驶，到车道尽头回到起点循环，直到 end。"""
    keep = [(kp.co[0], kp.co[1]) for kp in fc.keyframe_points if kp.co[0] < a - 1e-6]
    pts, f, xx = keep + [(a, xa)], a, xa
    while True:
        if vel > 1e-9 and xx + vel * (end - f) >= 1.0:
            # 到车道尽头跳回起点：两个关键帧隔 0.02 帧（Blender 会合并相距 ≤0.01 帧的关键帧），且不跨整数帧
            fw = f + (1.0 - xx) / vel
            if math.ceil(fw) - fw < 0.03:
                fw = math.ceil(fw) - 0.03
            pts += [(fw, 1.0), (fw + 0.02, 0.0)]
            f, xx = fw + 0.02, 0.0
        else:
            pts.append((end, xx + vel * (end - f)))
            break
    fc.keyframe_points.clear()
    fc.keyframe_points.add(len(pts))
    for kp, (x, y) in zip(fc.keyframe_points, pts):
        kp.co = (x, y)
        kp.interpolation = "LINEAR"
    fc.extrapolation = "CONSTANT"
    fc.update()
    assert len(fc.keyframe_points) == len(pts), (fc.id_data.name, len(fc.keyframe_points), len(pts))


def _visible_conflict(lanes, Ls, step=2):
    """按分镜相机逐帧（隔 step 帧）找画面里看得到的追尾：同车道、都可见、都在画面内（300 m 以内）、间距 < MIN_GAP_M。
    返回 (车道, 后车, 前车, 帧) 或 None。镜头外的（包括车在车道中段出现时离前车太近）不管，已审过的车流不动。"""
    from bpy_extras.object_utils import world_to_camera_view
    sc = bpy.context.scene
    for s in json.loads(sc["v4_shots"]):
        cam = bpy.data.objects["V4_" + s["id"]]
        for f in range(s["start"], s["end"] + 1, step):
            sc.frame_set(f)
            for ln, cars in lanes.items():
                vis = []
                for o, fc, _h in cars:
                    if o.hide_render:
                        continue
                    v = world_to_camera_view(sc, cam, o.matrix_world.translation)
                    if 0 < v.z < 300 and -0.05 < v.x < 1.05 and -0.05 < v.y < 1.05:
                        vis.append((fc.evaluate(f), o.name, (o, fc)))
                vis.sort(key=lambda t: t[0])
                for a, b in zip(vis, vis[1:]):
                    if (b[0] - a[0]) * Ls[ln] < MIN_GAP_M:
                        return ln, a[2], b[2], f
    return None


def traffic():
    sc = bpy.context.scene
    if sc.get("v4_traffic9"):
        return dict(skipped=True)
    end = sc.frame_end + 1
    lanes = {}
    for o in bpy.data.objects:
        if not (o.name.startswith("行驶车辆") and o.parent is None):
            continue
        con = next((c for c in o.constraints if c.type == "FOLLOW_PATH" and c.target), None)
        fc = next((f for f in R7._fcurves(o) if f.data_path.endswith("offset_factor")), None)
        if con is None or fc is None or not con.target.name.startswith("车道_"):
            continue
        lanes.setdefault(con.target.name, []).append((o, fc, _hide_fc(o)))
    Ls = {ln: _lane_len(bpy.data.objects[ln]) for ln in lanes}
    fixed = []
    for _ in range(30):
        c = _visible_conflict(lanes, Ls)
        if c is None:
            break
        ln, (o, fc), (lead, _lfc), f = c
        k = [(kp.co[0], kp.co[1]) for kp in fc.keyframe_points]
        (a, xa), (b, xb) = next(((p, q) for p, q in zip(k, k[1:]) if p[0] <= f <= q[0]), (k[-2], k[-1]))
        vel0 = vel = (xb - xa) / max(1e-6, b - a)
        # 后车从这一段开始减速（每次 15%），直到在这一处跟在前车后面至少 MIN_GAP_M
        for _t in range(40):
            vel *= 0.85
            _rekey(fc, a, xa, vel, end)
            if (_lfc.evaluate(f) - fc.evaluate(f)) * Ls[ln] >= MIN_GAP_M:
                break
        fixed.append(dict(lane=ln, car=o.name, ahead=lead.name, frame=f, speed=f"{vel0 * Ls[ln] * 30:.1f}→{vel * Ls[ln] * 30:.1f} m/s"))
    assert _visible_conflict(lanes, Ls) is None
    sc["v4_traffic9"] = 1
    sc.frame_set(1)
    return dict(fixed=fixed)


def apply(mode=None, steps=None):
    steps = steps or [k for k in os.environ.get("V4_ROUND9_STEPS", ",".join(STEPS)).split(",") if k]
    st = {}
    for k in steps:
        st[k] = globals()[k]()
    print("round9_v4:", st)
    bpy.context.scene["v4_round9"] = str(st)
    return st

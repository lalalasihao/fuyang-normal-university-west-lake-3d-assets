"""V4 26 镜 120 秒（30 fps，第 1–3600 帧）相机。

· 机位、注视点、焦距、起止帧全部来自 15_V4宣传片制作执行包/02_相机分镜参数.json；时长不改
· 每个镜头一台相机，时间轴标记切换；S11 与 S12 共用一台相机、一条连续路径（第 1231–1500 帧，中间不停顿）
· 轨迹：按航点做三次 Hermite 插值（航点均分镜头时长，内部切线取相邻航点差，首尾切线 0.6 倍弦向速度，起步和收尾略缓，
  没有突然启停）；注视点同样插值；相机始终“看向”注视点，上方向为世界 Z，所以横滚为 0；不加抖动
· 修正：若检查发现穿模或离地不足，在 ADJUST 里写入新航点和原因（实际轨迹与原因都导出）
"""
import csv
import json
import math
import os

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PLAN = os.path.join(REPO, "15_V4宣传片制作执行包", "02_相机分镜参数.json")

# shot id -> dict(camera=[...], target=[...], lens=..., subject=..., reason="...")：检查后修正的航点。
# 第五轮（newsites_v4.py）：后半段四个雪景重复镜头改拍新地点，位置按 09 目录官方平面图和腾讯卫星图核对，
# 时长、切点、天气时间线不变。
ADJUST = {
    "S13": dict(camera=[[112, 132, 40], [136, 120, 42]], target=[[216, 250, 9], [232, 250, 10]], lens=35,
                subject="汉风楼（文科楼）：东北角 A 栋长楼和北侧院落式楼，云层压低",
                reason="原为正行楼（与 S06 同机位）的重复镜头，改拍汉风楼"),
    "S20": dict(camera=[[-34, -332, 24], [-34, -294, 20]], target=[[-34, -160, 2], [-33, -122, 4]], lens=28,
                subject="南秀园：勤行路以南的中轴水景带，雪中水面不结冰，尽头逸夫图书馆",
                reason="原为正行楼（与 S06 同机位）的重复镜头，改拍南秀园"),
    "S21": dict(camera=[[292, -118, 52], [282, -100, 50]], target=[[208, 82, 4], [205, 94, 4]], lens=42,
                subject="博雅东苑一区 1–5 号楼（宿舍区）：沿厚德大道东侧错列的五栋宿舍，楼梯间塔",
                reason="原为逸夫图书馆（与 S07 同机位）的重复镜头，改拍博雅东苑宿舍区"),
    "S22": dict(camera=[[40, 262, 22], [27, 283, 20]], target=[[-45, 337, 13], [-48, 340, 14]], lens=35,
                subject="体育馆东立面：大挑檐网架屋顶、红字“体育馆”，左侧西操场",
                reason="原为笃行楼（与 S10 同机位）的重复镜头，改拍体育馆"),
}
NEW_SITES = ("S13", "S20", "S21", "S22")


def load():
    d = json.load(open(PLAN, encoding="utf-8"))
    shots = d["shots"]
    for s in shots:
        a = ADJUST.get(s["id"])
        s["camera_waypoints_plan"] = [list(p) for p in s["camera_waypoints_m"]]
        s["target_waypoints_plan"] = [list(p) for p in s["target_waypoints_m"]]
        if a:
            if "camera" in a:
                s["camera_waypoints_m"] = a["camera"]
            if "target" in a:
                s["target_waypoints_m"] = a["target"]
            if "lens" in a:
                s["lens_mm"] = a["lens"]
            if "subject" in a:
                s["subject"] = a["subject"]
            s["adjust_reason"] = a.get("reason", "")
    speed_fix(shots)
    return d, shots


LOW_Z, LOW_MAX = 50.0, 9.8   # 低空（< 50 m）镜头速度上限：分镜脚本规定低空 5–10 m/s


def _len(shot):
    ks = keys_for(shot, "camera_waypoints_m")
    f0, f1 = shot["start_frame"], shot["end_frame"]
    pts = [hermite(ks, f0 + (f1 - f0) * i / 400) for i in range(401)]
    return sum((b - a).length for a, b in zip(pts, pts[1:]))


def speed_fix(shots):
    """低空镜头若按原航点匀速飞行超过 10 m/s：保持时长、高度和注视点不变，把航点水平方向向中点收缩，
    使速度降到 9.8 m/s。修正记录写进 adjust_reason。"""
    for s in shots:
        if s["id"] in ("S11", "S12"):
            continue
        cw = s["camera_waypoints_m"]
        if min(p[2] for p in cw) >= LOW_Z or len(cw) < 2:
            continue
        dur = (s["end_frame"] - s["start_frame"]) / 30.0
        v0 = _len(s) / dur
        if v0 <= 10.0:
            continue
        cx = sum(p[0] for p in cw) / len(cw)
        cy = sum(p[1] for p in cw) / len(cw)
        k = 1.0
        for _ in range(8):
            k *= LOW_MAX / (_len(s) / dur)
            s["camera_waypoints_m"] = [[round(cx + (p[0] - cx) * k, 2), round(cy + (p[1] - cy) * k, 2), p[2]]
                                       for p in cw]
        r = f"低空速度修正：原航点匀速约 {v0:.1f} m/s，超过分镜脚本低空 5–10 m/s；水平航点向中点收缩到 {k:.2f} 倍，时长、高度、注视点不变，现约 {_len(s) / dur:.1f} m/s"
        s["adjust_reason"] = (s.get("adjust_reason", "") + "；" + r).strip("；")


def hermite(keys, f):
    """keys: [(frame, Vector)]；返回 f 处位置。切线：内部 Catmull-Rom（按时间），首尾 0.6×弦向速度。"""
    n = len(keys)
    if n == 1:
        return keys[0][1].copy()
    vel = []
    for i in range(n):
        if i == 0:
            v = (keys[1][1] - keys[0][1]) / (keys[1][0] - keys[0][0]) * 0.6
        elif i == n - 1:
            v = (keys[-1][1] - keys[-2][1]) / (keys[-1][0] - keys[-2][0]) * 0.6
        else:
            v = (keys[i + 1][1] - keys[i - 1][1]) / (keys[i + 1][0] - keys[i - 1][0])
        vel.append(v)
    for i in range(n - 1):
        f0, p0 = keys[i]
        f1, p1 = keys[i + 1]
        if f0 <= f <= f1 or (i == n - 2 and f > f1) or (i == 0 and f < f0):
            h = f1 - f0
            t = (f - f0) / h
            t = min(max(t, 0.0), 1.0)
            h00 = 2 * t ** 3 - 3 * t ** 2 + 1
            h10 = t ** 3 - 2 * t ** 2 + t
            h01 = -2 * t ** 3 + 3 * t ** 2
            h11 = t ** 3 - t ** 2
            return p0 * h00 + vel[i] * (h10 * h) + p1 * h01 + vel[i + 1] * (h11 * h)
    return keys[-1][1].copy()


def keys_for(shot, field):
    pts = [Vector(p) for p in shot[field]]
    f0, f1 = shot["start_frame"], shot["end_frame"]
    if len(pts) == 1:
        return [(f0, pts[0])]
    return [(f0 + (f1 - f0) * i / (len(pts) - 1), p) for i, p in enumerate(pts)]


def groups(shots):
    out, i = [], 0
    while i < len(shots):
        if shots[i]["id"] == "S11" and i + 1 < len(shots) and shots[i + 1]["id"] == "S12":
            out.append([shots[i], shots[i + 1]])
            i += 2
        else:
            out.append([shots[i]])
            i += 1
    return out


def group_keys(group, field):
    if len(group) == 1:
        return keys_for(group[0], field)
    # S11+S12：连成一条路径，S11 终点 = S12 起点，只在整条路径首尾放缓
    ks = keys_for(group[0], field)
    for s in group[1:]:
        k2 = keys_for(s, field)
        if (k2[0][1] - ks[-1][1]).length < 1e-3:
            k2 = k2[1:]
        ks += k2
    return ks


def arc_param(group, ck):
    """V4 相机速度修正：沿原 Hermite 空间曲线按弧长重新取点，每个镜头内匀速（最大速度 = 平均速度，
    不再出现首尾放缓带来的 1.2 倍峰值）；S11→S12 在接缝处用单调三次插值让速度平滑过渡，不跳变。"""
    f0, f1 = group[0]["start_frame"], group[-1]["end_frame"]
    N = (f1 - f0) * 20
    us = [f0 + (f1 - f0) * i / N for i in range(N + 1)]
    pts = [hermite(ck, u) for u in us]
    S = [0.0]
    for a, b in zip(pts, pts[1:]):
        S.append(S[-1] + (b - a).length)
    L = S[-1]
    knots = [(f0, 0.0)]
    for s in group[:-1]:   # 镜头分界处的弧长（S11 终点航点）
        fj = s["end_frame"]
        j = min(range(len(us)), key=lambda i: abs(us[i] - fj))
        knots.append((fj, S[j]))
    knots.append((f1, L))
    sl = [(knots[i + 1][1] - knots[i][1]) / (knots[i + 1][0] - knots[i][0]) for i in range(len(knots) - 1)]
    tang = [sl[0]] + [2 / (1 / a + 1 / b) if a > 0 and b > 0 else 0.0 for a, b in zip(sl, sl[1:])] + [sl[-1]]

    def dist(f):
        for i in range(len(knots) - 1):
            (x0, y0), (x1, y1) = knots[i], knots[i + 1]
            if x0 <= f <= x1:
                if len(knots) == 2:
                    return y0 + (y1 - y0) * (f - x0) / (x1 - x0)
                h = x1 - x0
                t = (f - x0) / h
                return (y0 * (2 * t ** 3 - 3 * t ** 2 + 1) + tang[i] * h * (t ** 3 - 2 * t ** 2 + t)
                        + y1 * (-2 * t ** 3 + 3 * t ** 2) + tang[i + 1] * h * (t ** 3 - t ** 2))
        return L

    import bisect

    def at(f):
        d = min(max(dist(f), 0.0), L)
        j = bisect.bisect_left(S, d)
        if j <= 0:
            return pts[0].copy()
        if j >= len(S):
            return pts[-1].copy()
        t = (d - S[j - 1]) / max(1e-9, S[j] - S[j - 1])
        return pts[j - 1].lerp(pts[j], t)
    return at


def build(coll_name="V4_26镜相机"):
    sc = bpy.context.scene
    d, shots = load()
    sc.render.fps, sc.render.fps_base = d["fps"], 1
    sc.frame_start, sc.frame_end = 1, d["frame_count"]
    coll = bpy.data.collections.new(coll_name)
    sc.collection.children.link(coll)
    for m in list(sc.timeline_markers):
        sc.timeline_markers.remove(m)
    track = []
    cams = {}
    for g in groups(shots):
        name = "V4_" + "_".join(s["id"] for s in g)
        cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        coll.objects.link(cam)
        cam.data.sensor_width = 36
        cam.data.lens = g[0]["lens_mm"]
        cam.data.clip_start = 0.3
        cam.data.clip_end = 6000
        cam.rotation_mode = "QUATERNION"
        ck, tk = group_keys(g, "camera_waypoints_m"), group_keys(g, "target_waypoints_m")
        f0, f1 = g[0]["start_frame"], g[-1]["end_frame"]
        prev = None
        at = arc_param(g, ck)
        for f in range(f0, f1 + 1):
            loc = at(f)
            tgt = hermite(tk, f)
            q = (tgt - loc).to_track_quat("-Z", "Y")
            if prev is not None and q.dot(prev) < 0:
                q.negate()
            prev = q
            cam.location = loc
            cam.rotation_quaternion = q
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_quaternion", frame=f)
            shot = next(s for s in g if s["start_frame"] <= f <= s["end_frame"])
            track.append(dict(frame=f, shot=shot["id"], camera=name, x=loc.x, y=loc.y, z=loc.z,
                              tx=tgt.x, ty=tgt.y, tz=tgt.z, lens=cam.data.lens))
        for s in g:
            mk = sc.timeline_markers.new(s["id"], frame=s["start_frame"])
            mk.camera = cam
            cams[s["id"]] = cam
        if f0 == 1:
            sc.camera = cam
    # 镜头中段的焦距变化：JSON 每镜只有一个 lens_mm，S11/S12 同为 30 mm
    sc["v4_shots"] = json.dumps([dict(id=s["id"], start=s["start_frame"], end=s["end_frame"],
                                      adjust=s.get("adjust_reason", "")) for s in shots], ensure_ascii=False)
    return cams, track, shots


def cam_location_for_frame(track):
    by = {r["frame"]: Vector((r["x"], r["y"], r["z"])) for r in track}
    return lambda f: by[f]


def export(track, shots, outdir):
    os.makedirs(outdir, exist_ok=True)
    fps = 30.0
    rows = []
    prev = None
    for r in track:
        p = Vector((r["x"], r["y"], r["z"]))
        sp = 0.0 if prev is None or prev[0] != r["camera"] else (p - prev[1]).length * fps
        rows.append(dict(r, speed_m_s=round(sp, 3)))
        prev = (r["camera"], p)
    with open(os.path.join(outdir, "V4_实际相机轨迹_逐帧.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    summary = []
    for s in shots:
        rs = [r for r in rows if r["shot"] == s["id"]]
        sp = [r["speed_m_s"] for r in rs[1:]]
        summary.append(dict(id=s["id"], start_frame=s["start_frame"], end_frame=s["end_frame"],
                            seconds=round((s["end_frame"] - s["start_frame"] + 1) / fps, 2),
                            lens_mm=s["lens_mm"], camera_waypoints_plan=s["camera_waypoints_plan"],
                            camera_waypoints_used=s["camera_waypoints_m"],
                            target_waypoints_plan=s["target_waypoints_plan"],
                            target_waypoints_used=s["target_waypoints_m"],
                            adjust_reason=s.get("adjust_reason", ""),
                            max_speed_m_s=round(max(sp) if sp else 0, 2),
                            mean_speed_m_s=round(sum(sp) / len(sp) if sp else 0, 2),
                            plan_max_nominal_speed_m_s=s.get("max_nominal_speed_m_s")))
    json.dump(dict(fps=30, frames=3600, seconds=120, shots=summary), open(os.path.join(outdir, "V4_实际相机轨迹_分镜汇总.json"), "w",
              encoding="utf-8"), ensure_ascii=False, indent=1)
    return summary

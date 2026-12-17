"""V4 相机路径检查：逐帧（3600 帧）对场景做射线检测。

  python qc_camera_v4.py <blend> <逐帧轨迹.csv> <输出目录>

每帧检查：
  · 离地高度：相机正下方到第一个表面（地面、屋顶、树冠）的距离
  · 2 m 安全距离：26 个方向、长 2 m 的射线是否碰到任何物体（文字要求低空 ≥ 2 m）
  · 穿模：上一帧到这一帧相机走过的线段是否穿过表面
  · 是否在建筑内部：6 个轴向射线最近命中面的朝向（命中背面多数 → 在封闭体内）
  · 主体遮挡：相机到注视点的视线上，在注视点之前 15% 处以内是否被挡住
  · 速度：相邻帧位移 × 30（同一相机内）
结果：qc_camera_frames.csv（逐帧）+ qc_camera_summary.json（逐镜头汇总）。
注意：车辆、行人按第 1 帧位置参与检测；雪花、草丛实例不参与。
"""
import csv
import json
import math
import os
import sys

import bpy
from mathutils import Vector


def dirs26():
    out = []
    for x in (-1, 0, 1):
        for y in (-1, 0, 1):
            for z in (-1, 0, 1):
                if x or y or z:
                    out.append(Vector((x, y, z)).normalized())
    return out


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    blend, track, outdir = argv[:3]
    bpy.ops.wm.open_mainfile(filepath=blend)
    for o in bpy.data.objects:
        if o.name.startswith("V4_雪花") or o.name.startswith("V4_草丛") or o.type == "CAMERA":
            o.hide_viewport = True
            o.hide_set(True)
    sc = bpy.context.scene
    sc.frame_set(1)
    dg = bpy.context.evaluated_depsgraph_get()
    D = dirs26()
    AX = [Vector(v) for v in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    rows = list(csv.DictReader(open(track, encoding="utf-8-sig")))
    out = []
    prev = None
    for r in rows:
        f = int(r["frame"])
        p = Vector((float(r["x"]), float(r["y"]), float(r["z"])))
        t = Vector((float(r["tx"]), float(r["ty"]), float(r["tz"])))
        hit, loc, nor, *_ = sc.ray_cast(dg, p, Vector((0, 0, -1)), distance=5000)
        h = (p - loc).length if hit else float("nan")
        hits = [sc.ray_cast(dg, p, d, distance=2.0) for d in D]
        near = min(((p - hh[1]).length for hh in hits if hh[0]), default=None)
        back = 0
        for d in AX:
            hh, l2, n2, *_ = sc.ray_cast(dg, p, d, distance=400)
            if hh and n2.dot(d) > 0:
                back += 1
        inside = back >= 4
        cross = False
        if prev is not None and prev[0] == r["camera"]:
            seg = p - prev[1]
            if seg.length > 1e-4:
                cross = sc.ray_cast(dg, prev[1], seg.normalized(), distance=seg.length)[0]
        v = t - p
        occl = False
        if v.length > 1:
            hh, l3, *_ = sc.ray_cast(dg, p, v.normalized(), distance=v.length * 0.85)
            occl = bool(hh)
        sp = (p - prev[1]).length * 30 if prev is not None and prev[0] == r["camera"] else 0.0
        out.append(dict(frame=f, shot=r["shot"], z=round(p.z, 2), ground_clear_m=round(h, 2),
                        nearest_within_2m=None if near is None else round(near, 2), inside=inside,
                        crosses_surface=cross, target_occluded=occl, speed_m_s=round(sp, 2)))
        prev = (r["camera"], p)
        if f % 300 == 0:
            print("qc", f, flush=True)
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "qc_camera_frames.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    summ = []
    for sid in dict.fromkeys(r["shot"] for r in out):
        rs = [r for r in out if r["shot"] == sid]
        gc = [r["ground_clear_m"] for r in rs if not math.isnan(r["ground_clear_m"])]
        summ.append(dict(shot=sid, frames=len(rs), min_z=min(r["z"] for r in rs), max_z=max(r["z"] for r in rs),
                         min_ground_clear_m=min(gc) if gc else None,
                         frames_within_2m=sum(r["nearest_within_2m"] is not None for r in rs),
                         frames_inside=sum(r["inside"] for r in rs),
                         frames_crossing=sum(r["crosses_surface"] for r in rs),
                         frames_target_occluded=sum(r["target_occluded"] for r in rs),
                         max_speed_m_s=max(r["speed_m_s"] for r in rs)))
    json.dump(summ, open(os.path.join(outdir, "qc_camera_summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for s in summ:
        print(s)


if __name__ == "__main__":
    main()

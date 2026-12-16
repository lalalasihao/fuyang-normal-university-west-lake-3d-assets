"""无人机镜头动画：相机和注视点关键帧（30 帧/秒，第 1–1620 帧，54 秒）。

路线：北面高空接近北门 → 从北门顶棚下穿过 → 景行楼正面 → 升高越过景行楼、正行楼、逸夫图书馆向南
→ 从东侧绕到南门外 → 南门正面 → 向西爬升到笃行楼 → 躬行楼组团 → 拉高到校园全景收尾。
坐标单位为米，原点在校园中部，+Y 为北，+X 为东（与 xihu_v2.py 相同）。
"""
import csv
import json
import math

import bpy

FPS = 30
FRAME_START, FRAME_END = 1, 1620

# (帧, 相机位置, 注视点, 焦距 mm)
KEYS = [
    (1,    (75, 720, 210),    (69, 332, 10),    24),
    (210,  (92, 394, 9),      (66, 302, 14),    24),    # 北门正面（同静态图 north_gate）
    (255,  (72, 352, 8.5),    (62, 260, 14),    23),
    (300,  (66, 334, 8),      (58, 240, 16),    22),    # 从顶棚下、门柱西侧穿过（门柱在 x≈75–80）
    (390,  (62, 300, 10),     (55, 212, 22),    20),    # 景行楼正面（同 jingxing）
    (470,  (58, 262, 62),     (30, 100, 10),    24),
    (540,  (40, 200, 110),    (10, -40, 0),     26),    # 升高越过景行楼
    (720,  (30, -120, 120),   (-77, -350, 5),   28),    # 越过正行楼、逸夫图书馆向南
    (800,  (70, -400, 95),    (-77, -350, 5),   30),    # 从南门东侧绕到门外
    (870,  (-40, -468, 80),   (-77, -350, 5),   30),
    (990,  (-96, -451, 24),   (-77, -345, 5),   30),    # 南门正面（同 south_gate）
    (1140, (-364, -440, 110), (-209, -225, 8),  30),    # 笃行楼（同 duxing）
    (1290, (-82, -328, 250),  (-197, -103, 0),  30),    # 躬行楼组团（同 gongxing）
    (1500, (-110, -900, 470), (10, -10, 0),     30),    # 校园全景（同 panorama）
    (1620, (-125, -975, 520), (10, -10, 0),     30),
]


def apply(cam, tgt, scene=None):
    sc = scene or bpy.context.scene
    sc.render.fps = FPS
    sc.frame_start, sc.frame_end = FRAME_START, FRAME_END
    for ob in (cam, tgt):
        ob.animation_data_clear()
    cam.data.animation_data_clear()
    for f, c, t, lens in KEYS:
        cam.location = c
        tgt.location = t
        cam.data.lens = lens
        cam.keyframe_insert("location", frame=f)
        tgt.keyframe_insert("location", frame=f)
        cam.data.keyframe_insert("lens", frame=f)
    for idb in (cam, tgt, cam.data):
        act = idb.animation_data.action
        for fc in _fcurves(act):
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"
            fc.update()
    sc.frame_set(FRAME_START)


def _fcurves(act):
    """Blender 4.4+ 的分层动作：fcurves 在 layers/strips/channelbags 里；旧版本直接在 action.fcurves。"""
    if hasattr(act, "layers") and act.layers:
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    yield from bag.fcurves
    else:
        yield from act.fcurves


def export(cam, path_json, path_csv, scene=None):
    """把关键帧和逐帧相机轨迹写出来，方便在其他软件中复用。"""
    sc = scene or bpy.context.scene
    json.dump(dict(fps=FPS, frame_start=FRAME_START, frame_end=FRAME_END,
                   units="metre, +X east, +Y north, +Z up; target = camera look-at point",
                   keys=[dict(frame=f, camera=c, target=t, lens_mm=l) for f, c, t, l in KEYS]),
              open(path_json, "w"), ensure_ascii=False, indent=1)
    with open(path_csv, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "time_s", "cam_x", "cam_y", "cam_z", "rot_x_deg", "rot_y_deg", "rot_z_deg", "lens_mm"])
        for f in range(FRAME_START, FRAME_END + 1):
            sc.frame_set(f)
            mw = cam.matrix_world
            loc = mw.to_translation()
            rot = mw.to_euler()
            w.writerow([f, round((f - FRAME_START) / FPS, 3), *(round(v, 3) for v in loc),
                        *(round(math.degrees(a), 3) for a in rot), round(cam.data.lens, 3)])
    sc.frame_set(FRAME_START)

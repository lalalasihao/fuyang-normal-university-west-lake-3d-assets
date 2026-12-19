"""V4 片头（第七轮，2026-12-19）：楼宇从地面一栋栋长起来 → 白模过渡到实景 → 全校建筑标注楼名 → 镜头落到正片 C01 的开场机位。

16 s（30 fps，第 1–480 帧），用晴天工程现场生成，不另存工程进仓库：
  Blender -b 晴天/西湖校区3D模型_V4_晴天.blend -P 公共资源/scripts/intro_v4.py -- --pass clay|real --out 晴天/_片头_xxx.blend
  （输出必须和晴天工程在同一目录，贴图相对路径才不会断；渲完删掉）
  · clay 白模：渲染第 1–330 帧。地面、道路、卫星底图、天空保持实景；校园建筑、周边城区、树木、绿篱、路灯、长椅换成白模材质，
    人和车隐藏。楼宇按离校园中心的距离由内向外依次从地面升起（每栋 1 s，缓入缓出），城区随后，树木最后冒出来。
  · real 实景：渲染第 270–480 帧，所有东西都已长好，人和车都在。第 270–330 帧与白模交叉淡化（合成时做）。
  · 镜头：高空环绕，从西南高处转到正南，最后下降到正片 C01 第 1 帧的位置和朝向（同一点、同焦距），接正片不跳。
  · 楼名标注：16 个地点的锚点（楼顶中心）逐帧投影到画面，写进 --out 同名 .labels.json，
    由 captions_v4.py intro_labels 画成透明 PNG 序列，第 300–445 帧依次出现、最后淡出（正片开场留给片名）。

第八轮（按审片意见压紧节奏）：片头 16 s → 14 s（420 帧）。楼宇生长压到前 6 s、树木 7.5 s 内长完；
  · clay 白模渲染第 1–270 帧，real 实景渲染第 181–420 帧，6–9 s 交叉淡化。实景也带同样的生长动画，
    淡化时楼和树还在长，读成“材质从白模亮起来”，而不是长完以后停住再换；
  · 标注第 255–300 帧依次出现，375–392 帧淡出（captions_v4.intro_labels）；锚点从第 200 帧起投影。
"""
import argparse
import json
import math
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

FRAMES = 420
CENTER = Vector((-40.0, -10.0, 0.0))     # 校园大致中心（生长的波从这里向外）
CAMPUS_R = 560.0
# C01 第 1 帧（= 原 S01 第 1 帧）：位置、注视点、焦距
END_LOC, END_TGT, END_LENS = Vector((-92.0, -745.0, 372.0)), Vector((10.0, -10.0, 0.0)), 30.0
LABELS = [  # 名称, 锚点（楼顶中心，m）——位置见 09 目录官方平面图与模型核对
    ("景行楼", (55, 215, 45)), ("正行楼", (21, 52, 56)), ("逸夫图书馆", (5, -10, 29)),
    ("南秀园", (-33, -205, 2)), ("北门", (72, 340, 25)), ("南门", (-74, -357, 15)), ("体育馆", (-100, 338, 30)),
    ("西操场", (-105, 203, 2)), ("汉风楼", (226, 262, 19)), ("博雅东苑", (215, 87, 19)), ("谨园", (147, -54, 17)),
    ("躬行楼", (-190, -118, 19)), ("笃行楼", (-215, -230, 28)), ("追梦桥", (-297, -18, 11)),
    ("博雅西苑", (-420, -80, 20)), ("南操场", (53, -306, 2)),
]
HIDE_PREFIX = ("行人", "V4_行人", "行驶车辆", "校内行驶车辆", "停放", "共享单车", "人_", "walker")


def _smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def _cell_jitter(p):
    # 同一位置附近的对象（主体、女儿墙、空调外机…）抖动相同，整栋楼一起长
    x, y = math.floor(p.x / 40.0), math.floor(p.y / 40.0)
    return ((x * 73856093 ^ y * 19349663) % 1000) / 1000.0


def _bbox_center(o):
    objs = [o] + list(o.children_recursive)
    pts = [x.matrix_world @ Vector(c) for x in objs if x.type in ("MESH", "FONT", "CURVE") for c in x.bound_box]
    if not pts:
        return o.matrix_world.translation.copy()
    return Vector((sum(p.x for p in pts) / len(pts), sum(p.y for p in pts) / len(pts), 0.0))


def _upright(o):
    m = o.matrix_world
    return abs(m[0][2]) < 1e-4 and abs(m[1][2]) < 1e-4


def _key_hide(o, t0):
    for x in [o] + list(o.children_recursive):
        x.hide_render = True
        x.keyframe_insert("hide_render", frame=1)
        x.hide_render = False
        x.keyframe_insert("hide_render", frame=max(2, int(t0)))


def _grow_z(o, t0, dur):
    """绕地面 z=0 沿世界 z 拉伸：delta_scale.z 0.001 → 1，delta_location.z 跟着补偿（原有变换不动）。"""
    _key_hide(o, t0)
    if not _upright(o):
        return
    lz = o.location.z
    for f, s in ((t0, 0.001), (t0 + dur, 1.0)):
        o.delta_scale[2] = s
        o.delta_location[2] = (s - 1.0) * lz
        o.keyframe_insert("delta_scale", index=2, frame=f)
        o.keyframe_insert("delta_location", index=2, frame=f)


def _grow_all(o, t0, dur):
    _key_hide(o, t0)
    for f, s in ((t0, 0.001), (t0 + dur, 1.0)):
        o.delta_scale = (s, s, s)
        o.keyframe_insert("delta_scale", frame=f)


def _clay(objs, mat):
    for o in objs:
        for x in [o] + list(o.children_recursive):
            if x.type in ("MESH", "FONT", "CURVE") and len(x.material_slots):
                for sl in x.material_slots:
                    sl.link = "OBJECT"
                    sl.material = mat


def _mat(name, rgb, rough=0.6):
    m = bpy.data.materials.new(name)
    if not m.node_tree:
        m.use_nodes = True
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    return m


def _strip_sun_keys():
    """片头里太阳方位不转：去掉 sunshots 打在太阳、照明 HDRI 旋转、天空太阳位置上的常量关键帧（停在第 1 帧的值）。"""
    sc = bpy.context.scene
    sc.frame_set(1)
    n = 0
    sun = bpy.data.objects.get("sun")
    for idd in ([sun] if sun else []) + [sc.world.node_tree]:
        ad = idd.animation_data
        if not ad or not ad.action:
            continue
        for l in ad.action.layers:
            for st in l.strips:
                for bag in st.channelbags:
                    for fc in list(bag.fcurves):
                        # sunshots 的关键帧都是常量插值（天气关键帧是线性的，不受影响）；删掉后属性停在第 1 帧的值
                        if all(kp.interpolation == "CONSTANT" for kp in fc.keyframe_points):
                            bag.fcurves.remove(fc)
                            n += 1
    sc.frame_set(1)
    return n


def _camera(sc):
    cam = bpy.data.objects.new("V4_片头相机", bpy.data.cameras.new("V4_片头相机"))
    sc.collection.objects.link(cam)
    cam.data.sensor_width, cam.data.lens = 36, END_LENS
    cam.data.clip_start, cam.data.clip_end = 1.0, 8000
    cam.rotation_mode = "QUATERNION"
    rel = END_LOC - END_TGT
    az_e = math.atan2(rel.y, rel.x)
    r_e, h_e = rel.xy.length, rel.z
    # (帧, 方位角偏移°, 水平距离, 高度, 注视点)：高空西南 → 正南高处（标注段）→ 下降到 C01 起点
    keys = [(1, -78, 640, 760, Vector((-70, 0, 0))), (250, -22, 600, 700, Vector((-40, -5, 0))),
            (360, -6, 650, 560, Vector((-10, -8, 0))), (FRAMES, 0, r_e, h_e, END_TGT)]

    def at(f):
        for (f0, a0, r0, z0, t0), (f1, a1, r1, z1, t1) in zip(keys, keys[1:]):
            if f0 <= f <= f1:
                u = (f - f0) / (f1 - f0)
                # 段内三次缓动，首段缓起、末段缓停，中间段线性（衔接处速度连续较好）
                w = _smooth(u) if f0 == 1 or f1 == FRAMES else u
                a, r, z = a0 + (a1 - a0) * w, r0 + (r1 - r0) * w, z0 + (z1 - z0) * w
                tgt = t0.lerp(t1, w)
                ang = az_e + math.radians(a)
                return Vector((END_TGT.x + math.cos(ang) * r, END_TGT.y + math.sin(ang) * r, z)), tgt
        return END_LOC, END_TGT
    prev = None
    track = {}
    for f in range(1, FRAMES + 1):
        loc, tgt = at(f)
        if f == FRAMES:
            loc, tgt = END_LOC.copy(), END_TGT.copy()
        q = (tgt - loc).to_track_quat("-Z", "Y")
        if prev is not None and q.dot(prev) < 0:
            q.negate()
        prev = q
        cam.location, cam.rotation_quaternion = loc, q
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_quaternion", frame=f)
        track[f] = (loc.copy(), tgt.copy())
    sc.camera = cam
    mk = sc.timeline_markers.new("INTRO", frame=1)   # render_v4.py 按时间轴标记选相机
    mk.camera = cam
    return cam, track


def build(mode):
    sc = bpy.context.scene
    for m in list(sc.timeline_markers):
        sc.timeline_markers.remove(m)
    sc.frame_start, sc.frame_end = 1, FRAMES
    nsun = _strip_sun_keys()
    cam, track = _camera(sc)
    coll = bpy.data.collections
    grow = []      # (对象, 类型)
    for o in sc.collection.objects:
        if o.type == "EMPTY" and o.name != "drone_target":
            grow.append((o, "bld"))
    for cn, kind in (("校园建筑", "bld"), ("重点建筑", "bld"), ("V4_新地点补建模", "bld"), ("周边城区", "city"),
                     ("V4_路灯", "bld"), ("V4_长椅_glTF", "bld"), ("V4_路边绿篱", "hedge"), ("树木", "tree")):
        c = coll.get(cn)
        if c is None:
            continue
        for o in c.objects:
            if o.parent is None and o.type in ("MESH", "FONT", "CURVE"):
                grow.append((o, kind))
    seen = set()
    n = dict(bld=0, city=0, tree=0, hedge=0, hidden=0)
    for o, kind in grow:
        if o.name in seen:
            continue
        seen.add(o.name)
        c = _bbox_center(o)
        d = (c - CENTER).length
        j = _cell_jitter(c)
        if kind == "bld":
            _grow_z(o, 12 + 110 * min(d / CAMPUS_R, 1.2) + 10 * j, 24)
        elif kind == "city":
            _grow_z(o, 70 + 80 * min(max(d - 420, 0) / 1100, 1.0) + 14 * j, 22)
        elif kind == "hedge":
            _grow_z(o, 120 + 50 * min(d / CAMPUS_R, 1.2), 14)
        else:
            _grow_all(o, 110 + 70 * min(d / CAMPUS_R, 1.3) + 8 * j, 16)
        n[kind] += 1
    if mode == "clay":
        clay = _mat("intro_clay", (0.80, 0.80, 0.78), 0.55)
        clay_t = _mat("intro_clay_tree", (0.66, 0.72, 0.64), 0.8)
        _clay([o for o, k in grow if k in ("bld", "city", "hedge")], clay)
        _clay([o for o, k in grow if k == "tree"], clay_t)
        for o in bpy.data.objects:
            if o.name.startswith(HIDE_PREFIX) or o.type == "ARMATURE":
                for x in [o] + list(o.children_recursive):
                    x.hide_render = True
                    n["hidden"] += 1
    # 楼名锚点逐帧投影（实景段才用）：直接用相机轨迹设 matrix_world，不逐帧求值整个场景
    from mathutils import Matrix
    labels = [dict(name=nm, world=list(p), screen={}) for nm, p in LABELS]
    for f in range(200, FRAMES + 1):
        loc, tgt = track[f]
        cam.matrix_world = Matrix.LocRotScale(loc, (tgt - loc).to_track_quat("-Z", "Y"), None)
        for lb in labels:
            v = world_to_camera_view(sc, cam, Vector(lb["world"]))
            lb["screen"][f] = [round(v.x, 5), round(1 - v.y, 5), round(v.z, 2)]
    sc.frame_set(1)
    return n, nsun, labels


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--pass", dest="mode", choices=("clay", "real"), required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    n, nsun, labels = build(a.mode)
    bpy.ops.wm.save_as_mainfile(filepath=a.out, compress=True, relative_remap=True)
    json.dump(dict(frames=FRAMES, labels=labels), open(a.out.rsplit(".", 1)[0] + ".labels.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    print("intro_v4:", a.mode, n, "sun_fcurves_removed", nsun, "saved", a.out)


if __name__ == "__main__":
    main()

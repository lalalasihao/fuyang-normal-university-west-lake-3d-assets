"""V4 走路行人：把 V3 沿人行道平移的行人换成 18_CC0动态人物模型 里带骨骼、带行走循环的 MakeHuman 人物。

  · 用 A03（夹克牛仔裤，全天气）、A05（西装，晴天和连续版）、A06（衬衫短裙，仅晴天）。A01/A02/A04 是短裤、露腰的夏装，
    初冬和雪天都不合适，不用；B 系列是卡通低面数，不用。
  · 每个人物减面到约 3 万面（原 10–15 万），贴图另存 JPG/PNG 到 公共资源/textures/v4_cc0_18/。
  · 服装颜色变体：Outfit 贴图做色相 / 明度偏移，4 种，避免满街同一个人。
  · 行走：原地循环（33 帧 ≈ 1.1 s），支撑脚后移速度约 1.2 m/s；按每个人的速度（1.1–1.5 m/s）和身高缩放 NLA 片段的
    播放速度，使步频与位移一致，脚不打滑。
  · 来回走：每人在一段可走的直线上往返（V3 人行道行人沿原方向；广场上落单的静态行人随机方向），走到头停 0.8–1.5 s、
    原地转身再走回来，全片 120 秒一直在动，起点和方向随机，不会同时转身。停顿时叠 Idle 动作（NLA 6 帧淡入淡出）。
  · 防穿模：在原路线左右 ±1.5 m 内选最通畅的平行走线；沿路径每 0.5 m 检查前方 0.7 m 是否撞到建筑、树、灯杆、停放车辆，脚下是否走上机动车道或水面；遇到就在前 1 m
    停下改为站立（Idle 循环）。起点就不合格的行人不换，仍用静态人物（people_cars_v4）。
  · 广场上落单的静态行人按 晴天 45% / 连续版 35% / 雪天 25% 改成走路。雪天版人行道行人只保留一半。
"""
import glob
import math
import os
import random

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(V4)
SRC = os.path.join(REPO, "18_CC0动态人物模型", "01_MakeHuman写实人物")
TEX = os.path.join(V4, "公共资源", "textures", "v4_cc0_18")
FPS = 30
F0, F1 = 1, 3600
V0 = 1.2                      # 原地循环的自然步速（m/s，身高 1.69 m 时）
FORWARD_ROT = math.pi / 2     # 人物面向 −Y；转 +90° 后面向 +X
POOL = {
    "sun": {"A03": 3, "A05": 2, "A06": 2},
    "continuous": {"A03": 4, "A05": 1},
    "snow": {"A03": 1},
}
VARIANTS = [(0.0, 1.0, 1.0), (0.06, 0.8, 0.7), (-0.05, 1.1, 1.2), (0.5, 0.6, 0.85)]   # 色相偏移、饱和度、明度
ALPHA_MATS = ("Hair", "Eyebrows", "Eyelashes")
GROUND_OK = ("sidewalk", "plaza", "paving", "axis_paving", "granite", "stone_", "grass", "sat", "pool_edge", "apron",
             "court", "turf", "ring", "marking_yellow")
GROUND_BAD = ("asphalt", "water", "track", "line_")


def _glb(cid):
    return glob.glob(os.path.join(SRC, cid + "_*.glb"))[0]


def _textures(mesh_obj, cid):
    os.makedirs(TEX, exist_ok=True)
    for m in mesh_obj.data.materials:
        if not m or not m.node_tree:
            continue
        base = m.name.split(".")[0]
        alpha = base in ALPHA_MATS
        for n in m.node_tree.nodes:
            if n.type != "TEX_IMAGE" or n.image is None:
                continue
            im = n.image
            tag = im.name.split(".")[0].replace(" ", "_")
            path = os.path.join(TEX, f"{cid}_{base}_{tag}.{'png' if alpha else 'jpg'}")
            if not os.path.exists(path):
                w, h = im.size
                if max(w, h) > 1024:
                    im.scale(1024, max(1, int(h * 1024 / w)))
                im.save(filepath=path, quality=90)
            new = bpy.data.images.load(path, check_existing=True)
            new.colorspace_settings.name = im.colorspace_settings.name
            if alpha:
                new.alpha_mode = "STRAIGHT"
            n.image = new
            if im.users == 0:
                bpy.data.images.remove(im)


def _decimate(o, ratio):
    md = o.modifiers.new("decimate", "DECIMATE")
    md.ratio = ratio
    md.use_collapse_triangulate = False
    with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
        bpy.ops.object.modifier_move_to_index(modifier=md.name, index=0)
        bpy.ops.object.modifier_apply(modifier=md.name)


def _variant_materials(me, cid, vi):
    """Outfit 材质复制一份，Base Color 经过 Hue/Saturation/Value。"""
    hue, sat, val = VARIANTS[vi]
    for i, m in enumerate(me.materials):
        if not m or not m.name.startswith("Outfit") or vi == 0:
            continue
        m2 = m.copy()
        m2.name = f"v4_{cid}_outfit_{vi}"
        nt = m2.node_tree
        b = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
        if b and b.inputs["Base Color"].links:
            s = b.inputs["Base Color"].links[0].from_socket
            hs = nt.nodes.new("ShaderNodeHueSaturation")
            hs.inputs["Hue"].default_value = (0.5 + hue) % 1.0
            hs.inputs["Saturation"].default_value = sat
            hs.inputs["Value"].default_value = val
            nt.links.new(s, hs.inputs["Color"])
            nt.links.new(hs.outputs[0], b.inputs["Base Color"])
        me.materials[i] = m2


def _proto(cid, coll):
    before = set(bpy.data.objects)
    acts_before = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=_glb(cid))
    new = [o for o in bpy.data.objects if o not in before]
    acts = [a for a in bpy.data.actions if a not in acts_before]
    arm = next(o for o in new if o.type == "ARMATURE")
    body = next(o for o in new if o.type == "MESH" and o.parent == arm)
    for o in new:
        if o not in (arm, body):
            bpy.data.objects.remove(o, do_unlink=True)
    for o in (arm, body):
        for c in list(o.users_collection):
            c.objects.unlink(o)
        coll.objects.link(o)
    _decimate(body, 0.3)
    _textures(body, cid)
    for m in body.data.materials:
        if m and m.name.split(".")[0] in ALPHA_MATS:
            m.surface_render_method = "DITHERED"
    walk = next(a for a in acts if a.name.startswith("Walk"))
    idle = next(a for a in acts if a.name.startswith("Idle"))
    walk.name, idle.name = f"v4_{cid}_walk", f"v4_{cid}_idle"
    for a in acts:
        if a not in (walk, idle):
            bpy.data.actions.remove(a)
    if arm.animation_data:
        arm.animation_data.action = None
    arm.name, body.name = f"V4_CC0原型_{cid}_骨架", f"V4_CC0原型_{cid}"
    arm.hide_render = body.hide_render = arm.hide_viewport = body.hide_viewport = True
    meshes = []
    for vi in range(len(VARIANTS)):
        me = body.data if vi == 0 else body.data.copy()
        _variant_materials(me, cid, vi)
        meshes.append(me)
    return dict(arm=arm, body=body, meshes=meshes, walk=walk, idle=idle)


def _slot(strip_or_ad, action):
    try:
        strip_or_ad.action_slot = action.slots[0]
    except (AttributeError, IndexError, TypeError):
        pass


def _ignored(ob):
    """射线检测时忽略：会动的东西（行驶车辆、走路的人、雪花）。站着的静态行人算障碍，走路的人会绕开。"""
    n = ob.name
    return n.startswith(("行驶车辆", "校内行驶车辆", "V4_雪花", "V4_行人", "V4_CC0")) or ob.type != "MESH"


def _material_at(ob, idx):
    try:
        return ob.material_slots[ob.data.polygons[idx].material_index].material.name.lower()
    except (IndexError, AttributeError):
        return ""


def _free_distance(dg, start, d, max_len, step=0.5):
    """沿方向 d 从 start 走，返回第一个不合格点之前的可走距离。"""
    sc = bpy.context.scene
    t = 0.6                    # 从 0.6 m 开始，避开起点处行人自己的网格
    while t < max_len:
        p = start + d * t
        hit, loc, nor, idx, ob, _ = sc.ray_cast(dg, p + Vector((0, 0, 1.0)), d, distance=0.7)
        if hit and not _ignored(ob):
            return max(0.0, t - 1.0)
        hit, loc, nor, idx, ob, _ = sc.ray_cast(dg, p + Vector((0, 0, 1.2)), Vector((0, 0, -1)), distance=2.0)
        if not hit:
            return max(0.0, t - 1.0)
        if not _ignored(ob):
            mn = _material_at(ob, idx)
            if mn.startswith(GROUND_BAD) or loc.z > p.z + 0.35:
                return max(0.0, t - 1.0)
        t += step
    return max_len


def _make_walker(P, rng, dest, cid):
    arm = P["arm"].copy()
    arm.name = f"V4_行人_{cid}"
    arm.rotation_mode = "XYZ"          # GLB 导入是四元数模式，欧拉角的转身关键帧会不起作用
    arm.hide_render = arm.hide_viewport = False
    dest.objects.link(arm)
    body = P["body"].copy()
    body.data = P["meshes"][rng.randrange(len(P["meshes"]))]
    body.name = f"V4_行人_{cid}_身体"
    body.hide_render = body.hide_viewport = False
    dest.objects.link(body)
    body.parent = arm
    for md in body.modifiers:
        if md.type == "ARMATURE":
            md.object = arm
    return arm


def _pingpong(arm, P, rng, a, d, length, speed, s):
    """a → a + d·length 之间来回走，覆盖 F0–F1。"""
    arm.scale = (s, s, s)
    arm.animation_data_create()
    W, Id = P["walk"], P["idle"]
    cyc = W.frame_range[1] - W.frame_range[0]
    icyc = Id.frame_range[1] - Id.frame_range[0]
    scale = (V0 * s) / speed
    tw = arm.animation_data.nla_tracks.new()
    tw.name = "walk"
    ti = arm.animation_data.nla_tracks.new()
    ti.name = "idle"
    u = rng.uniform(0, length)
    fwd = rng.random() < 0.5
    t = F0 - rng.uniform(0, 30)
    yaw = math.atan2(d.y, d.x) + (0 if fwd else math.pi)
    pos = a + d * u
    arm.rotation_euler = (0, 0, yaw + FORWARD_ROT)
    arm.keyframe_insert("rotation_euler", index=2, frame=t)
    n = 0
    while t < F1:
        remain = (length - u) if fwd else u
        dur = max(1.0, remain / speed * FPS)
        arm.location = pos
        arm.keyframe_insert("location", frame=t)
        pos = a + d * (length if fwd else 0.0)
        arm.location = pos
        arm.keyframe_insert("location", frame=t + dur)
        sw = tw.strips.new(f"walk{n}", int(t), W)
        _slot(sw, W)
        sw.frame_start = t
        sw.scale = scale
        sw.repeat = max(0.1, dur / (cyc * scale))
        sw.extrapolation = "HOLD_FORWARD"
        # 停顿、转身
        p = rng.uniform(24, 45)
        si = ti.strips.new(f"idle{n}", int(t + dur - 3), Id)
        _slot(si, Id)
        si.frame_start = t + dur - 3
        si.repeat = max(0.1, (p + 6) / icyc)
        si.extrapolation = "NOTHING"
        si.blend_in = si.blend_out = 6
        arm.keyframe_insert("rotation_euler", index=2, frame=t + dur + 6)
        yaw += math.pi
        arm.rotation_euler = (0, 0, yaw + FORWARD_ROT)
        arm.keyframe_insert("rotation_euler", index=2, frame=t + dur + p - 6)
        arm.location = pos
        arm.keyframe_insert("location", frame=t + dur + p)
        t = t + dur + p
        fwd = not fwd
        u = length if not fwd else 0.0
        n += 1
    for l in arm.animation_data.action.layers:
        for strip in l.strips:
            for bag in strip.channelbags:
                for f in bag.fcurves:
                    for kp in f.keyframe_points:
                        kp.interpolation = "LINEAR"


def _best_lane(dg, a, d, max_len, offsets=(0.0, 0.5, -0.5, 1.0, -1.0, 1.5, -1.5)):
    nrm = Vector((-d.y, d.x, 0.0))
    best = (-1.0, 0.0)
    for off in offsets:
        fd = _free_distance(dg, a + nrm * off, d, max_len)
        if fd > best[0] + 0.5:
            best = (fd, off)
    return best[0], a + nrm * best[1]


def _on_plaza(dg, p):
    hit, loc, nor, idx, ob, _ = bpy.context.scene.ray_cast(dg, p + Vector((0, 0, 0.5)), Vector((0, 0, -1)), distance=1.5)
    if not hit or ob.name.startswith("行人"):
        return False
    return _material_at(ob, idx).startswith(("plaza", "axis_paving", "granite", "paving", "ring", "sidewalk"))


def apply(mode, seed=18):
    sc = bpy.context.scene
    sc.render.fps = FPS
    sc.frame_set(F0)
    coll = bpy.data.collections.get("V4_CC0原型_人物车辆") or bpy.data.collections.new("V4_CC0原型_人物车辆")
    if coll.name not in sc.collection.children:
        sc.collection.children.link(coll)
    coll.hide_render = True
    protos = {cid: _proto(cid, coll) for cid in sorted({c for p in POOL.values() for c in p})}
    dest = bpy.data.collections["车辆行人与设施"]
    dg = bpy.context.evaluated_depsgraph_get()
    rng = random.Random(seed)
    pool = POOL[mode]
    keys = sorted(pool)
    people = sorted((o for o in dest.objects if o.name.startswith("行人")), key=lambda o: o.name)
    people_static = [o for o in people if not (o.animation_data and o.animation_data.action)]
    st = dict(sidewalk_walkers=0, plaza_walkers=0, kept_static=0, removed_snow=0)
    jobs = []
    # 1) V3 人行道上平移的行人：沿原方向
    for o in people:
        if not (o.animation_data and o.animation_data.action):
            continue
        fc = {}
        for l in o.animation_data.action.layers:
            for s_ in l.strips:
                for b in s_.channelbags:
                    for f in b.fcurves:
                        if f.data_path == "location":
                            fc[f.array_index] = f
        a = Vector([fc[i].evaluate(F0) for i in range(3)])
        b_ = Vector([fc[i].evaluate(F1) for i in range(3)])
        total = (b_ - a).length
        if total < 1e-3:
            continue
        if mode == "snow" and rng.random() < 0.5:
            bpy.data.objects.remove(o, do_unlink=True)
            st["removed_snow"] += 1
            continue
        d = (b_ - a) / total
        free, a2 = _best_lane(dg, a, d, min(total, 90.0))
        if free < 6.0:
            st["kept_static"] += 1
            continue
        jobs.append((o, a2, d, free, "sidewalk_walkers"))
    # 2) 广场上落单的静态行人：随机方向
    frac = {"sun": 0.45, "continuous": 0.35, "snow": 0.25}[mode]
    # 先取静态行人（不带位移动画的），再处理平移行人；雪天删掉的平移行人不会出现在这里
    static = [o for o in people_static]
    for o in static:
        p = o.location.copy()
        if any((q.location - p).length < 2.5 for q in static if q is not o):
            continue
        if rng.random() > frac or not _on_plaza(dg, p):
            continue
        th = rng.uniform(0, 2 * math.pi)
        d = Vector((math.cos(th), math.sin(th), 0.0))
        fa = _free_distance(dg, p, d, 40.0)
        fb = _free_distance(dg, p, -d, 40.0)
        if fa + fb < 10.0:
            continue
        jobs.append((o, p - d * fb, d, fa + fb, "plaza_walkers"))
    for o, a, d, length, kind in jobs:
        cid = rng.choices(keys, weights=[pool[k] for k in keys])[0]
        arm = _make_walker(protos[cid], rng, dest, cid)
        _pingpong(arm, protos[cid], rng, a, d, length, rng.uniform(1.1, 1.5), rng.uniform(0.95, 1.05))
        bpy.data.objects.remove(o, do_unlink=True)
        st[kind] += 1
    print("walkers_v4:", st)
    sc["v4_walkers"] = str(st)
    return st

"""V4 人物与车辆写实化：把 V3 的方块行人、盒子车换成 17_CC0人物与车辆模型 里的 CC0 GLB。

只改“车辆行人与设施”集合里的对象，位置、朝向、车辆路径和关键帧都不变（车仍沿原车道 Follow Path 行驶）：
  · 站立的行人 → P10–P16、P18 静态人物（P17 是 A 姿态、待绑定，不用）。会走路的行人由 walkers_v4 先换成 18 目录的
    带骨骼人物；剩下少数起点不合格的平移行人去掉位移关键帧改为站立（静态 GLB 沿路平移会像雕像滑行）。
    天气版本决定服装：晴天 = 初冬混合；连续晴转雪 = 以冬装为主、全片不换衣；雪天 = 只用冬装 P10–P13。
  · 车辆按 V3 车型对应：轿车 C01/C03/C10/C11/C12，SUV C02/C15，两厢 C12/C13（行驶车流少量 C14），公交 C06（只在行驶车流）。
    按真实车长缩放，车头对齐车道方向。C09 踏板车造型接近某品牌，不用。
  · 车轮：单网格车按几何位置切出四个轮胎（外侧、离轴心 < 0.97 r 的面），行驶车辆的车轮作为子物体，
    转角 = 行驶距离 / 半径（驱动器读 Follow Path 的 offset_factor × 车道长度）。停放车辆用完整网格。
  · 骑行者和骑行单车（各 6 个）删除：静态人物不能骑车。共享单车（停放）保留。
  · 车顶积雪：车漆材质接 weather_v4.cover（roof 类，用对象属性 parked 做门控）；行驶车辆 parked=0.1（车顶只有一点薄雪），
    停放车辆 parked=1，车轮没有 parked 属性、不积雪。

GLB 的贴图另存为 JPG 到 公共资源/textures/v4_cc0_17/（人物 1024²，车辆 2048²），.blend 里用相对路径引用，避免 .blend 膨胀。
"""
import glob
import math
import os
import random

import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(V4)
SRC = os.path.join(REPO, "17_CC0人物与车辆模型")
TEX = os.path.join(V4, "公共资源", "textures", "v4_cc0_17")

# id: (身高或车长 m, 性别 / 车型)
PEOPLE = {
    "P10": (1.75, "m"), "P11": (1.63, "f"), "P12": (1.64, "f"), "P13": (1.76, "m"),
    "P14": (1.74, "m"), "P15": (1.62, "f"), "P16": (1.72, "m"), "P18": (1.63, "f"),
}
CARS = {"C01": 4.85, "C02": 4.45, "C03": 4.95, "C06": 11.0,
        "C10": 4.85, "C11": 4.90, "C12": 4.15, "C13": 4.25, "C14": 3.65, "C15": 4.75}
WHEEL_R = {"C06": 0.50}         # 其余车轮半径按 0.33 m × 车长 / 4.7 估计
POOL_PEOPLE = {
    "sun": {"P14": 3, "P15": 2, "P16": 3, "P18": 3, "P10": 1, "P11": 1, "P12": 1, "P13": 1},
    "continuous": {"P10": 3, "P11": 3, "P12": 3, "P13": 1, "P16": 1, "P18": 1},
    "snow": {"P10": 3, "P11": 3, "P12": 3, "P13": 1},
}
# 按 V3 车型（原网格名 车_sedan / 车_suv / 车_hatch / 车_van / 车_bus）对应
POOL_KIND = {
    "sedan": {"C01": 2, "C03": 2, "C11": 2, "C10": 1, "C12": 1},
    "suv": {"C15": 3, "C02": 3},
    "hatch": {"C12": 2, "C13": 2},
    "van": {"C15": 1, "C02": 1},
    "bus": {"C06": 1},
}
MOVING_EXTRA = {"hatch": {"C14": 1}}       # C14 造型偏玩具，只少量用在行驶车流里
PARKED_NO = ("C06",)                        # 不停放公交


def _glb(pid):
    return glob.glob(os.path.join(SRC, "0[23]_*", pid + "_*.glb"))[0]


def _save_textures(objs, pid, size):
    """GLB 内嵌贴图 → JPG 文件（相对路径引用）。已存在就直接加载。"""
    os.makedirs(TEX, exist_ok=True)
    for o in objs:
        for slot in o.material_slots:
            m = slot.material
            if m is None or not m.node_tree:
                continue
            for n in m.node_tree.nodes:
                if n.type != "TEX_IMAGE" or n.image is None:
                    continue
                im = n.image
                kind = im.name.split(".")[0]          # diffuse / orm / normal
                path = os.path.join(TEX, f"{pid}_{kind}.jpg")
                if not os.path.exists(path):
                    im.scale(size, size)
                    im.save(filepath=path, quality=90)
                new = bpy.data.images.load(path, check_existing=True)
                new.colorspace_settings.name = im.colorspace_settings.name
                n.image = new
                if im.users == 0:
                    bpy.data.images.remove(im)


def _proto(pid, coll, target, is_car):
    """导入一个 GLB，烘进变换：车头朝 +X（与 V3 Follow Path 的 FORWARD_X 一致）、底面 z=0、水平居中、按真实尺寸缩放。"""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=_glb(pid))
    new = [o for o in bpy.data.objects if o not in before]
    me_obj = next(o for o in new if o.type == "MESH")
    bpy.context.view_layer.update()
    mw = me_obj.matrix_world.copy()
    me = me_obj.data.copy()
    me.name = "V4_CC0_" + pid
    me.transform(mw)
    if is_car:
        me.transform(Matrix.Rotation(math.radians(90), 4, "Z"))      # GLB 车头朝 −Y → +X
    xs = [v.co for v in me.vertices]
    lo = Vector([min(v[i] for v in xs) for i in range(3)])
    hi = Vector([max(v[i] for v in xs) for i in range(3)])
    size = (hi - lo)
    s = target / (size.x if is_car else size.z)
    me.transform(Matrix.Translation((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)))
    me.transform(Matrix.Scale(s, 4))
    for p in me.polygons:
        p.use_smooth = True
    _save_textures([me_obj], pid, 2048 if is_car else 1024)
    for m in me.materials:
        if m:
            m.name = "cc0_" + pid
    holder = bpy.data.objects.new("V4_CC0原型_" + pid, me)
    coll.objects.link(holder)
    holder.hide_render = holder.hide_viewport = True
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    return me


def _split_wheels(me, pid):
    """单网格车：按几何位置把四个轮胎切出来。返回 (车身网格, [(轮网格, 轴心)], 半径)。
    轮胎 = 车身外侧 30% 宽度以内、离轴心（XZ 平面）小于 0.97 r 的面；轴心 x 由着地点聚类得到。"""
    import bmesh
    L = CARS[pid]
    r = WHEEL_R.get(pid, 0.33 * L / 4.7)
    bm = bmesh.new()
    bm.from_mesh(me)
    ys = [v.co.y for v in bm.verts]
    hw = (max(ys) - min(ys)) / 2
    low = [v.co.x for v in bm.verts if v.co.z < 0.04]
    if len(low) < 8:
        bm.free()
        return None
    front = [x for x in low if x > 0]
    back = [x for x in low if x <= 0]
    if not front or not back:
        bm.free()
        return None
    axles = [sum(front) / len(front), sum(back) / len(back)]
    groups = {}
    for f in bm.faces:
        c = f.calc_center_median()
        if abs(c.y) < hw * 0.55:
            continue
        for ai, ax in enumerate(axles):
            if all(((v.co.x - ax) ** 2 + (v.co.z - r) ** 2) ** 0.5 < r * 0.97 for v in f.verts):
                groups.setdefault((ai, c.y > 0), []).append(f)
                break
    if len(groups) != 4:
        bm.free()
        return None
    wheels = []
    for (ai, side), faces in sorted(groups.items()):
        cy = sum(f.calc_center_median().y for f in faces) / len(faces)
        piv = Vector((axles[ai], cy, r))
        wb = bmesh.new()
        vmap = {}
        uv_src = bm.loops.layers.uv.active
        uv_dst = wb.loops.layers.uv.new() if uv_src else None
        for f in faces:
            vs = []
            for v in f.verts:
                if v not in vmap:
                    vmap[v] = wb.verts.new(v.co - piv)
                vs.append(vmap[v])
            try:
                nf = wb.faces.new(vs)
            except ValueError:
                continue
            nf.material_index = f.material_index
            nf.smooth = True
            if uv_src:
                for l_new, l_old in zip(nf.loops, f.loops):
                    l_new[uv_dst].uv = l_old[uv_src].uv
        wm = bpy.data.meshes.new(f"V4_CC0_{pid}_轮{ai}{'L' if side else 'R'}")
        wb.to_mesh(wm)
        wb.free()
        for m in me.materials:
            wm.materials.append(m)
        wheels.append((wm, piv))
    bmesh.ops.delete(bm, geom=[f for fs in groups.values() for f in fs], context="FACES_ONLY")
    body = me.copy()
    body.name = f"V4_CC0_{pid}_车身"
    bm.to_mesh(body)
    bm.free()
    return body, wheels, r


def _path_length(curve_ob):
    sp = curve_ob.data.splines[0]
    pts = [Vector(p.co[:3]) for p in sp.points]
    return sum((pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)) * curve_ob.scale.x


def _roll(car, split, coll):
    """行驶车辆：车身 + 四个子物体车轮，车轮绕 Y 轴转角 = 行驶距离 / 半径（驱动器读 Follow Path 的 offset_factor）。"""
    body, wheels, r = split
    car.data = body
    con = next((c for c in car.constraints if c.type == "FOLLOW_PATH"), None)
    L = _path_length(con.target) if con and con.target else 0.0
    for wm, piv in wheels:
        w = bpy.data.objects.new(car.name + "_轮", wm)
        for c in car.users_collection:
            c.objects.link(w)
        w.parent = car
        w.location = piv
        w.rotation_mode = "XYZ"
        if L > 0:
            d = w.driver_add("rotation_euler", 1).driver
            d.type = "SCRIPTED"
            v = d.variables.new()
            v.name = "f"
            v.targets[0].id = car
            v.targets[0].data_path = f'constraints["{con.name}"].offset_factor'
            d.expression = f"f*{L / r:.4f}"
        if car.animation_data and car.animation_data.action:
            # 车轮跟随车身的隐藏 / 显示关键帧
            for l in car.animation_data.action.layers:
                for s in l.strips:
                    for bag in s.channelbags:
                        for fc in bag.fcurves:
                            if fc.data_path in ("hide_render", "hide_viewport"):
                                for kp in fc.keyframe_points:
                                    setattr(w, fc.data_path, bool(kp.co[1]))
                                    w.keyframe_insert(fc.data_path, frame=kp.co[0])


def _pick(rng, pool):
    keys = sorted(pool)
    return rng.choices(keys, weights=[pool[k] for k in keys])[0]


def car_snow(mats):
    import weather_v4 as W
    n = 0
    for m in mats:
        if m.get("v4_snow"):
            continue
        if W.cover(m, "roof", "snow_soft", "parked"):
            n += 1
    return n


def apply(mode, seed=41):
    sc = bpy.context.scene
    coll = bpy.data.collections.get("V4_CC0原型_人物车辆") or bpy.data.collections.new("V4_CC0原型_人物车辆")
    if coll.name not in sc.collection.children:
        sc.collection.children.link(coll)
    coll.hide_render = True
    protos = {}
    for pid, (h, _) in PEOPLE.items():
        protos[pid] = _proto(pid, coll, h, False)
    for pid, L in CARS.items():
        protos[pid] = _proto(pid, coll, L, True)

    splits = {pid: _split_wheels(protos[pid], pid) for pid in CARS}
    rng = random.Random(seed)
    stats = dict(people=0, walkers_frozen=0, parked=0, moving=0, removed=0, wheels_rolling=0,
                 wheel_split={pid: bool(v) for pid, v in splits.items()})
    objs = sorted(bpy.data.collections["车辆行人与设施"].objects, key=lambda o: o.name)
    for o in objs:
        nm = o.name
        if nm.startswith(("骑行者", "骑行单车")):
            bpy.data.objects.remove(o, do_unlink=True)
            stats["removed"] += 1
        elif nm.startswith("行人"):
            if o.animation_data and o.animation_data.action:
                # 清掉关键帧后停在工程保存时那一帧的位置（仍在人行道上），不再滑行
                o.animation_data_clear()
                stats["walkers_frozen"] += 1
            o.data = protos[_pick(rng, POOL_PEOPLE[mode])]
            o.rotation_euler.z += rng.uniform(-0.4, 0.4)
            stats["people"] += 1
        elif nm.startswith("停放车辆"):
            kind = o.data.name.replace("车_", "").split(".")[0]
            pool = {k: v for k, v in POOL_KIND.get(kind, POOL_KIND["sedan"]).items() if k not in PARKED_NO} \
                or POOL_KIND["suv"]
            o.data = protos[_pick(rng, pool)]
            o["parked"] = 1.0
            stats["parked"] += 1
        elif nm.startswith(("行驶车辆", "校内行驶车辆")):
            kind = o.data.name.replace("车_", "").split(".")[0]
            pool = dict(POOL_KIND.get(kind, POOL_KIND["sedan"]), **MOVING_EXTRA.get(kind, {}))
            pid = _pick(rng, pool)
            o["parked"] = 0.1
            if splits.get(pid):
                _roll(o, splits[pid], None)
                stats["wheels_rolling"] += 1
            else:
                o.data = protos[pid]
            stats["moving"] += 1
    stats["car_snow_materials"] = car_snow({m for pid in CARS for m in protos[pid].materials if m})
    print("people_cars_v4:", stats)
    sc["v4_people_cars"] = str(stats)
    return stats

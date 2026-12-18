"""V4 第二轮细节修正（2026-12-17，Mac 预览和 test20 检查后）。作为 upgrade_v4.py 的第 6 步 polish 应用，不需要 shapely。

  skin       17 目录 P10（灰色大衣男子）、P15 脸部贴图偏粉白，近景像面具：换成 details_textures_v4.py 生成的
             *_diffuse_肤色.jpg（只改肤色像素，压暗偏暖）。所有用这两个人物的实例一起生效。
  plaza      广场上落单站着的人再改一部分为来回走路（晴天 60% / 连续版 55% / 雪天 45%），沿用 walkers_v4 的
             防穿模走线和往返动画；成组站着的人（2.5 m 内有别人）不动，读成在交谈。
  jx_top     景行楼塔顶：V3 的方形构架（立柱顶框、立柱格栅）换成照片 132 / 080 里的样式——
             横跨两座立柱和中间连廊的大挑檐（两端各挑出 3.5 m，前后各挑出 1.5 m，底面是一排格栅），
             挑檐两端下方斜撑，连廊顶上 3 根短柱撑住挑檐，两座立柱内侧各伸出一根高出挑檐的翼板（内侧斜边）。
  jx_led     景行楼门洞入口上方的红字电子屏（照片 132：深色屏面，红字“厚德　博学　自胜　勤行”）。
  track      雪后跑道、球场（THIN_SNOW 材质）：去掉高频“零星薄雪”层（0.55 → 0.12），大块遮罩噪声放大
             （0.45 → 0.2，约 5 m 一块），远看不再是一格一格的马赛克。
"""
import math
import os
import random

import bpy
import bmesh
from mathutils import Matrix, Vector

import walkers_v4 as WK

STEPS = ("skin", "plaza", "jx_top", "jx_led", "track")
TEX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "textures", "v4_details")
THIN_SNOW = ("track", "court", "bridge_rubber", "apron")


# ---------------------------------------------------------------------------------------------- 肤色
def skin():
    n = 0
    for p in ("P10", "P15"):
        im = bpy.data.images.get(f"{p}_diffuse.jpg")
        new = os.path.join(TEX, f"{p}_diffuse_肤色.jpg")
        if im is None or not os.path.exists(new) or im.get("v4_skin"):
            continue
        im.filepath = bpy.path.relpath(new) if bpy.data.filepath else new
        im.reload()
        im["v4_skin"] = 1
        n += 1
    return n


# ---------------------------------------------------------------------------------------------- 广场走路的人
def _protos():
    P = {}
    for cid in ("A03", "A05", "A06"):
        arm = bpy.data.objects.get(f"V4_CC0原型_{cid}_骨架")
        body = bpy.data.objects.get(f"V4_CC0原型_{cid}")
        walk = bpy.data.actions.get(f"v4_{cid}_walk")
        idle = bpy.data.actions.get(f"v4_{cid}_idle")
        if not (arm and body and walk and idle):
            continue
        meshes = sorted({o.data for o in bpy.data.objects
                         if o.type == "MESH" and o.name.startswith(f"V4_行人_{cid}_身体")}, key=lambda m: m.name)
        P[cid] = dict(arm=arm, body=body, meshes=meshes or [body.data], walk=walk, idle=idle)
    return P


def plaza(mode, seed=181):
    sc = bpy.context.scene
    sc.frame_set(WK.F0)
    protos = _protos()
    pool = {k: v for k, v in WK.POOL[mode].items() if k in protos}
    if not pool:
        return 0
    keys = sorted(pool)
    dest = bpy.data.collections["车辆行人与设施"]
    dg = bpy.context.evaluated_depsgraph_get()
    rng = random.Random(seed)
    frac = {"sun": 0.6, "continuous": 0.55, "snow": 0.45}[mode]
    static = sorted((o for o in dest.objects if o.name.startswith("行人") and o.type == "MESH"
                     and not (o.animation_data and o.animation_data.action)), key=lambda o: o.name)
    jobs = []
    for o in static:
        p = o.location.copy()
        if any((q.location - p).length < 2.5 for q in static if q is not o):
            continue
        if rng.random() > frac or not WK._on_plaza(dg, p):
            continue
        th = rng.uniform(0, 2 * math.pi)
        d = Vector((math.cos(th), math.sin(th), 0.0))
        fa = WK._free_distance(dg, p, d, 40.0)
        fb = WK._free_distance(dg, p, -d, 40.0)
        if fa + fb < 10.0:
            continue
        jobs.append((o, p - d * fb, d, fa + fb))
    for o, a, d, length in jobs:
        cid = rng.choices(keys, weights=[pool[k] for k in keys])[0]
        arm = WK._make_walker(protos[cid], rng, dest, cid)
        WK._pingpong(arm, protos[cid], rng, a, d, length, rng.uniform(1.1, 1.5), rng.uniform(0.95, 1.05))
        bpy.data.objects.remove(o, do_unlink=True)
    return len(jobs)


# ---------------------------------------------------------------------------------------------- 景行楼
def _add(name, bm, mat, parent, like=None):
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    for c in (like or parent).users_collection or [bpy.context.scene.collection]:
        c.objects.link(ob)
    ob.parent = parent
    ob.matrix_parent_inverse = parent.matrix_world.inverted()
    return ob


def _cuboid(bm, lo, hi):
    c = (Vector(lo) + Vector(hi)) / 2
    s = Vector(hi) - Vector(lo)
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(c) @ Matrix.Diagonal((s.x, s.y, s.z, 1.0)))


def _prism_xz(bm, poly, y0, y1):
    """XZ 平面内的多边形沿 Y 拉伸成棱柱。"""
    a = [bm.verts.new((x, y0, z)) for x, z in poly]
    b = [bm.verts.new((x, y1, z)) for x, z in poly]
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    k = len(poly)
    for i in range(k):
        j = (i + 1) % k
        bm.faces.new((a[i], a[j], b[j], b[i]))


def _bbox(o):
    cs = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return (Vector([min(c[i] for c in cs) for i in range(3)]), Vector([max(c[i] for c in cs) for i in range(3)]))


def jx_top():
    par = bpy.data.objects.get("景行楼")
    if par is None or par.get("v4_jx_top"):
        return 0
    towers = sorted((o for o in par.children if o.name.startswith("立柱") and not o.name.startswith(("立柱顶框", "立柱格栅"))),
                    key=lambda o: _bbox(o)[0].x)
    bridge = next(o for o in par.children if o.name.startswith("连廊顶梁"))
    if len(towers) != 2:
        return 0
    (l0, l1), (r0, r1) = _bbox(towers[0]), _bbox(towers[1])
    b0, b1 = _bbox(bridge)
    mat = towers[0].data.materials[-1] if len(towers[0].data.materials) > 1 else towers[0].data.materials[0]
    mat = bpy.data.materials.get("stone_w") or mat
    old = [o for o in par.children if o.name.startswith(("立柱顶框", "立柱格栅"))]
    for o in old:
        bpy.data.objects.remove(o, do_unlink=True)
    ztop = l1.z                                   # 立柱顶 39 m
    y0, y1 = l0.y - 1.5, l1.y + 1.5               # 前后各挑出 1.5 m
    x0, x1 = l0.x - 3.5, r1.x + 3.5               # 两端各挑出 3.5 m
    th, plate = 1.8, 0.45                         # 挑檐总高、顶板厚
    bm = bmesh.new()
    _cuboid(bm, (x0, y0, ztop + th - plate), (x1, y1, ztop + th))                      # 顶板
    for ya, yb in ((y0, y0 + 0.5), (y1 - 0.5, y1)):                                     # 前后檐口板
        _cuboid(bm, (x0, ya, ztop), (x1, yb, ztop + th - plate))
    for xa, xb in ((x0, x0 + 0.5), (x1 - 0.5, x1)):                                     # 两端檐口板
        _cuboid(bm, (xa, y0, ztop), (xb, y1, ztop + th - plate))
    nslat = int((x1 - x0 - 1.0) / 0.9)
    for i in range(1, nslat):                                                           # 底面格栅（沿前后方向）
        x = x0 + 0.5 + i * (x1 - x0 - 1.0) / nslat
        _cuboid(bm, (x - 0.12, y0 + 0.5, ztop + 0.25), (x + 0.12, y1 - 0.5, ztop + th - plate))
    for xe, s in ((x0, 1), (x1, -1)):                                                   # 两端斜撑（挑檐外缘 → 立柱外侧）
        xt = l0.x if s > 0 else r1.x
        _prism_xz(bm, [(xe + s * 0.5, ztop), (xt, ztop), (xt, ztop - 2.6)][::s], l0.y + 0.6, l1.y - 0.6)
    _add("景行楼顶部挑檐", bm, mat, par, towers[0])
    # 连廊顶上的短柱：照片 132 里连廊上方有 3 根
    bm = bmesh.new()
    for k in range(1, 4):
        x = l1.x + (r0.x - l1.x) * k / 4
        for yc in (l1.y - 0.8, l0.y + 0.8):
            _cuboid(bm, (x - 0.45, yc - 0.45, b1.z), (x + 0.45, yc + 0.45, ztop))
    _add("景行楼挑檐短柱", bm, mat, par, towers[0])
    # 立柱内侧翼板：高出挑檐 3.6 m，宽 1.4 m，内侧斜边伸到挑檐上 1.2 m；贴着立柱正面往后 6 m（放在中间会被挑檐挡住，街对面看不到）
    bm = bmesh.new()
    zb, zt = ztop + th, ztop + th + 3.6
    yf = l1.y
    for xi, s in ((l1.x, 1), (r0.x, -1)):
        poly = [(xi - s * 1.4, zb), (xi + s * 1.2, zb), (xi, zt), (xi - s * 1.4, zt)]
        _prism_xz(bm, poly if s > 0 else poly[::-1], yf - 6.0, yf)
    _add("景行楼塔顶翼板", bm, mat, par, towers[0])
    par["v4_jx_top"] = 1
    return dict(removed=len(old), slats=nslat - 1)


def jx_led():
    par = bpy.data.objects.get("景行楼")
    door = next((o for o in (par.children if par else []) if o.name.startswith("门洞入口")), None)
    if door is None or par.get("v4_jx_led"):
        return 0
    d0, d1 = _bbox(door)
    m = bpy.data.materials.get("emit_景行楼电子屏") or bpy.data.materials.new("emit_景行楼电子屏")
    m.use_nodes = True
    nt = m.node_tree
    b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(os.path.join(TEX, "景行楼电子屏.png"), check_existing=True)
    t.interpolation = "Linear"
    nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 6.0
    b.inputs["Roughness"].default_value = 0.35
    frame = bpy.data.materials.get("tile_w") or door.data.materials[-1]
    W = d1.x - d0.x
    z0, z1 = d1.z, d1.z + 1.6
    yf = d1.y
    # 屏框
    bm = bmesh.new()
    _cuboid(bm, (d0.x, yf - 0.2, z0), (d1.x, yf + 0.35, z0 + 0.15))
    _cuboid(bm, (d0.x, yf - 0.2, z1 - 0.15), (d1.x, yf + 0.35, z1 + 0.45))
    _cuboid(bm, (d0.x, yf - 0.2, z0), (d0.x + 0.3, yf + 0.35, z1 + 0.45))
    _cuboid(bm, (d1.x - 0.3, yf - 0.2, z0), (d1.x, yf + 0.35, z1 + 0.45))
    _add("景行楼电子屏框", bm, frame, par, door)
    # 屏面（朝 +Y；从正面看 −X 在右手边，所以 u 从 x1 到 x0）
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    x0, x1 = d0.x + 0.3, d1.x - 0.3
    vs = [bm.verts.new(p) for p in ((x0, yf + 0.3, z0 + 0.15), (x1, yf + 0.3, z0 + 0.15),
                                     (x1, yf + 0.3, z1 - 0.15), (x0, yf + 0.3, z1 - 0.15))]
    f = bm.faces.new(vs)
    for lp, (u, v) in zip(f.loops, ((1, 0), (0, 0), (0, 1), (1, 1))):
        lp[uv].uv = (u, v)
    if f.normal.y < 0:
        f.normal_flip()
    ob = _add("景行楼电子屏", bm, m, par, door)
    if ob.data.polygons[0].normal.y < 0:
        ob.data.flip_normals()
    par["v4_jx_led"] = 1
    return dict(width=round(W, 1))


# ---------------------------------------------------------------------------------------------- 跑道雪
def track():
    n = 0
    for mat in bpy.data.materials:
        if not mat.name.startswith(THIN_SNOW) or not mat.get("v4_snow") or mat.get("v4_track_fix"):
            continue
        for x in mat.node_tree.nodes:
            if x.bl_idname == "ShaderNodeMath" and x.operation == "MULTIPLY" \
                    and abs(x.inputs[1].default_value - 0.55) < 1e-4 \
                    and any(l.to_node.bl_idname == "ShaderNodeMath" and l.to_node.operation == "MAXIMUM"
                            for l in x.outputs[0].links):
                x.inputs[1].default_value = 0.12
                n += 1
            if x.bl_idname == "ShaderNodeTexNoise" and abs(x.inputs["Scale"].default_value - 0.45) < 1e-4:
                x.inputs["Scale"].default_value = 0.2
        mat["v4_track_fix"] = 1
    return n


def apply(mode, seed=11):
    st = dict(skin=skin(), plaza=plaza(mode), jx_top=jx_top(), jx_led=jx_led(), track=track())
    print("polish_v4:", st)
    bpy.context.scene["v4_polish"] = str(st)
    return st

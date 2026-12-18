"""V4 按实拍视频修正的地面细节（参照 06_全景与视频/阜阳师范大学 一镜到底带你了解西湖校区….mp4，2026-12-17 核对）。

在已保存的 .blend 上修改，不动原有几何；需要 shapely（Blender 加 --python-use-system-env，PYTHONPATH 指向装了
shapely 的目录），道路、草坪、广场的平面数据从 xihu_px 重新计算，与建模时同一套坐标。

  road_snow  雪天路面：去掉沥青上那层高频“零星薄雪”（S09 看起来像迷彩斑点）；路面读成湿黑路面 + 大块压实雪，
             车辙、路缘雪泥带仍由 weather_v4.ground_overlays 的网格提供。
  car_snow   行驶车辆车顶积雪 0.5 → 0.1（俯视时整片车流不再全是白车）；停放车辆不变。
  ground     树下卫星底图：草地贴图颜色占比 50% → 80%，黄褐色土斑减半（视频里树下基本是草坪）。
  hedges     校内道路两侧、人行道外侧加修剪绿篱（高 0.85 m、宽 0.9 m），每 30–45 m 留 2.5 m 缺口；
             只放在草坪上，避开建筑、广场、水面、球场。视频 0:47、1:02、1:52、3:47。
  whitewash  树干刷白：离地 1.1 m 以下刷白（对象属性 v4_ww，灌木不刷）。视频 1:37、1:42、2:57、3:22。
  lamps      路灯：V4 的 glTF 欧式灯笼（13 目录 street_lamp_01）换成与实景一致的款式——
             道路旁：灰色单臂路灯，校内 8 m、城市道路 10 m，灯臂朝向最近的道路（视频 1:07、2:17）；
             离道路较远的广场、步道：黑色方柱景观灯 3.2 m（视频 0:57、3:37）。
  bumps      校内道路减速带：路口前 15 m，长路段每 180 m 一道，黄黑相间（视频 0:47、1:42、2:42）。
  balls      南门前隔离桩换成花岗岩石球（直径 0.6 m），并错开加一排（视频 0:02）。
  walker_rot 走路的人朝向修正：18 目录 GLB 导入后物体旋转模式是四元数，walkers_v4 写的欧拉角转身关键帧不起作用，
             人一直朝 −Y，看起来倒着走、横着走。改成 XYZ 欧拉后朝向跟随行进方向。
  flag       逸夫图书馆前国旗：原来是一块纯红色方块。换成按 GB 12982 绘制的五星红旗贴图（details_textures_v4.py），
             40×26 细分平面 + Wave 修改器（靠旗杆一侧固定），随时间飘动。
  banner     景行楼两侧条幅：原来是细体 3D 文字浮在红色方块前。改成对照照片的布面条幅贴图（粗黑体白字、两字一组、
             横向褶皱明暗），删掉原来的 3D 文字。
"""
import os
import math
import random

import bpy
import bmesh
from mathutils import Matrix, Vector

import pbr_v4 as P
import weather_v4 as W

STEPS = ("road_snow", "car_snow", "ground", "hedges", "whitewash", "lamps", "bumps", "balls", "walker_rot", "flag",
         "banner")
TEX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "textures", "v4_details")


def _n(nt, t, **kw):
    x = nt.nodes.new(t)
    for k, v in kw.items():
        setattr(x, k, v)
    return x


def _plain(name, color, rough, metal=0.0, snow=True):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = P.bsdf_of(m)
    c = P.lin(color)
    b.inputs["Base Color"].default_value = tuple(c[:3]) + (1.0,)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if snow:
        W.cover(m, "roof", "snow_soft")
    return m


def _surf():
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import unary_union
    import xihu_px as X
    m = X.m
    roads = [(LineString([m(*p) for p in pts]), w) for pts, w in X.ROADS]
    road_geom = unary_union([l.buffer(w / 2, cap_style="flat", join_style="round") for l, w in roads])
    walk = unary_union([l.buffer(w / 2 + (4.5 if w >= 20 else 1.8), cap_style="flat", join_style="round")
                        for l, w in roads])
    plazas = unary_union([Polygon([m(*p) for p in q]) for q in X.PLAZAS]
                         + [Point(*m(*c)).buffer(r * X.S + 1, quad_segs=24) for c, r in X.CIRCLES])
    lawns = unary_union([Polygon([m(*p) for p in q]) for q in X.LAWNS])
    water = unary_union([Polygon([m(*p) for p in q]) for q in X.WATER])
    courts = unary_union([Polygon([m(*p) for p in q]) for q in X.COURTS])
    return dict(roads=roads, road_geom=road_geom, walk=walk, plazas=plazas, lawns=lawns, water=water, courts=courts)


def _footprints():
    from shapely.geometry import MultiPoint
    from shapely.ops import unary_union
    hulls = []
    for cn in ("校园建筑", "重点建筑"):
        c = bpy.data.collections.get(cn)
        if c is None:
            continue
        for o in c.all_objects:
            if o.type != "MESH" or len(o.data.vertices) < 4:
                continue
            mw = o.matrix_world
            pts = [(v.x, v.y) for v in (mw @ vv.co for vv in o.data.vertices) if v.z < 3.0]
            if len(pts) >= 3:
                h = MultiPoint(pts).convex_hull
                if h.area > 4:
                    hulls.append(h)
    return unary_union(hulls)


# ---------------------------------------------------------------------------------------------- snow fixes
def road_snow():
    n = 0
    for mat in bpy.data.materials:
        if not str(mat.get("v4_snow", "")).startswith("road:") or mat.get("v4_road_fix"):
            continue
        for x in mat.node_tree.nodes:
            if x.bl_idname == "ShaderNodeMath" and x.operation == "MULTIPLY" \
                    and abs(x.inputs[1].default_value - 0.55) < 1e-4 \
                    and any(l.to_node.bl_idname == "ShaderNodeMath" and l.to_node.operation == "MAXIMUM"
                            for l in x.outputs[0].links):
                x.inputs[1].default_value = 0.06
                n += 1
        mat["v4_road_fix"] = 1
    return n


def car_snow():
    n = 0
    for o in bpy.data.objects:
        if abs(float(o.get("parked", -1)) - 0.5) < 1e-6:
            o["parked"] = 0.1
            n += 1
    return n


def ground():
    return _sat_green() + _lawn_green()


def _lawn_green():
    """草坪（grass 材质）：树下大片褐色地面其实是这块草坪。13 目录的草地贴图本身是带土的黄褐色
    （平均 RGB 0.43/0.38/0.24），又混了最多 64% 的枯草，读起来像裸土；照片和实拍视频里是绿草地。
    枯草占比上限 0.64 → 0.2，草地颜色后加色相/饱和度（色相 +0.11、饱和度 1.15、明度 0.92）推向黄绿。"""
    m = bpy.data.materials.get("grass")
    if m is None or m.get("v4_green"):
        return 0
    nt = m.node_tree
    k = 0
    for x in list(nt.nodes):
        if x.bl_idname == "ShaderNodeMapRange" and abs(x.inputs["To Max"].default_value - 0.64) < 1e-4:
            x.inputs["To Max"].default_value = 0.2
            k += 1
        if x.bl_idname == "ShaderNodeMix" and x.data_type == "RGBA" and x.blend_type == "MULTIPLY" \
                and tuple(round(v, 2) for v in x.inputs[7].default_value[:3]) == (0.78, 0.8, 0.72) \
                and x.inputs[6].links:
            src = x.inputs[6].links[0].from_socket
            hs = nt.nodes.new("ShaderNodeHueSaturation")
            hs.name = "v4_lawn_green"
            hs.location = (x.location.x - 200, x.location.y - 150)
            hs.inputs["Hue"].default_value = 0.61
            hs.inputs["Saturation"].default_value = 1.15
            hs.inputs["Value"].default_value = 0.92
            nt.links.new(src, hs.inputs["Color"])
            nt.links.new(hs.outputs["Color"], x.inputs[6])
            k += 1
    m["v4_green"] = 1
    return k


def _sat_green():
    m = bpy.data.materials.get("sat")
    if m is None or not m.get("v4_detail") or m.get("v4_green"):
        return 0
    nt = m.node_tree
    k = 0
    for x in nt.nodes:
        if x.bl_idname == "ShaderNodeMix" and x.data_type == "RGBA" and x.blend_type == "MIX":
            f = x.inputs["Factor"]
            if not f.links and abs(f.default_value - 0.5) < 1e-4 and x.inputs[6].links and x.inputs[7].links:
                f.default_value = 0.8
                k += 1
        if x.bl_idname == "ShaderNodeMath" and x.operation == "MULTIPLY" and abs(x.inputs[1].default_value - 0.8) < 1e-4 \
                and x.inputs[0].links and x.inputs[0].links[0].from_node.bl_idname == "ShaderNodeMath" \
                and x.inputs[0].links[0].from_node.operation == "SUBTRACT":
            x.inputs[1].default_value = 0.4
            k += 1
    m["v4_green"] = 1
    return k


# ---------------------------------------------------------------------------------------------- hedges
def hedges(S, rng):
    import build_campus as bc
    from shapely.geometry import Point
    from shapely.ops import unary_union
    keep_out = unary_union([S["walk"].buffer(0.05), S["plazas"].buffer(1.5), S["water"].buffer(1.0),
                            S["courts"].buffer(1.5), _footprints().buffer(2.0)])
    strips, gaps = [], []
    for line, w in S["roads"][3:]:
        if w >= 20:
            continue
        o = w / 2 + 1.8 + 0.5
        for side in (o, -o):
            l2 = line.offset_curve(side)
            if l2.is_empty:
                continue
            strips.append(l2.buffer(0.45, cap_style="flat"))
            d = rng.uniform(5, 20)
            while d < l2.length:
                gaps.append(l2.interpolate(d).buffer(1.25))
                d += rng.uniform(30, 45)
    g = unary_union(strips).difference(keep_out).difference(unary_union(gaps)).intersection(S["lawns"])
    parts = [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and p.area > 2.5]
    mat = bpy.data.materials.get("hedge") or _plain("hedge", "#355a25", 0.9, snow=False)
    C = bpy.data.collections.get("V4_路边绿篱") or bpy.data.collections.new("V4_路边绿篱")
    if C.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(C)
    for k, p in enumerate(parts):
        bc.prism(p.simplify(0.05), 0.0, 0.85, f"路边绿篱_{k:03d}", mat, mat, C)
    return dict(pieces=len(parts), length_m=round(sum(p.area for p in parts) / 0.9))


# ---------------------------------------------------------------------------------------------- whitewash
def whitewash():
    n_mat = 0
    for mat in bpy.data.materials:
        if mat.get("v3_bark") is None or mat.get("v4_ww"):
            continue
        nt = mat.node_tree
        b = P.bsdf_of(mat)
        if b is None or not b.inputs["Base Color"].links:
            continue
        src = b.inputs["Base Color"].links[0].from_socket
        tc = _n(nt, "ShaderNodeTexCoord")
        sep = _n(nt, "ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sep.inputs[0])
        # 刷白高度 1.05–1.15 m，上沿 3 cm 过渡；对象属性 v4_ww 控制（灌木、苗木为 0）
        mr = _n(nt, "ShaderNodeMapRange")
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 1.13, 1.10
        nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
        at = _n(nt, "ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="v4_ww")
        fac = _n(nt, "ShaderNodeMath", operation="MULTIPLY")
        nt.links.new(mr.outputs[0], fac.inputs[0])
        nt.links.new(at.outputs["Fac"], fac.inputs[1])
        mx = _n(nt, "ShaderNodeMix", data_type="RGBA")
        nt.links.new(fac.outputs[0], mx.inputs["Factor"])
        nt.links.new(src, mx.inputs[6])
        mx.inputs[7].default_value = tuple(P.lin("#e6e4dc")[:3]) + (1.0,)
        nt.links.new(mx.outputs[2], b.inputs["Base Color"])
        mat["v4_ww"] = 1
        n_mat += 1
    n_obj = 0
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.data.materials:
            continue
        if not any(m and m.get("v3_bark") is not None for m in o.data.materials):
            continue
        sp = str(o.data.get("species", o.data.name)).lower()
        if "shrub" in sp or "灌木" in sp:
            continue
        o["v4_ww"] = 1.0
        n_obj += 1
    return dict(materials=n_mat, trees=n_obj)


# ---------------------------------------------------------------------------------------------- lamps
def _box(bm, c, size, rot=None):
    m = Matrix.Translation(c)
    if rot is not None:
        m = m @ rot
    m = m @ Matrix.Diagonal((size[0], size[1], size[2], 1.0))
    return bmesh.ops.create_cube(bm, size=1.0, matrix=m)["verts"]


def _mesh(name, bm, mats, groups):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    k = 0
    for gi, nf in groups:
        for p in me.polygons[k:k + nf]:
            p.material_index = gi
        k += nf
    return me


def _road_lamp(H):
    grey = _plain("v4_lamp_grey", "#a7abae", 0.4, 0.45)
    lens = _plain("v4_lamp_lens", "#eeece4", 0.25, snow=False)
    bm = bmesh.new()
    _box(bm, (0, 0, 0.3), (0.34, 0.34, 0.6))
    bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=0.1, radius2=0.055, depth=H,
                          matrix=Matrix.Translation((0, 0, H / 2)))
    a = math.atan2(0.35, 1.9)
    _box(bm, (0.95, 0, H + 0.15), (1.95, 0.07, 0.07), Matrix.Rotation(-a, 4, "Y"))
    _box(bm, (2.15, 0, H + 0.33), (0.85, 0.34, 0.12), Matrix.Rotation(-0.08, 4, "Y"))
    n_grey = len(bm.faces)
    _box(bm, (2.15, 0, H + 0.265), (0.7, 0.26, 0.02), Matrix.Rotation(-0.08, 4, "Y"))
    return _mesh(f"v4_路灯单臂_{H:g}m", bm, [grey, lens], [(0, n_grey), (1, len(bm.faces) - n_grey)])


def _garden_lamp():
    black = _plain("v4_lamp_black", "#1f2224", 0.45, 0.35)
    lens = _plain("v4_lamp_lens", "#eeece4", 0.25, snow=False)
    bm = bmesh.new()
    _box(bm, (0, 0, 1.1), (0.16, 0.16, 2.2))
    _box(bm, (0, 0, 2.95), (0.16, 0.16, 0.1))
    _box(bm, (0, 0, 3.15), (0.26, 0.26, 0.08))
    n1 = len(bm.faces)
    _box(bm, (0, 0, 2.55), (0.19, 0.19, 0.7))
    return _mesh("v4_景观灯方柱", bm, [black, lens], [(0, n1), (1, len(bm.faces) - n1)])


def lamps(S):
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    old = [o for o in bpy.data.objects if o.name.startswith("路灯_glTF_")]
    if not old:
        return 0
    meshes = {8: _road_lamp(8.0), 10: _road_lamp(10.0), "g": _garden_lamp()}
    C = bpy.data.collections.get("V4_路灯") or bpy.data.collections.new("V4_路灯")
    if C.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(C)
    st = {"road8": 0, "road10": 0, "garden": 0}
    for o in old:
        p = Point(o.location.x, o.location.y)
        best = None
        for line, w in S["roads"]:
            d = line.distance(p) - w / 2
            if best is None or d < best[0]:
                best = (d, line, w)
        d, line, w = best
        if d < 3.0:
            q = nearest_points(line, p)[0]
            yaw = math.atan2(q.y - p.y, q.x - p.x)
            H = 10 if w >= 20 else 8
            me, key = meshes[H], f"road{H}"
        else:
            yaw, me, key = o.rotation_euler.z, meshes["g"], "garden"
        ob = bpy.data.objects.new(f"路灯_{key}_{sum(st.values()):03d}", me)
        C.objects.link(ob)
        ob.location = (o.location.x, o.location.y, o.location.z)
        ob.rotation_euler = (0, 0, yaw)
        st[key] += 1
        bpy.data.objects.remove(o, do_unlink=True)
    for c in ("V4_路灯_glTF", "V4_glTF原型_路灯"):
        cc = bpy.data.collections.get(c)
        if cc is not None and not cc.all_objects:
            bpy.data.collections.remove(cc)
    return st


# ---------------------------------------------------------------------------------------------- speed bumps
def bumps(S, rng):
    from shapely.ops import unary_union
    yellow = _plain("v4_bump_yellow", "#d6a51f", 0.55)
    black = _plain("v4_bump_black", "#1d1d1d", 0.6)
    campus = S["roads"][3:]
    bm = bmesh.new()
    idx = []
    n = 0
    for i, (line, w) in enumerate(campus):
        if w >= 20 or line.length < 60:
            continue
        others = unary_union([l.buffer(ww / 2 + 3) for j, (l, ww) in enumerate(S["roads"]) if l is not line])
        ds = [15.0, line.length - 15.0] + [d for d in range(180, int(line.length) - 60, 180)]
        for d in ds:
            p = line.interpolate(d)
            if others.contains(p):
                continue
            q = line.interpolate(min(line.length, d + 0.5))
            t = Vector((q.x - p.x, q.y - p.y, 0)).normalized()
            a = Vector((-t.y, t.x, 0))
            half = w / 2 - 0.3
            k, u = 0, -half
            while u < half - 1e-3:
                u2 = min(half, u + 0.5)
                c = Vector((p.x, p.y, 0.095)) + a * ((u + u2) / 2)
                rot = Matrix.Rotation(math.atan2(a.y, a.x), 4, "Z")
                before = len(bm.faces)
                _box(bm, c, (u2 - u, 0.36, 0.05), rot)
                idx += [k % 2] * (len(bm.faces) - before)
                u, k = u2, k + 1
            n += 1
    if n == 0:
        bm.free()
        return 0
    me = bpy.data.meshes.new("v4_减速带")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(yellow)
    me.materials.append(black)
    for p, i in zip(me.polygons, idx):
        p.material_index = i
    ob = bpy.data.objects.new("减速带", me)
    C = bpy.data.collections.get("车辆行人与设施") or bpy.context.scene.collection
    C.objects.link(ob)
    return n


# ---------------------------------------------------------------------------------------------- south gate balls
def balls():
    stone = _plain("v4_granite_ball", "#bcb9b1", 0.6)
    old = [o for o in bpy.data.objects if o.name.startswith("隔离桩") and o.parent is not None
           and o.parent.name.startswith("南门")]
    if not old:
        return 0
    bm0 = bmesh.new()
    bmesh.ops.create_uvsphere(bm0, u_segments=20, v_segments=12, radius=0.3)
    me = bpy.data.meshes.new("v4_石球")
    bm0.to_mesh(me)
    bm0.free()
    me.materials.append(stone)
    for p in me.polygons:
        p.use_smooth = True
    par = old[0].parent
    R = par.matrix_world.to_3x3().normalized()
    out = R @ Vector((0, -1, 0))
    along = R @ Vector((1, 0, 0))
    C = old[0].users_collection[0]
    n = 0
    for o in old:
        cs = [o.matrix_world @ Vector(c) for c in o.bound_box]
        cx = sum(v.x for v in cs) / 8
        cy = sum(v.y for v in cs) / 8
        z0 = min(v.z for v in cs)
        for off in (Vector((0, 0, 0)), out * 1.8 + along * 2.5):
            ob = bpy.data.objects.new("南门石球", me)
            C.objects.link(ob)
            ob.location = Vector((cx, cy, z0 + 0.3)) + off
            n += 1
        bpy.data.objects.remove(o, do_unlink=True)
    return n


# ---------------------------------------------------------------------------------------------- walkers / flag / banners
def walker_rot():
    n = 0
    for o in bpy.data.objects:
        if o.type == "ARMATURE" and o.name.startswith("V4_行人_") and o.rotation_mode != "XYZ":
            o.rotation_mode = "XYZ"
            n += 1
    return n


def _tex_mat(name, path, rough, alpha=False):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = P.bsdf_of(m)
    t = _n(nt, "ShaderNodeTexImage")
    t.image = bpy.data.images.load(path, check_existing=True)
    t.interpolation = "Cubic"
    nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    b.inputs["Sheen Weight"].default_value = 0.3
    return m


def _grid(name, origin, ax_u, ax_v, lu, lv, nu, nv):
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    vs = [[bm.verts.new(origin + ax_u * (lu * i / nu) + ax_v * (lv * j / nv)) for j in range(nv + 1)]
          for i in range(nu + 1)]
    for i in range(nu):
        for j in range(nv):
            f = bm.faces.new((vs[i][j], vs[i + 1][j], vs[i + 1][j + 1], vs[i][j + 1]))
            for lp, (a, b) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                lp[uv].uv = (a / nu, b / nv)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def flag():
    old = [o for o in bpy.data.objects if o.name.startswith("国旗") and o.type == "MESH" and not o.get("v4_flag")]
    if not old:
        return 0
    m = _tex_mat("v4_国旗", os.path.join(TEX, "国旗.png"), 0.6)
    n = 0
    for o in old:
        cs = [o.matrix_world @ Vector(c) for c in o.bound_box]
        lo = Vector((min(c.x for c in cs), min(c.y for c in cs), min(c.z for c in cs)))
        hi = Vector((max(c.x for c in cs), max(c.y for c in cs), max(c.z for c in cs)))
        ext = hi - lo
        ax_u = Vector((1, 0, 0)) if ext.x >= ext.y else Vector((0, 1, 0))     # 旗面长边方向，从旗杆一侧（最小端）开始
        L = max(ext.x, ext.y)
        Hh = ext.z
        org = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
        org = org - ax_u * (L / 2)
        me = _grid("v4_国旗", org, ax_u, Vector((0, 0, 1)), L, Hh, 40, 26)
        me.materials.append(m)
        ob = bpy.data.objects.new("国旗", me)
        ob["v4_flag"] = 1
        for c in o.users_collection:
            c.objects.link(ob)
        vg = ob.vertex_groups.new(name="飘动")
        for v in me.vertices:
            t = (v.co - org).dot(ax_u) / L
            vg.add([v.index], min(1.0, t ** 1.3 * 1.1), "REPLACE")
        w = ob.modifiers.new("飘动", "WAVE")
        w.use_x, w.use_y = (ax_u.x > 0.5), (ax_u.y > 0.5)
        w.use_normal = True
        w.vertex_group = vg.name
        w.height, w.width, w.narrowness, w.speed = 0.22, 1.7, 1.2, 0.045
        w.start_position_x, w.start_position_y = org.x, org.y
        w.use_cyclic = True
        bpy.data.objects.remove(o, do_unlink=True)
        n += 1
    return n


def banner():
    texts = [o for o in bpy.data.objects if o.name.startswith("校训") and o.type in ("FONT", "MESH", "CURVE")]
    boards = [o for o in bpy.data.objects if o.name.startswith("条幅") and o.type == "MESH" and not o.get("v4_banner")]
    if not boards:
        return 0
    n = 0
    for o in boards:
        mw = o.matrix_world
        best = max(o.data.polygons, key=lambda p: p.area)
        nrm = (mw.to_3x3() @ best.normal).normalized()
        # 朝外的那一大面：法线背离楼体中心（父物体原点）
        par = o.parent
        ctr = par.matrix_world.translation if par else Vector((0, 0, 0))
        faces = [p for p in o.data.polygons if p.area > 0.5 * best.area]
        def out_score(p):
            c = mw @ p.center
            return (mw.to_3x3() @ p.normal).normalized().dot((c - ctr).normalized())
        face = max(faces, key=out_score)
        nrm = (mw.to_3x3() @ face.normal).normalized()
        pts = [mw @ o.data.vertices[i].co for i in face.vertices]
        zlo, zhi = min(p.z for p in pts), max(p.z for p in pts)
        horiz = Vector((-nrm.y, nrm.x, 0)).normalized()          # 从外面看过去的“向右”方向
        us = [p.dot(horiz) for p in pts]
        c0 = sum(pts, Vector()) / len(pts)
        org = Vector((c0.x, c0.y, zlo)) + horiz * (min(us) - c0.dot(horiz)) + nrm * 0.012
        Wd, Hd = max(us) - min(us), zhi - zlo
        # 左右：在楼的局部坐标里 x<0 是从正面看的左边（厚德博学…）
        lx = (par.matrix_world.inverted() @ c0).x if par else c0.x
        side = "左" if lx < 0 else "右"
        m = _tex_mat(f"v4_景行楼条幅_{side}", os.path.join(TEX, f"景行楼条幅_{side}.jpg"), 0.75)
        me = _grid(f"v4_条幅_{side}", org, horiz, Vector((0, 0, 1)), Wd, Hd, 2, 12)
        for l in me.uv_layers[0].data:
            l.uv = (l.uv[0], l.uv[1])
        me.materials.append(m)
        ob = bpy.data.objects.new(f"条幅布面_{side}", me)
        for c in o.users_collection:
            c.objects.link(ob)
        o["v4_banner"] = 1
        n += 1
    for t in texts:
        bpy.data.objects.remove(t, do_unlink=True)
    return dict(banners=n, removed_text=len(texts))


def apply(mode, seed=11):
    rng = random.Random(seed)
    S = _surf()
    st = dict(road_snow=road_snow(), car_snow=car_snow(), ground=ground(), hedges=hedges(S, rng),
              whitewash=whitewash(), lamps=lamps(S), bumps=bumps(S, rng), balls=balls(),
              walker_rot=walker_rot(), flag=flag(), banner=banner())
    print("details_v4:", st)
    bpy.context.scene["v4_details"] = str(st)
    return st

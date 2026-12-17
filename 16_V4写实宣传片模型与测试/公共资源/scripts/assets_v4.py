"""V4 导入 13_写实渲染素材_CC0/06_可导入3D资产 里的三个 glTF 模型（Poly Haven，CC0）：
  · 木质长椅 painted_wooden_bench：替换 V3 程序长椅，位置、朝向沿用 V3（V3 长椅位置按照片和广场布局摆放）
  · 路灯 street_lamp_01：替换 V3 程序路灯，位置沿用 V3；高度按 V3 灯杆高度等比缩放。款式与校内实际路灯不完全一致，列为待核实
  · 草丛 grass_medium_01（16 个变体）：用几何节点实例化，散布在北门、景行楼、正行楼、图书馆、南门附近草坪边缘
三个模型各只导入一份网格，其余都是实例（链接同一网格），不增加显存。
"""
import math
import os
import random

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
A = os.path.join(REPO, "13_写实渲染素材_CC0", "06_可导入3D资产")
BENCH = os.path.join(A, "01_木质长椅_painted_wooden_bench", "painted_wooden_bench_1k.gltf")
LAMP = os.path.join(A, "02_路灯_street_lamp_01", "street_lamp_01_1k.gltf")
GRASS = os.path.join(A, "03_草丛_grass_medium_01", "grass_medium_01_1k.gltf")

REPORT = {}


def import_gltf(path, coll_name):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    coll = bpy.data.collections.new(coll_name)
    bpy.context.scene.collection.children.link(coll)
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        coll.objects.link(o)
        o.hide_render = True
        o.hide_viewport = True
    return [o for o in new if o.type == "MESH"], coll


def _parts(matname):
    m = bpy.data.materials.get(matname)
    if m is None:
        return []
    return [o for o in bpy.data.objects if o.type == "MESH" and any(s.material == m for s in o.material_slots)]


def _world_bbox(o):
    pts = np.array([o.matrix_world @ Vector(c) for c in o.bound_box])
    return pts.min(0), pts.max(0), pts


def _cluster(objs, radius):
    """把同一个设施的多个零件（V3 长椅：木条 + 铁架；路灯：灯杆 + 灯头）按位置归成一组。"""
    groups = []
    for o in objs:
        lo, hi, _ = _world_bbox(o)
        c = (lo + hi) / 2
        for g in groups:
            if np.linalg.norm(g["c"][:2] - c[:2]) < radius:
                g["objs"].append(o)
                g["lo"], g["hi"] = np.minimum(g["lo"], lo), np.maximum(g["hi"], hi)
                break
        else:
            groups.append(dict(c=c, objs=[o], lo=lo, hi=hi))
    return groups


def _yaw_of(group):
    """长边方向（XY 平面主轴）"""
    pts = np.concatenate([_world_bbox(o)[2][:, :2] for o in group["objs"]])
    pts = pts - pts.mean(0)
    w, v = np.linalg.eigh(pts.T @ pts)
    ax = v[:, np.argmax(w)]
    return math.atan2(ax[1], ax[0])


def benches():
    parts = _parts("bench_wood") + _parts("bench_iron")
    parts = list(dict.fromkeys(parts))
    if not parts:
        return 0
    meshes, coll = import_gltf(BENCH, "V4_glTF原型_长椅")
    proto = meshes[0]
    lo, hi, _ = _world_bbox(proto)
    long_is_x = (hi[0] - lo[0]) >= (hi[1] - lo[1])
    out = bpy.data.collections.new("V4_长椅_glTF")
    bpy.context.scene.collection.children.link(out)
    n = 0
    for g in _cluster(parts, 1.2):
        ob = bpy.data.objects.new(f"长椅_glTF_{n:03d}", proto.data)
        out.objects.link(ob)
        yaw = _yaw_of(g) - (0 if long_is_x else math.pi / 2)
        ob.location = (float(g["c"][0]), float(g["c"][1]), float(g["lo"][2]))
        ob.rotation_euler = (0, 0, yaw)
        for o in g["objs"]:
            bpy.data.objects.remove(o)
        n += 1
    REPORT["benches"] = n
    return n


def lamps():
    parts = list(dict.fromkeys(_parts("lamp_metal") + _parts("lamp_head")))
    if not parts:
        return 0
    meshes, coll = import_gltf(LAMP, "V4_glTF原型_路灯")
    proto = meshes[0]
    lo, hi, _ = _world_bbox(proto)
    ph = hi[2] - lo[2]
    out = bpy.data.collections.new("V4_路灯_glTF")
    bpy.context.scene.collection.children.link(out)
    n = 0
    for g in _cluster(parts, 1.0):
        h = float(g["hi"][2] - g["lo"][2])
        if h < 2.0:
            continue
        # 灯杆底部中心：最低处的 xy
        base = None
        for o in g["objs"]:
            l2, h2, pts = _world_bbox(o)
            if base is None or l2[2] < base[2]:
                base = ((l2 + h2) / 2)[:2].tolist() + [float(l2[2])]
        ob = bpy.data.objects.new(f"路灯_glTF_{n:03d}", proto.data)
        out.objects.link(ob)
        s = min(2.0, max(0.8, h / ph))
        ob.scale = (s, s, s)
        ob.location = base
        ob.rotation_euler = (0, 0, _yaw_of(g))
        for o in g["objs"]:
            bpy.data.objects.remove(o)
        n += 1
    REPORT["lamps"] = n
    return n


def _nn(N, t, **kw):
    x = N.new(t)
    for k, v in kw.items():
        setattr(x, k, v)
    return x


def grass(centers, radius=110.0, count=6000, seed=17):
    """草丛实例：只在关键建筑附近草坪内、离草坪边缘 3 m 以内撒点（近景镜头才看得到草丛）。"""
    lawn = bpy.data.objects.get("草坪")
    if lawn is None:
        return 0
    meshes, coll = import_gltf(GRASS, "V4_glTF原型_草丛")
    rnd = random.Random(seed)
    me = lawn.data
    mw = lawn.matrix_world
    tris = []
    me.calc_loop_triangles()
    for t in me.loop_triangles:
        vs = [mw @ me.vertices[i].co for i in t.vertices]
        c = (vs[0] + vs[1] + vs[2]) / 3
        if any((Vector((c.x, c.y)) - Vector(cc)).length < radius for cc in centers):
            tris.append((vs, t.area))
    if not tris:
        return 0
    from shapely.geometry import Point
    import bmesh
    # 草坪边界（用于离边缘距离）
    bnd = []
    bm = bmesh.new()
    bm.from_mesh(me)
    for e in bm.edges:
        if e.is_boundary:
            a, b = mw @ e.verts[0].co, mw @ e.verts[1].co
            bnd.append(((a.x, a.y), (b.x, b.y)))
    bm.free()
    from shapely.geometry import MultiLineString
    edge = MultiLineString(bnd) if bnd else None
    areas = np.array([a for _, a in tris])
    cdf = np.cumsum(areas) / areas.sum()
    pts = []
    tries = 0
    while len(pts) < count and tries < count * 30:
        tries += 1
        vs, _ = tris[int(np.searchsorted(cdf, rnd.random()))]
        r1, r2 = rnd.random(), rnd.random()
        if r1 + r2 > 1:
            r1, r2 = 1 - r1, 1 - r2
        p = vs[0] + (vs[1] - vs[0]) * r1 + (vs[2] - vs[0]) * r2
        if edge is not None and edge.distance(Point(p.x, p.y)) > 3.0:
            continue
        pts.append((p.x, p.y, p.z))
    pm = bpy.data.meshes.new("v4_grass_points")
    pm.from_pydata(pts, [], [])
    ob = bpy.data.objects.new("V4_草丛_glTF实例", pm)
    bpy.context.scene.collection.objects.link(ob)
    mod = ob.modifiers.new("grass", "NODES")
    g = bpy.data.node_groups.new("V4_草丛实例", "GeometryNodeTree")
    g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    N, L = g.nodes, g.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    ci = N.new("GeometryNodeCollectionInfo")
    ci.inputs["Collection"].default_value = coll
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    ip = N.new("GeometryNodeInstanceOnPoints")
    ip.inputs["Pick Instance"].default_value = True
    L.new(gi.outputs[0], ip.inputs["Points"])
    L.new(ci.outputs[0], ip.inputs["Instance"])
    idx = N.new("GeometryNodeInputIndex")
    ri = _nn(N, "FunctionNodeRandomValue", data_type="INT")
    ri.inputs["Min"].default_value = 0
    ri.inputs["Max"].default_value = len(meshes) - 1
    ri.inputs["Seed"].default_value = seed
    L.new(idx.outputs[0], ri.inputs["ID"])
    L.new(ri.outputs["Value"], ip.inputs["Instance Index"])
    rr = _nn(N, "FunctionNodeRandomValue", data_type="FLOAT_VECTOR")
    rr.inputs["Max"].default_value = (0, 0, 6.283)
    rr.inputs["Seed"].default_value = seed + 1
    L.new(idx.outputs[0], rr.inputs["ID"])
    L.new(rr.outputs[0], ip.inputs["Rotation"])
    rs = _nn(N, "FunctionNodeRandomValue", data_type="FLOAT")
    rs.inputs["Min"].default_value, rs.inputs["Max"].default_value = 1.2, 2.4
    rs.inputs["Seed"].default_value = seed + 2
    L.new(idx.outputs[0], rs.inputs["ID"])
    L.new(rs.outputs["Value"], ip.inputs["Scale"])
    L.new(ip.outputs[0], go.inputs[0])
    mod.node_group = g
    ob.visible_shadow = True
    REPORT["grass_clumps"] = len(pts)
    return len(pts)


def apply(key_points):
    benches()
    lamps()
    grass(key_points)
    print("assets_v4:", REPORT)
    return REPORT

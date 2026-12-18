"""V4 几何细节补充（在已保存的 .blend 上加，不动原几何）：

  ac      空调外机：按立面材质的窗格（与着色器同一套 u = Nx·Py − Ny·Px、格宽、层高）放在窗台下方，
          外机 0.85 × 0.32 × 0.58 m，离墙 0.17 m；宿舍 60%、普通教学楼 25%、景行楼 / 笃行楼 / 正行楼 8–10% 的窗下有。
          只放在 2.5 m 以上、立面多边形内部的窗位，避免悬空。
  （屋顶设备不用另加：V2/V3 生成屋顶时已放了楼梯间和空调机组 roof_clutter。roof() 保留但默认不执行。）
新增材质接 weather_v4 积雪（朝上的面积雪）。合并成每栋楼一个网格，物体数不多。
"""
import math
import random

import bpy
import bmesh
from mathutils import Vector

import pbr_v4 as P

AC_RATE = {"fac_dorm": 0.6, "fac_generic": 0.25, "fac_jingxing": 0.1, "fac_duxing": 0.1, "fac_zx_wing": 0.1,
           "fac_zhengxing": 0.08}
COLLS = ("校园建筑", "重点建筑")


def _mat(name, color, rough, metal=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = P.bsdf_of(m)
    b.inputs["Base Color"].default_value = P.lin(color) + (1.0,) if len(P.lin(color)) == 3 else P.lin(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    import weather_v4 as W
    W.cover(m, "roof", "snow_soft")
    return m


def _grid(mat):
    fr = [n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeMath" and n.operation == "FRACT"]
    cell = fh = None
    for f in fr:
        d = f.inputs[0].links[0].from_node
        src = d.inputs[0].links[0].from_socket
        if src.name == "Z" and fh is None:
            fh = d.inputs[1].default_value
        elif cell is None:
            cell = d.inputs[1].default_value
    return cell, fh


def _inside(pt, poly):
    x, y = pt
    c = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            c = not c
    return c


def _edge_dist(pt, poly):
    best = 1e9
    p = Vector((pt[0], pt[1]))
    for i in range(len(poly)):
        a = Vector(poly[i])
        b = Vector(poly[(i + 1) % len(poly)])
        ab = b - a
        t = max(0.0, min(1.0, (p - a).dot(ab) / max(ab.length_squared, 1e-9)))
        best = min(best, (a + ab * t - p).length)
    return best


def _box(bm, c, ax, ay, az, sx, sy, sz, mi_body, mi_front=None):
    """中心 c，三个单位轴 ax ay az，半尺寸 sx sy sz；ay 正向那一面用 mi_front。"""
    vs = []
    for dz in (-1, 1):
        for dy in (-1, 1):
            for dx in (-1, 1):
                vs.append(bm.verts.new(c + ax * (dx * sx) + ay * (dy * sy) + az * (dz * sz)))
    idx = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    for k, q in enumerate(idx):
        f = bm.faces.new([vs[i] for i in q])
        f.material_index = mi_front if (mi_front is not None and k == 3) else mi_body
    return vs


def ac(rng):
    body = _mat("v4_ac_unit", "#d8d7d1", 0.5)
    grille = _mat("v4_ac_grille", "#7d8184", 0.6)
    n_units = 0
    # 先固定楼的列表：循环里会往同一集合加新物体，边遍历边改会跳过大部分楼
    objs = list({o.name: o for cn in COLLS for o in bpy.data.collections[cn].all_objects if o.type == "MESH"}.values())
    for o in objs:
        if True:
            me = o.data
            mw = o.matrix_world
            bm = bmesh.new()
            for p in me.polygons:
                m = o.material_slots[p.material_index].material if o.material_slots else None
                if m is None or m.name not in AC_RATE or p.area < 15:
                    continue
                nw = (mw.to_3x3() @ p.normal).normalized()
                if abs(nw.z) > 0.1:
                    continue
                n2 = Vector((nw.x, nw.y, 0)).normalized()
                t = Vector((-n2.y, n2.x, 0))
                cell, fh = _grid(m)
                if not cell or not fh:
                    continue
                pts = [mw @ me.vertices[i].co for i in p.vertices]
                poly = [(v.dot(t), v.z) for v in pts]
                plane = pts[0].dot(n2)
                s0, s1 = min(q[0] for q in poly), max(q[0] for q in poly)
                z0, z1 = min(q[1] for q in poly), max(q[1] for q in poly)
                rate = AC_RATE[m.name]
                for k in range(math.ceil(s0 / cell - 0.5), math.floor(s1 / cell - 0.5) + 1):
                    u = (k + 0.5) * cell
                    if u < s0 + 0.8 or u > s1 - 0.8:
                        continue
                    for j in range(max(1, math.ceil((z0 + 2.5) / fh)), int(z1 // fh) + 1):
                        z = j * fh + 0.28 * fh - 0.36
                        if z - 0.3 < max(z0, 2.2) or z + 0.6 > z1:
                            continue
                        if rng.random() > rate or not _inside((u, z), poly) or not _inside((u, z + 0.9), poly):
                            continue
                        c = t * u + n2 * (plane + 0.17) + Vector((0, 0, z))
                        _box(bm, c, t, n2, Vector((0, 0, 1)), 0.425, 0.16, 0.29, 0, 1)
                        n_units += 1
            if bm.faces:
                me2 = bpy.data.meshes.new(o.name + "_空调外机")
                bm.to_mesh(me2)
                me2.materials.append(body)
                me2.materials.append(grille)
                ob = bpy.data.objects.new(o.name + "_空调外机", me2)
                o.users_collection[0].objects.link(ob)
            bm.free()
    return n_units


def roof(rng):
    hv = _mat("v4_roof_hvac", "#a9acad", 0.45, 0.6)
    tank = _mat("v4_roof_tank", "#e3e2dd", 0.4)
    n = 0
    seen = set()
    for cn in COLLS:
        for o in bpy.data.collections[cn].all_objects:
            if o.type != "MESH" or o.name in seen:
                continue
            seen.add(o.name)
            me = o.data
            mw = o.matrix_world
            bm = bmesh.new()
            for p in me.polygons:
                m = o.material_slots[p.material_index].material if o.material_slots else None
                if m is None or not m.name.startswith("roof") or m.name.startswith("roof_sat"):
                    continue
                nw = (mw.to_3x3() @ p.normal).normalized()
                if nw.z < 0.95 or p.area < 120:
                    continue
                pts = [mw @ me.vertices[i].co for i in p.vertices]
                if min(v.z for v in pts) < 6:
                    continue
                zr = max(v.z for v in pts)
                # 长边方向
                e = max(((pts[(i + 1) % len(pts)] - pts[i]) for i in range(len(pts))), key=lambda v: v.length)
                ax = Vector((e.x, e.y, 0)).normalized()
                ay = Vector((-ax.y, ax.x, 0))
                poly = [(v.x, v.y) for v in pts]
                xs, ys = [q[0] for q in poly], [q[1] for q in poly]
                want = max(1, min(6, int(p.area / 250)))
                placed = []
                for _ in range(want * 30):
                    if len(placed) >= want:
                        break
                    q = (rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys)))
                    if not _inside(q, poly) or _edge_dist(q, poly) < 2.5:
                        continue
                    if any((Vector(q) - Vector(r)).length < 4.0 for r in placed):
                        continue
                    placed.append(q)
                    c = Vector((q[0], q[1], zr))
                    if rng.random() < 0.75:
                        _box(bm, c + Vector((0, 0, 0.7)), ax, ay, Vector((0, 0, 1)), 1.1, 0.65, 0.7, 0)
                        _box(bm, c + Vector((0, 0, 0.1)), ax, ay, Vector((0, 0, 1)), 1.2, 0.75, 0.1, 0)   # 底座
                    else:
                        _box(bm, c + Vector((0, 0, 1.0)), ax, ay, Vector((0, 0, 1)), 0.9, 0.9, 1.0, 1)
                    n += 1
            if bm.faces:
                me2 = bpy.data.meshes.new(o.name + "_屋顶设备")
                bm.to_mesh(me2)
                me2.materials.append(hv)
                me2.materials.append(tank)
                ob = bpy.data.objects.new(o.name + "_屋顶设备", me2)
                o.users_collection[0].objects.link(ob)
            bm.free()
    return n


def apply(mode, seed=7):
    rng = random.Random(seed)
    st = dict(ac_units=ac(rng))
    print("geometry_v4:", st)
    bpy.context.scene["v4_geometry"] = str(st)
    return st

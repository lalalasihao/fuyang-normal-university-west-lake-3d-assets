"""V4 第三轮修正（2026-12-18，服务器 S05 / S15 样片和 S25 预览检查后）。作为 upgrade_v4.py 的第 8 步 round3 应用，不需要 shapely。

  duxing     笃行楼（新材料工科实验实训中心）主入口：照片 010 和设计效果图 021 显示入口在风车形四翼围出的院子底部，
             即中庭朝院子的侧面，不在中庭南北两端。东西两个院子各加：
               · 4.2 m 高的入口平台（平台下首层是深色玻璃门），平台前 23 级大台阶（宽 12 m），两侧挡墙、中间两道扶手，
                 平台边玻璃栏板，台阶脚和平台上各两个花池；
               · 平台以上的浅灰竖向格栅立面（边框、楼层横带、22 根竖格栅）；
               · 平台门厅上方红字电子屏“阜阳师范大学欢迎您”（details_textures_v4.py led_dx 生成）；
               · 台阶前 27 m × 24 m 石材铺装（原来是草坪）。
             中庭南北两端（S10 镜头看到的是南端，院子被楼翼挡住）原有竖格栅也换成浅灰，格栅后加实墙和楼层横带。
             台阶、平台、铺装用 stone_w / plaza_granite，自动接积雪；铺装范围内的树、灌木、站着的人移走。
  south_gate 南门广场原来是一整块抬高 13 cm 的板，压住了门前的西湖大道（道路、车道线、黄色网格线、雪天的湿路面和
             路缘雪泥带都在板下面），车看起来是在广场上开，雪后整片发白。照片 2、4（09 目录南门对照）里门前就是西湖大道。
             把广场板沿道路北侧边线切掉，露出道路；广场上画在车道里的 9 条车位线、落在车道里的石球删除。
  people     S15 景行楼北广场：polish 只把落单的人改成走路，成组的人都站着，镜头里只有两三个人在动。
             这一片（x 30–160、y 240–300）里：落单的人走路；两到四人的组拆成两人一排并肩走（同步往返）；
             五人以上的组留三个人站着交谈，其余两两走开。
"""
import math
import os
import random

import bpy
import bmesh
from mathutils import Matrix, Vector

import walkers_v4 as WK
import polish_v4 as PO

STEPS = ("duxing", "south_gate", "people")
TEX = PO.TEX


# ---------------------------------------------------------------------------------------------- 通用
def _addl(name, bm, mat, parent, like):
    """bm 的坐标就是 parent 的局部坐标。"""
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    for m in (mat if isinstance(mat, (list, tuple)) else [mat]):
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    for c in like.users_collection or [bpy.context.scene.collection]:
        c.objects.link(ob)
    ob.parent = parent
    ob.matrix_parent_inverse = Matrix.Identity(4)
    return ob


def _box(bm, a, b, mi=0):
    c = (Vector(a) + Vector(b)) / 2
    s = Vector(b) - Vector(a)
    r = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(c) @ Matrix.Diagonal((abs(s.x), abs(s.y), abs(s.z), 1.0)))
    for v in r["verts"]:
        for f in v.link_faces:
            f.material_index = mi


def _prism(bm, poly, y0, y1, mi=0):
    """poly 是 (x, z) 多边形，沿 y 拉伸。"""
    a = [bm.verts.new((x, y0, z)) for x, z in poly]
    b = [bm.verts.new((x, y1, z)) for x, z in poly]
    fs = [bm.faces.new(a[::-1]), bm.faces.new(b)]
    k = len(poly)
    for i in range(k):
        j = (i + 1) % k
        fs.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    for f in fs:
        f.material_index = mi


def _mat(name):
    return bpy.data.materials.get(name)


def _fin_material():
    m = _mat("duxing_fin")
    if m:
        return m
    m = _mat("grey_cladding").copy()
    m.name = "duxing_fin"
    nt = m.node_tree
    b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    lk = b.inputs["Base Color"].links
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    mul.inputs[7].default_value = (1.55, 1.55, 1.57, 1)       # 照片 010：浅灰铝格栅、浅灰实墙，比原来的 grey_cladding 亮
    if lk:
        nt.links.new(lk[0].from_socket, mul.inputs[6])
    else:
        mul.inputs[6].default_value = b.inputs["Base Color"].default_value
    nt.links.new(mul.outputs[2], b.inputs["Base Color"])
    b.inputs["Metallic"].default_value = 0.35
    return m


def _led_material(name, image):
    m = _mat(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(os.path.join(TEX, image), check_existing=True)
    t.interpolation = "Linear"
    nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 6.0
    b.inputs["Roughness"].default_value = 0.35
    return m


# ---------------------------------------------------------------------------------------------- 笃行楼入口
def _local_bbox(o, inv):
    cs = [inv @ (o.matrix_world @ v.co) for v in o.data.vertices]
    return (Vector([min(c[i] for c in cs) for i in range(3)]), Vector([max(c[i] for c in cs) for i in range(3)]))


def _entrance(par, like, s, yc, xf, mats):
    """s = −1 朝 −x（西院），+1 朝 +x（东院）；xf = 中庭侧面 x；yc = 院子中线 y。d = 离开立面的距离。"""
    stone, glass_dark, rail_glass, hedge, grey, fin, frame, led, paving = mats
    X = lambda d: xf + s * d                                      # noqa: E731
    Z_T = 4.2                                                     # 平台面
    NST, RUN = 23, 0.35
    rise = Z_T / (NST + 1)
    d_foot = 6.0 + NST * RUN
    tag = "西" if s < 0 else "东"
    # 平台 + 台阶 + 挡墙 + 花池（石材，接积雪）
    bm = bmesh.new()
    _box(bm, (X(0), yc - 11, 0), (X(6.0), yc + 11, Z_T))
    for k in range(NST):
        _box(bm, (X(6.0 + k * RUN), yc - 6, 0), (X(6.0 + (k + 1) * RUN), yc + 6, Z_T - (k + 1) * rise))
    for y0, y1 in ((yc - 6.5, yc - 6.0), (yc + 6.0, yc + 6.5)):
        poly = [(X(6.0), 0), (X(d_foot + 0.3), 0), (X(d_foot + 0.3), 0.95), (X(6.0), Z_T + 0.95)]
        _prism(bm, poly if s > 0 else poly[::-1], y0, y1)
    for d0, d1, z0, z1, ya, yb in ((d_foot + 0.6, d_foot + 2.6, 0, 0.75, 7.0, 9.6), (3.6, 5.6, Z_T, Z_T + 0.7, 7.5, 10.4)):
        for sy in (-1, 1):
            _box(bm, (X(d0), yc + sy * ya, z0), (X(d1), yc + sy * yb, z1))
    _addl(f"笃行楼{tag}院入口平台台阶", bm, stone, par, like)
    # 台阶前的铺装广场（照片 010 台阶前是石材铺地，不是草坪）
    bm = bmesh.new()
    _box(bm, (X(6.0), yc - 13.5, 0.0), (X(d_foot + 16.0), yc + 13.5, 0.09))
    _addl(f"笃行楼{tag}院入口铺装", bm, paving, par, like)
    # 花池里的灌木
    bm = bmesh.new()
    for d0, d1, z0, ya, yb in ((d_foot + 0.75, d_foot + 2.45, 0.75, 7.15, 9.45), (3.75, 5.45, Z_T + 0.7, 7.65, 10.25)):
        for sy in (-1, 1):
            _box(bm, (X(d0), yc + sy * ya, z0), (X(d1), yc + sy * yb, z0 + 0.45))
    _addl(f"笃行楼{tag}院入口花池绿篱", bm, hedge, par, like)
    # 平台下首层玻璃门（台阶两侧）
    bm = bmesh.new()
    for sy in (-1, 1):
        _box(bm, (X(6.0), yc + sy * 6.8, 0.15), (X(6.06), yc + sy * 10.4, 3.3))
    # 平台上门厅玻璃（电子屏下方）
    _box(bm, (X(0), yc - 9.6, Z_T), (X(0.08), yc + 9.6, 6.75))
    _addl(f"笃行楼{tag}院入口玻璃门", bm, glass_dark, par, like)
    # 栏杆：平台边玻璃栏板 + 台阶扶手
    bm = bmesh.new()
    for ya, yb in ((yc - 11, yc - 6.5), (yc + 6.5, yc + 11)):
        _box(bm, (X(5.9), ya, Z_T), (X(5.96), yb, Z_T + 1.1))
    for sy in (-1, 1):
        _box(bm, (X(0.2), yc + sy * 11 - 0.03, Z_T), (X(6.0), yc + sy * 11 + 0.03, Z_T + 1.1))
    _addl(f"笃行楼{tag}院入口玻璃栏板", bm, rail_glass, par, like)
    bm = bmesh.new()
    for yr in (yc - 2.0, yc + 2.0):
        poly = [(X(6.0), Z_T + 0.86), (X(d_foot), rise + 0.86), (X(d_foot), rise + 0.94), (X(6.0), Z_T + 0.94)]
        _prism(bm, poly if s > 0 else poly[::-1], yr - 0.03, yr + 0.03)
        for d in (6.1, 6.0 + NST * RUN / 2, d_foot - 0.1):
            z = Z_T - (d - 6.0) / RUN * rise
            _box(bm, (X(d - 0.03), yr - 0.03, z - rise), (X(d + 0.03), yr + 0.03, z + 0.9))
    _addl(f"笃行楼{tag}院入口扶手", bm, grey, par, like)
    # 竖向格栅立面：边框、顶带、楼层横带、竖格栅
    bm = bmesh.new()
    for sy in (-1, 1):
        _box(bm, (X(0), yc + sy * 11.0, Z_T), (X(0.9), yc + sy * 12.0, 22.6))
    _box(bm, (X(0), yc - 12, 21.2), (X(0.9), yc + 12, 22.6))
    for z0 in (7.7, 11.6, 15.5, 19.4):
        _box(bm, (X(0), yc - 11, z0), (X(0.16), yc + 11, z0 + 0.8))
    n = 22
    ys = [yc - 10.5 + 21.0 * i / (n - 1) for i in range(n)]
    for y in ys:
        _box(bm, (X(0), y - 0.11, 7.7), (X(0.75), y + 0.11, 21.2))
    for i in range(n - 1):                                     # 格栅后面：三格里两格是实墙，一格是竖条窗
        if i % 3 != 1:
            _box(bm, (X(0), ys[i] + 0.11, 7.7), (X(0.05), ys[i + 1] - 0.11, 21.2))
    _addl(f"笃行楼{tag}院入口竖向格栅", bm, fin, par, like)
    # 电子屏：屏框 + 屏面（从正面看，右手边：西院是 −y，东院是 +y）
    bm = bmesh.new()
    _box(bm, (X(0), yc - 4.5, 6.75), (X(0.34), yc + 4.5, 6.9))
    _box(bm, (X(0), yc - 4.5, 7.55), (X(0.34), yc + 4.5, 7.7))
    for sy in (-1, 1):
        _box(bm, (X(0), yc + sy * 4.5 - sy * 0.15, 6.75), (X(0.34), yc + sy * 4.5, 7.7))
    _addl(f"笃行楼{tag}院电子屏框", bm, frame, par, like)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    yl, yr = (yc + 4.35, yc - 4.35) if s < 0 else (yc - 4.35, yc + 4.35)   # 左 → 右
    vs = [bm.verts.new(p) for p in ((X(0.3), yl, 6.9), (X(0.3), yr, 6.9), (X(0.3), yr, 7.55), (X(0.3), yl, 7.55))]
    f = bm.faces.new(vs)
    for lp, uvv in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        lp[uv].uv = uvv
    me = bpy.data.meshes.new(f"笃行楼{tag}院电子屏")
    bm.to_mesh(me)
    bm.free()
    if (me.polygons[0].normal.x > 0) != (s > 0):
        me.flip_normals()
    me.materials.append(led)
    ob = bpy.data.objects.new(me.name, me)
    for c in like.users_collection:
        c.objects.link(ob)
    ob.parent = par
    ob.matrix_parent_inverse = Matrix.Identity(4)
    # 台阶、平台、花池范围（局部坐标），用来清掉挡路的树和人
    return (min(X(-0.5), X(d_foot + 16.5)), max(X(-0.5), X(d_foot + 16.5)), yc - 14.0, yc + 14.0)


def duxing():
    par = bpy.data.objects.get("笃行楼")
    if par is None or par.get("v4_dx_entrance"):
        return 0
    inv = par.matrix_world.inverted()
    ch = {c.name: c for c in par.children}
    atr = ch["中庭"]
    a0, a1 = _local_bbox(atr, inv)
    w = {k: _local_bbox(ch[k], inv) for k in ("笃行楼0", "笃行楼1", "笃行楼2", "笃行楼3")}
    hedge = next((m for m in bpy.data.materials if m.name.startswith("hedge")), _mat("green_roof"))
    mats = (_mat("stone_w"), _mat("shadow_glass") or _mat("glass_big"), _mat("rail_glass"), hedge,
            _mat("grey_cladding"), _fin_material(), _mat("tile_w"), _led_material("emit_笃行楼电子屏", "笃行楼电子屏.png"),
            _mat("plaza_granite"))
    yw = (w["笃行楼0"][0].y + w["笃行楼2"][1].y) / 2          # 西院：0 号楼南墙和 2 号楼北墙之间
    ye = (w["笃行楼1"][0].y + w["笃行楼3"][1].y) / 2          # 东院：1 号楼南墙和 3 号楼北墙之间
    zones = [_entrance(par, atr, -1, yw, a0.x, mats), _entrance(par, atr, 1, ye, a1.x, mats)]
    # 中庭南北两端（S10 能看到南端）：原有竖格栅换成同样的浅灰，格栅后加实墙和楼层横带，不再是一整面深色玻璃
    fins = [c for c in par.children if c.name.startswith("入口竖向格栅")]
    for f in fins:
        f.data.materials[0] = mats[5]
    bm = bmesh.new()
    for yf, sy in ((a1.y, 1), (a0.y, -1)):
        xs = sorted({round(_local_bbox(f, inv)[0].x + 0.11, 2) for f in fins
                     if abs((_local_bbox(f, inv)[0].y if sy > 0 else _local_bbox(f, inv)[1].y) - yf) < 0.05})
        for i in range(len(xs) - 1):
            if i % 3 != 1:
                _box(bm, (xs[i] + 0.11, yf, 4.6), (xs[i + 1] - 0.11, yf + sy * 0.05, 21.5))
        for z0 in (7.7, 11.6, 15.5, 19.4):
            _box(bm, (xs[0], yf, z0), (xs[-1], yf + sy * 0.16, z0 + 0.8))
    _addl("笃行楼中庭两端格栅实墙", bm, mats[5], par, atr)
    removed = 0
    for o in list(bpy.data.objects):
        if o.parent is not None or o.type not in ("MESH", "EMPTY", "ARMATURE"):
            continue
        if not o.name.startswith(("树_", "灌木", "行人", "路灯", "庭院灯", "长椅")):
            continue
        p = inv @ o.matrix_world.translation
        if any(x0 <= p.x <= x1 and y0 <= p.y <= y1 for x0, x1, y0, y1 in zones):
            for c in list(o.children_recursive):
                bpy.data.objects.remove(c, do_unlink=True)
            bpy.data.objects.remove(o, do_unlink=True)
            removed += 1
    par["v4_dx_entrance"] = 1
    return dict(west_y=round(yw, 2), east_y=round(ye, 2), removed=removed)


# ---------------------------------------------------------------------------------------------- 南门广场
def south_gate():
    pl = bpy.data.objects.get("南门广场")
    road = bpy.data.objects.get("道路")
    if pl is None or road is None or pl.get("v4_cut_road"):
        return 0
    sc = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for x in range(-150, 0, 5):                        # 从广场板下面往下打射线，找道路北边线
        for k in range(120):
            y = -360 - k * 0.25
            hit, loc, _n, _i, ob, _m = sc.ray_cast(dg, Vector((x, y, 0.12)), Vector((0, 0, -1)))
            if hit and ob == road:
                pts.append((x, y))
                break
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    k = sum((p[0] - mx) * (p[1] - my) for p in pts) / sum((p[0] - mx) ** 2 for p in pts)
    co = Vector((mx, my + 0.1, 0))                     # 切线比路边往北 0.1 m
    no = Vector((-k, 1, 0)).normalized()               # 指向北（广场一侧）
    inv = pl.matrix_world.inverted()
    co_l = inv @ co
    no_l = (inv.to_3x3().transposed().inverted() @ no).normalized()
    bm = bmesh.new()
    bm.from_mesh(pl.data)
    r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co_l, plane_no=no_l,
                               clear_inner=True)
    cut = [e for e in r["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
    if cut:
        bmesh.ops.holes_fill(bm, edges=cut, sides=0)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(pl.data)
    bm.free()
    pl.data.update()
    gone = 0
    for o in list(bpy.data.objects):
        if not o.name.startswith(("车位线", "南门石球")):
            continue
        p = o.matrix_world.translation
        if o.name.startswith("车位线") or (p - co).dot(no) < 0.6:
            bpy.data.objects.remove(o, do_unlink=True)
            gone += 1
    pl["v4_cut_road"] = 1
    return dict(edge_pts=n, slope=round(k, 4), removed=gone)


# ---------------------------------------------------------------------------------------------- S15 广场人物
REGION = (30.0, 160.0, 240.0, 300.0)


def _clusters(objs, r=2.5):
    left = set(objs)
    out = []
    while left:
        o = left.pop()
        grp, stack = [o], [o]
        while stack:
            q = stack.pop()
            near = [x for x in left if (x.location - q.location).length < r]
            for x in near:
                left.discard(x)
                grp.append(x)
                stack.append(x)
        out.append(sorted(grp, key=lambda x: x.name))
    return sorted(out, key=lambda g: g[0].name)


def people(mode, seed=318):
    sc = bpy.context.scene
    sc.frame_set(WK.F0)
    protos = PO._protos()
    pool = {k: v for k, v in WK.POOL[mode].items() if k in protos}
    if not pool or sc.get("v4_round3_people"):
        return 0
    keys = sorted(pool)
    dest = bpy.data.collections["车辆行人与设施"]
    dg = bpy.context.evaluated_depsgraph_get()
    rng = random.Random(seed)
    x0, x1, y0, y1 = REGION
    static = [o for o in dest.objects if o.name.startswith("行人") and o.type == "MESH"
              and not (o.animation_data and o.animation_data.action)
              and x0 <= o.location.x <= x1 and y0 <= o.location.y <= y1]
    jobs, kept = [], 0
    for grp in _clusters(static):
        movers = grp
        if len(grp) >= 5:
            c = sum((o.location for o in grp), Vector()) / len(grp)
            grp = sorted(grp, key=lambda o: (o.location - c).length)
            kept += 3
            movers = grp[3:]
        for i in range(0, len(movers), 2):
            jobs.append(movers[i:i + 2])
    made = skipped = 0
    for chunk in jobs:
        p = sum((o.location for o in chunk), Vector()) / len(chunk)
        p.z = chunk[0].location.z
        if not WK._on_plaza(dg, p):
            skipped += len(chunk)
            continue
        offs = (0.0,) if len(chunk) == 1 else (-0.36, 0.36)
        best = None
        for _ in range(16):
            th = rng.uniform(0, 2 * math.pi)
            d = Vector((math.cos(th), math.sin(th), 0.0))
            side = Vector((-d.y, d.x, 0.0))
            fa = min(WK._free_distance(dg, p + side * o, d, 40.0) for o in offs)
            fb = min(WK._free_distance(dg, p + side * o, -d, 40.0) for o in offs)
            if fa + fb >= 12.0 and (best is None or fa + fb > best[3]):
                best = (d, side, fb, fa + fb)
        if best is None:
            skipped += len(chunk)
            continue
        d, side, fb, length = best
        tseed = rng.randrange(1 << 30)
        speed = rng.uniform(1.0, 1.35)
        for o, off in zip(chunk, offs):
            cid = rng.choices(keys, weights=[pool[k] for k in keys])[0]
            arm = WK._make_walker(protos[cid], rng, dest, cid)
            WK._pingpong(arm, protos[cid], random.Random(tseed), p + side * off - d * fb, d, length, speed,
                         rng.uniform(0.95, 1.05))
            bpy.data.objects.remove(o, do_unlink=True)
            made += 1
    sc["v4_round3_people"] = 1
    return dict(region_static=len(static), walkers=made, kept_standing=kept, skipped=skipped)


def apply(mode, seed=11):
    st = dict(duxing=duxing(), south_gate=south_gate(), people=people(mode))
    print("round3_v4:", st)
    bpy.context.scene["v4_round3"] = str(st)
    return st

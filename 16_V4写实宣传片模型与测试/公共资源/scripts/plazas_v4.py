"""V4 第六轮：三处广场照 2023 年航拍全景改成园林式（2026-12-19）。作为 upgrade_v4.py 的第 11 步 plazas 应用。

依据：阜师大记者团 2023 年 720 云航拍全景（用户付费下载，只作参考，不进成片、不进仓库）：
7 号“图书馆前”、9 号“喷泉广场”（实为南门上空往北）、1 号“西湖一区”（正行楼上空往北）。
在模型里同位置渲 360° 全景对比后，三处广场与实景差别最大：模型是整片红格铺装，实景以绿地、花坛、树丛为主。

  library  逸夫广场：去掉 80 × 73 m 整片铺装和同心圆铺装。改为：图书馆台阶前一块前庭（含旗台）；
           中轴 12 m 步道往南接勤行路；原圆形喷泉改为八角形水池，池中央绿岛托着原有日晷；
           步道两侧各一块紫红叶灌木花坛（绿篱镶边）；花坛以北、前庭两侧种香樟、桂花树丛。
  south    南门内侧：去掉 112 × 43 m 整片铺装；南门广场板切到门内 3 m 为止。改为：门内一块方形广场（中间深色石材嵌板），
           一条斜向步道接南秀园中轴；其余是草坪，草坪上几组不规则树丛。
  shulin   书林广场：去掉 63 × 132 m 整片铺装和同心圆铺装。改为：沿正行楼—景行楼中轴（偏北约 16°）一条 22 m 宽主路，
           正行楼北侧半圆形入口广场；主路两侧草坪，每 22 m 一条横向小路，路边两列桂花，草坪上散植香樟。
  新种的树和花坛范围内（含会走过去的路线）的人移走。新材质只有紫红叶灌木（复制绿篱材质，自带积雪）。
"""
import math
import random

import bpy
import bmesh
from mathutils import Matrix, Vector

STEPS = ("library", "south", "shulin")
COLL = "V4_广场园林化"
TREE_COLL = "树木"


# ---------------------------------------------------------------------------------------------- 通用
def _coll():
    c = bpy.data.collections.get(COLL)
    if c is None:
        c = bpy.data.collections.new(COLL)
        bpy.context.scene.collection.children.link(c)
    return c


def _obj(name, bm, mats):
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    _coll().objects.link(ob)
    return ob


def _slab(bm, pts, z0, z1, mi=0):
    """2D 多边形（逆时针）拉成 z0–z1 的板。"""
    a = [bm.verts.new((x, y, z0)) for x, y in pts]
    b = [bm.verts.new((x, y, z1)) for x, y in pts]
    fs = [bm.faces.new(a[::-1]), bm.faces.new(b)]
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        fs.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    for f in fs:
        f.material_index = mi


def _ring(bm, c, r0, r1, z0, z1, n=8, rot=math.pi / 8, mi=0):
    """正 n 边形环（池沿）。"""
    P = lambda r, k: (c[0] + r * math.cos(rot + 2 * math.pi * k / n), c[1] + r * math.sin(rot + 2 * math.pi * k / n))
    for k in range(n):
        q = [P(r0, k), P(r0, k + 1), P(r1, k + 1), P(r1, k)]
        _slab(bm, q[::-1] if _area(q) < 0 else q, z0, z1, mi)


def _ngon(c, r, n=8, rot=math.pi / 8):
    return [(c[0] + r * math.cos(rot + 2 * math.pi * k / n), c[1] + r * math.sin(rot + 2 * math.pi * k / n)) for k in range(n)]


def _area(p):
    return sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p))) / 2


def _inside(pt, poly):
    x, y = pt
    c = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _dist_poly(pt, poly):
    """点到多边形边界的距离（在内部时为负）。"""
    x, y = pt
    d = 1e9
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy + 1e-9)))
        d = min(d, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return -d if _inside(pt, poly) else d


def _mat(name):
    m = bpy.data.materials.get(name)
    if m is None:
        raise KeyError("缺少材质 " + name)
    return m


def _redleaf():
    m = bpy.data.materials.get("hedge_redleaf")
    if m:
        return m
    m = _mat("hedge").copy()
    m.name = "hedge_redleaf"
    nt = m.node_tree
    b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    # 全景 7：步道两侧是紫红叶灌木（红花檵木一类）。原绿篱的底色换成按世界坐标噪声深浅变化的紫红，积雪节点保持不动
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.9
    nz.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position, e[1].position = 0.3, 0.72
    e[0].color = (0.045, 0.014, 0.018, 1)
    e[1].color = (0.15, 0.04, 0.05, 1)
    nt.links.new(nz.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.7
    return m


def _delete_faces(obj, polys):
    """删掉 obj 中心点落在任一 polys 内的面。"""
    me = obj.data
    mw = obj.matrix_world
    bm = bmesh.new()
    bm.from_mesh(me)
    kill = []
    for f in bm.faces:
        c = mw @ f.calc_center_median()
        if any(_inside((c.x, c.y), p) for p in polys):
            kill.append(f)
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    bm.to_mesh(me)
    bm.free()
    return len(kill)


def _cut_keep_below(obj, y_cut):
    """把 obj（世界坐标）在 y = y_cut 处切开，只保留 y < y_cut 的部分。"""
    me = obj.data
    inv = obj.matrix_world.inverted()
    co = inv @ Vector((0, y_cut, 0))
    no = (obj.matrix_world.to_3x3().transposed() @ Vector((0, 1, 0))).normalized()
    bm = bmesh.new()
    bm.from_mesh(me)
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=no, clear_outer=True, use_snap_center=False)
    bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary])
    bm.to_mesh(me)
    bm.free()


_SRC = {}


def _tree_sources(kinds):
    if not _SRC:
        for o in bpy.data.objects:
            if o.type == "MESH" and o.name.startswith("树_") and o.parent is None and o.data:
                k = o.data.name.split("_")[1] if "_" in o.data.name else ""
                if "LOD" in o.data.name:
                    continue
                _SRC.setdefault(k, []).append(o)
    out = []
    for k in kinds:
        out += _SRC.get(k, [])
    if not out:
        raise KeyError("找不到树的样本：" + ",".join(kinds))
    return out


def _plant(pts, kinds, rng, tag, scale=(0.85, 1.15)):
    srcs = _tree_sources(kinds)
    coll = bpy.data.collections.get(TREE_COLL) or _coll()
    made = []
    for i, (x, y) in enumerate(pts):
        s = rng.choice(srcs)
        o = s.copy()
        o.name = f"树_{tag}_{i:03d}"
        k = rng.uniform(*scale)
        o.location = (x, y, s.location.z)
        o.rotation_euler = (s.rotation_euler.x, s.rotation_euler.y, rng.uniform(0, 2 * math.pi))
        o.scale = (s.scale.x * k, s.scale.y * k, s.scale.z * k)
        coll.objects.link(o)
        made.append(o)
    return made


def _poisson(rect, spacing, rng, ok, tries=4000, existing=()):
    x0, x1, y0, y1 = rect
    pts = []
    olds = list(existing)
    for _ in range(tries):
        p = (rng.uniform(x0, x1), rng.uniform(y0, y1))
        if not ok(p):
            continue
        if any((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 < spacing * spacing for q in pts):
            continue
        if any((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 < (spacing * 0.8) ** 2 for q in olds):
            continue
        pts.append(p)
    return pts


def _existing_trees(rect):
    x0, x1, y0, y1 = rect
    return [(o.location.x, o.location.y) for o in bpy.data.objects
            if o.name.startswith("树") and o.parent is None and x0 - 10 < o.location.x < x1 + 10 and y0 - 10 < o.location.y < y1 + 10]


def _clear_people(blocked, rect):
    """blocked(p) 为真的位置上不能有人：站着的人按位置删；会走的人（V4_行人_* 骨架）抽样 40 帧，路过就删。"""
    x0, x1, y0, y1 = rect
    n = 0
    for o in list(bpy.data.objects):
        if o.name.startswith("行人") and o.parent is None:
            p = o.matrix_world.translation
            if x0 <= p.x <= x1 and y0 <= p.y <= y1 and blocked((p.x, p.y)):
                bpy.data.objects.remove(o, do_unlink=True)
                n += 1
    walkers = [o for o in bpy.data.objects if o.type == "ARMATURE" and o.name.startswith("V4_行人_")]
    sc = bpy.context.scene
    f0 = sc.frame_current
    hit = set()
    for f in range(1, 3601, 90):
        sc.frame_set(f)
        for o in walkers:
            if o.name in hit:
                continue
            p = o.matrix_world.translation
            if x0 <= p.x <= x1 and y0 <= p.y <= y1 and blocked((p.x, p.y)):
                hit.add(o.name)
    sc.frame_set(f0)
    for nm in hit:
        o = bpy.data.objects.get(nm)
        for c in list(o.children_recursive):
            bpy.data.objects.remove(c, do_unlink=True)
        bpy.data.objects.remove(o, do_unlink=True)
        n += 1
    return n


# ---------------------------------------------------------------------------------------------- 逸夫广场
def library():
    sc = bpy.context.scene
    if sc.get("v4_plaza_library"):
        return "skip"
    rng = random.Random(71)
    plaza = _mat("plaza_v3")
    gran = _mat("granite_dark")
    water = _mat("water")
    grass = _mat("grass")
    hedge = _mat("hedge")
    red = _redleaf()
    sq = [(-39.8, -106.0), (39.8, -106.0), (39.8, -33.0), (-39.8, -33.0)]
    k = _delete_faces(bpy.data.objects["广场"], [sq])
    for n in ("同心圆铺装.002", "喷泉水面", "喷泉池沿"):
        o = bpy.data.objects.get(n)
        if o:
            bpy.data.objects.remove(o, do_unlink=True)
    C = (-5.3, -80.8)
    cx = C[0]
    court = _ngon(C, 17.0)
    fore = [(-30, -60), (30, -60), (30, -42.5), (-30, -42.5)]
    walk_s = [(cx - 6, -106.5), (cx + 6, -106.5), (cx + 6, C[1] - 14), (cx - 6, C[1] - 14)]
    walk_n = [(cx - 6, C[1] + 14), (cx + 6, C[1] + 14), (cx + 6, -59.5), (cx - 6, -59.5)]
    bm = bmesh.new()
    for p in (court, fore, walk_s, walk_n):
        _slab(bm, p, 0.0, 0.1, 0)
    _ring(bm, C, 9.4, 10.2, 0.0, 0.75, mi=1)                    # 八角形池沿
    _slab(bm, _ngon(C, 9.45), 0.0, 0.55, 2)                     # 水面
    # 中央凸起的圆形种植台（照片 117：深色石材围边、顶上是草，日晷立在中间）
    _slab(bm, _ngon(C, 4.3, 32, 0.0), 0.0, 1.2, 3)
    _ring(bm, C, 4.25, 4.7, 0.0, 1.3, n=32, rot=0.0, mi=1)
    # 步道两侧紫红叶花坛（绿篱镶边），形状照全景 7：外缘斜向前庭
    beds = []
    for sgn in (-1, 1):
        q = [(cx + sgn * 8.5, -104.5), (cx + sgn * 32, -104.5), (cx + sgn * 32, -88), (cx + sgn * 17.5, -91.5), (cx + sgn * 8.5, -96)]
        if sgn > 0:
            q = q[::-1]
        if _area(q) < 0:
            q = q[::-1]
        beds.append(q)
        _slab(bm, q, 0.0, 0.55, 4)
        cen = (sum(p[0] for p in q) / len(q), sum(p[1] for p in q) / len(q))
        inner = [(cen[0] + (p[0] - cen[0]) * 0.86, cen[1] + (p[1] - cen[1]) * 0.8) for p in q]
        _slab(bm, inner, 0.5, 0.95, 5)
    _obj("逸夫广场_园林化", bm, [plaza, gran, water, grass, hedge, red])
    # 日晷原来高 7.2 m、盘径约 5 m，照片 117 里石座约 1 m 宽、盘径约 1.8 m：绕底座中心缩到 0.55 倍，放到种植台顶面
    base = bpy.data.objects.get("日晷座")
    if base is not None:
        bb = [base.matrix_world @ Vector(v) for v in base.bound_box]
        c0 = Vector((sum(v.x for v in bb) / 8, sum(v.y for v in bb) / 8, min(v.z for v in bb)))
        M = Matrix.Translation((0, 0, 1.2)) @ Matrix.Translation(c0) @ Matrix.Scale(0.55, 4) @ Matrix.Translation(-c0)
        for nm in ("日晷座", "日晷石盘"):
            o = bpy.data.objects.get(nm)
            if o is not None:
                o.matrix_world = M @ o.matrix_world
    # 树丛：前庭两侧、花坛以北
    paved = [court, fore, walk_s, walk_n] + beds

    def ok(p):
        return all(_dist_poly(p, q) > 3.0 for q in paved)

    pts = []
    for rect in ((-39, -16, -88, -61), (6, 38, -88, -61), (-39, -31, -104, -60), (28, 39, -104, -60)):
        pts += _poisson(rect, 6.5, rng, ok, existing=_existing_trees((-40, 40, -106, -33)) + pts)
    trees = _plant(pts, ("camphor", "osmanthus"), rng, "逸夫广场")
    tp = [(t.location.x, t.location.y) for t in trees]

    def blocked(p):
        return (any(_inside(p, q) for q in beds) or math.hypot(p[0] - C[0], p[1] - C[1]) < 10.8
                or any((p[0] - a) ** 2 + (p[1] - b) ** 2 < 2.2 ** 2 for a, b in tp))

    ppl = _clear_people(blocked, (-42, 42, -108, -30))
    sc["v4_plaza_library"] = 1
    return dict(paving_faces_removed=k, trees=len(trees), people_removed=ppl)


# ---------------------------------------------------------------------------------------------- 南门内侧
def south():
    sc = bpy.context.scene
    if sc.get("v4_plaza_south"):
        return "skip"
    rng = random.Random(53)
    plaza = _mat("plaza_granite")
    gran = _mat("granite_dark")
    rect = [(-115.3, -345.7), (-3.2, -345.7), (-3.2, -302.4), (-115.3, -302.4)]
    k = _delete_faces(bpy.data.objects["广场"], [rect])
    sg = bpy.data.objects.get("南门广场")
    if sg is not None:
        _cut_keep_below(sg, -341.5)
    sqr = [(-85, -342), (-63, -342), (-63, -322), (-85, -322)]
    inlay = [(-80, -338), (-68, -338), (-68, -326), (-80, -326)]
    walk = [(-81, -322.5), (-67, -322.5), (-36, -301.5), (-52, -301.5)]
    bm = bmesh.new()
    _slab(bm, sqr, 0.0, 0.11, 0)
    _slab(bm, inlay, 0.0, 0.13, 1)
    _slab(bm, walk, 0.0, 0.11, 0)
    _obj("南门内侧_园林化", bm, [plaza, gran])
    paved = [sqr, walk]

    def ok(p):
        return _inside(p, rect) and all(_dist_poly(p, q) > 3.5 for q in paved) and p[1] < -305

    # 不规则树丛：几个丛心，丛内 4–7 棵
    pts = []
    olds = _existing_trees((-116, -3, -346, -302))
    for c in [(-105, -334), (-98, -312), (-58, -337), (-40, -324), (-18, -338), (-14, -312), (-108, -322)]:
        for _ in range(rng.randint(4, 7)):
            for _t in range(40):
                p = (c[0] + rng.gauss(0, 5.0), c[1] + rng.gauss(0, 4.0))
                if ok(p) and all((p[0] - a) ** 2 + (p[1] - b) ** 2 > 5.2 ** 2 for a, b in pts + olds):
                    pts.append(p)
                    break
    trees = _plant(pts, ("camphor", "osmanthus", "ginkgo"), rng, "南门内侧")
    tp = [(t.location.x, t.location.y) for t in trees]

    def blocked(p):
        return any((p[0] - a) ** 2 + (p[1] - b) ** 2 < 2.2 ** 2 for a, b in tp)

    ppl = _clear_people(blocked, (-118, 0, -348, -300))
    sc["v4_plaza_south"] = 1
    return dict(paving_faces_removed=k, trees=len(trees), people_removed=ppl)


# ---------------------------------------------------------------------------------------------- 书林广场
def shulin():
    sc = bpy.context.scene
    if sc.get("v4_plaza_shulin"):
        return "skip"
    rng = random.Random(29)
    plaza = _mat("plaza_v3")
    hedge = _mat("hedge")
    rect = [(3.2, 62.8), (66.3, 62.8), (66.3, 195.4), (3.2, 195.4)]
    k = _delete_faces(bpy.data.objects["广场"], [rect])
    o = bpy.data.objects.get("同心圆铺装.001")
    if o:
        bpy.data.objects.remove(o, do_unlink=True)
    A, B = Vector((21.0, 70.5)), Vector((55.0, 189.0))
    d = (B - A).normalized()
    n = Vector((d.y, -d.x))
    L = (B - A).length
    W = 16.0

    def at(t, s):
        p = A + d * t + n * s
        return (p.x, p.y)

    main = [at(0, -W), at(0, W), at(L, W), at(L, -W)]
    main = main if _area(main) > 0 else main[::-1]
    # 半圆入口广场（正行楼北侧）
    semi = [at(0, -30)] + [at(30 * math.sin(a), -30 * math.cos(a)) for a in [math.pi * i / 20 for i in range(1, 20)]] + [at(0, 30)]
    semi = semi if _area(semi) > 0 else semi[::-1]
    bm = bmesh.new()
    _slab(bm, main, 0.0, 0.1, 0)
    _slab(bm, semi, 0.0, 0.1, 0)
    cross = []
    for t in (46, 68, 90, 112):
        q = [at(t - 1.2, -36), at(t + 1.2, -36), at(t + 1.2, 36), at(t - 1.2, 36)]
        q = q if _area(q) > 0 else q[::-1]
        cross.append(q)
        _slab(bm, q, 0.0, 0.09, 0)
    # 主路两侧矮绿篱（在横路处断开）
    for s in (-1, 1):
        ts = [33, 44.8, 47.2, 66.8, 69.2, 88.8, 91.2, 110.8, 113.2, L - 4]
        for a, b in zip(ts[0::2], ts[1::2]):
            q = [at(a, s * (W + 0.3)), at(b, s * (W + 0.3)), at(b, s * (W + 1.3)), at(a, s * (W + 1.3))]
            q = q if _area(q) > 0 else q[::-1]
            _slab(bm, q, 0.0, 0.8, 1)
    _obj("书林广场_园林化", bm, [plaza, hedge])
    paved = [main, semi] + cross
    # 路边两列桂花 + 草坪散植香樟
    rows = []
    for s in (-1, 1):
        for t in range(36, int(L) - 4, 9):
            if any(abs(t - c) < 3 for c in (46, 68, 90, 112)):
                continue
            rows.append(at(t, s * (W + 4.2)))
    tr1 = _plant(rows, ("osmanthus",), rng, "书林广场路边", scale=(0.8, 0.95))

    def ok(p):
        return _inside(p, rect) and all(_dist_poly(p, q) > 4.0 for q in paved) and all(
            (p[0] - a) ** 2 + (p[1] - b) ** 2 > 6 ** 2 for a, b in rows)

    pts = _poisson((3.2, 66.3, 62.8, 195.4), 13.0, rng, ok, existing=_existing_trees((3, 66, 62, 196)))
    tr2 = _plant(pts, ("camphor",), rng, "书林广场草坪")
    # 草坪上的灌木球（全景 1：草坪里成片的修剪灌木）
    sh_src = [o for o in bpy.data.objects if o.name.startswith("灌木") and o.parent is None and o.type == "MESH"]
    sp = _poisson((3.2, 66.3, 62.8, 195.4), 5.0, rng,
                  lambda p: ok(p) and all((p[0] - t.location.x) ** 2 + (p[1] - t.location.y) ** 2 > 4.5 ** 2 for t in tr2),
                  tries=3000)
    shrubs = []
    for i, (x, y) in enumerate(sp[:60]):
        src = rng.choice(sh_src)
        o = src.copy()
        o.name = f"灌木_书林广场_{i:03d}"
        o.location = (x, y, src.location.z)
        o.rotation_euler.z = rng.uniform(0, 2 * math.pi)
        (bpy.data.collections.get(TREE_COLL) or _coll()).objects.link(o)
        shrubs.append(o)
    tp = [(t.location.x, t.location.y) for t in tr1 + tr2 + shrubs]

    def blocked(p):
        return any((p[0] - a) ** 2 + (p[1] - b) ** 2 < 2.2 ** 2 for a, b in tp)

    ppl = _clear_people(blocked, (0, 70, 60, 198))
    sc["v4_plaza_shulin"] = 1
    return dict(paving_faces_removed=k, trees=len(tr1) + len(tr2), shrubs=len(shrubs), people_removed=ppl)


def apply(mode=None, steps=None):
    import os
    steps = steps or [k for k in os.environ.get("V4_PLAZAS_STEPS", ",".join(STEPS)).split(",") if k]
    st = {k: globals()[k]() for k in steps}
    print("plazas_v4:", st)
    bpy.context.scene["v4_plazas"] = str(st)
    return st

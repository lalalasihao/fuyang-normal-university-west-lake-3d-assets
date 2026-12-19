"""V4 第五轮：后半段新增地点的补建模和新镜头（2026-12-18）。作为 upgrade_v4.py 的第 10 步 newsites 应用。

依据：09 目录官方平面图（体育馆在西操场北、汉风楼在东北角、博雅东苑宿舍区在厚德大道东侧、南秀园是勤行路以南的中轴景观带）、
06 目录“一镜到底”实拍视频（02:30–02:46 体育馆东立面，01:42 博雅东苑一区 5 号楼）、腾讯卫星图（只用来核对位置和楼名，
影像本身不进模型）。

  gym      体育馆：原来是一个 133 × 66 × 19 m 的方盒子。照实拍视频重建东立面（正对体育馆广场）：
             · 两侧白色面砖塔体，内侧各一条竖向深色窗带；
             · 中部上方白墙、一排 5 个方窗、红色“体育馆”三字；下方两段蓝绿色玻璃幕墙，中间一道白色横向雨棚带；
             · 大屋顶：2.4 m 厚的银灰檐口，向东悬挑 12 m、两侧各 7 m，两端上翘；悬挑下面是网架（上下弦 + 斜腹杆），
               两端各 3 块采光板；
             · 门前 9 m 平台、三级台阶和 22 m 宽的石材广场（广场范围内的树、灌木移走）。
           侧面和背面保留原来的条窗立面材质 fac_gym（内景贴图照常生效）。
  dorms    博雅东苑一区 1–5 号楼（模型里的东楼1–东楼5）：立面材质从办公楼式的 fac_generic 换成宿舍立面 fac_dorm
           （与西侧博雅西苑一致）；照 2008 招生网照片和视频 01:42，南北立面各加两座凸出的楼梯间塔（高出屋面 2.6 m，
           竖向窄窗），首层入口加雨棚。
  cams     S13 / S20 / S21 / S22 四个雪景重复镜头改拍新地点（汉风楼 / 南秀园 / 博雅东苑 / 体育馆），只重设这四台相机的
           关键帧和焦距，时长、切点、天气时间线不变；航点写在 camera_v4.ADJUST。
"""
import math
import os

import bpy
import bmesh
from mathutils import Matrix, Vector

STEPS = ("gym", "dorms", "cams")
COLL = "V4_新地点补建模"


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


def _box(bm, a, b, mi=0):
    c = (Vector(a) + Vector(b)) / 2
    s = Vector(b) - Vector(a)
    r = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(c) @ Matrix.Diagonal((abs(s.x), abs(s.y), abs(s.z), 1.0)))
    for f in {f for v in r["verts"] for f in v.link_faces}:
        f.material_index = mi


def _bar(bm, p, q, r=0.08, mi=0):
    """p→q 的方管。"""
    p, q = Vector(p), Vector(q)
    d = q - p
    L = d.length
    if L < 1e-4:
        return
    rot = d.normalized().to_track_quat("Z", "Y").to_matrix().to_4x4()
    m = Matrix.Translation((p + q) / 2) @ rot @ Matrix.Diagonal((2 * r, 2 * r, L, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    for f in {f for v in res["verts"] for f in v.link_faces}:
        f.material_index = mi


def _mat(name):
    m = bpy.data.materials.get(name)
    if m is None:
        raise KeyError("缺少材质 " + name)
    return m


def _plain(name, hexcol, rough=0.5, metal=0.0, emit=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    h = hexcol.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    b.inputs["Base Color"].default_value = (*c, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*c, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


def _clear(x0, x1, y0, y1, prefixes=("树", "灌", "行人", "walker", "人_", "停放", "共享单车")):
    """移走矩形范围内的树、灌木、人、车（按对象原点）。"""
    n = 0
    for o in list(bpy.data.objects):
        if o.parent is not None or not o.name.startswith(prefixes):
            continue
        p = o.matrix_world.translation
        if x0 <= p.x <= x1 and y0 <= p.y <= y1:
            bpy.data.objects.remove(o, do_unlink=True)
            n += 1
    return n


def _text_mesh(name, text, size, font_path):
    cu = bpy.data.curves.new(name + "_cu", "FONT")
    cu.body = text
    cu.size = size
    cu.extrude = 0.06
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.font = bpy.data.fonts.load(font_path, check_existing=True)
    tmp = bpy.data.objects.new(name + "_tmp", cu)
    bpy.context.scene.collection.objects.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.curves.remove(cu)
    return me


# ---------------------------------------------------------------------------------------------- 体育馆
GYM = dict(x0=-163.0, xf=-38.0, y0=309.0, y1=367.0)


def gym():
    sc = bpy.context.scene
    old = bpy.data.objects.get("体育馆")
    if old is None or sc.get("v4_gym"):
        return "skip"
    x0, xf, y0, y1 = GYM["x0"], GYM["xf"], GYM["y0"], GYM["y1"]
    yc = (y0 + y1) / 2
    fac = _mat("fac_gym")
    panel = _mat("tile_w")
    glass = _mat("glass_big")
    dark = _mat("shadow_glass")
    steel = _mat("steel")
    alu = _mat("canopy_alu")
    roofm = _mat("v4_metal_roof")
    sky = _mat("canopy_translucent")
    rec = _mat("recess_dark")
    gran = _mat("granite_dark")
    plaza = _mat("plaza_granite")
    stone = _mat("stone_w")
    soffit = _plain("gym_soffit", "#8d9296", 0.55, 0.3)
    red = _plain("sign_gym_red", "#b0201b", 0.4, 0.0, 0.4)

    # 主体（侧面和背面保留原立面材质），前面往后退 6 m 给塔体和幕墙
    bm = bmesh.new()
    _box(bm, (x0, y0, 0), (xf - 6, y1, 25.6), 0)
    _box(bm, (x0 - 0.15, y0 - 0.15, 0), (xf - 5.9, y1 + 0.15, 0.6), 1)
    _obj("体育馆", bm, [fac, gran])

    # 东立面
    bm = bmesh.new()
    PW = 12.0                                  # 塔体宽
    yl, yr = y0 + PW, y1 - PW                  # 中部 y 范围
    for a, b in ((y0, yl), (yr, y1)):
        _box(bm, (xf - 6, a, 0), (xf + 0.5, b, 25.8), 0)
    _box(bm, (xf - 6, yl, 14.0), (xf - 1.5, yr, 25.0), 0)          # 中部上墙
    _box(bm, (xf - 6, yl, 7.0), (xf + 3.0, yr, 8.5), 0)            # 横向雨棚带（向外挑 3 m）
    _box(bm, (xf - 5.95, yl, 0.0), (xf - 5.0, yr, 14.0), 2)        # 幕墙后的室内暗面
    _box(bm, (xf - 6.5, y0 - 0.1, 0), (xf + 0.6, y1 + 0.1, 0.6), 4)  # 勒脚
    m_body = [panel, glass, rec, steel, gran, dark, red]
    # 塔体内侧竖向窗带（凹进 0.3 m）
    for ys in (yl - 2.2, yr + 1.2):
        _box(bm, (xf + 0.25, ys, 2.0), (xf + 0.55, ys + 1.0, 23.0), 5)
        for z in [2.0 + 3.5 * k for k in range(7)] + [23.0]:
            _box(bm, (xf + 0.5, ys - 0.05, z - 0.08), (xf + 0.6, ys + 1.05, z + 0.08), 3)
    # 上墙 5 个方窗
    for k in range(-2, 3):
        yy = (yl + yr) / 2 + k * 4.4
        _box(bm, (xf - 1.55, yy - 1.2, 17.0), (xf - 1.35, yy + 1.2, 19.4), 5)
        for (a, b) in (((yy - 1.32, 16.9), (yy + 1.32, 17.05)), ((yy - 1.32, 19.35), (yy + 1.32, 19.5)),
                       ((yy - 1.32, 16.9), (yy - 1.18, 19.5)), ((yy + 1.18, 16.9), (yy + 1.32, 19.5))):
            _box(bm, (xf - 1.5, a[0], a[1]), (xf - 1.3, b[0], b[1]), 3)
    # 两段玻璃幕墙 + 竖梃横梃
    ga, gb = yl + 2.0, yr - 2.0
    _box(bm, (xf - 3.05, ga, 8.5), (xf - 2.95, gb, 14.0), 1)
    _box(bm, (xf - 3.05, ga + 3.0, 0.6), (xf - 2.95, gb - 3.0, 7.0), 1)
    for (za, zb, aa, bb) in ((8.5, 14.0, ga, gb), (0.6, 7.0, ga + 3.0, gb - 3.0)):
        n = int(round((bb - aa) / 2.6))
        for i in range(n + 1):
            yy = aa + (bb - aa) * i / n
            _box(bm, (xf - 3.1, yy - 0.08, za), (xf - 2.75, yy + 0.08, zb), 3)
        for z in (za, (za + zb) / 2, zb):
            _box(bm, (xf - 3.1, aa, z - 0.07), (xf - 2.75, bb, z + 0.07), 3)
    # 侧墙补齐（幕墙两边到塔体）
    _box(bm, (xf - 6, yl, 0.0), (xf - 2.9, ga, 14.0), 0)
    _box(bm, (xf - 6, gb, 0.0), (xf - 2.9, yr, 14.0), 0)
    _box(bm, (xf - 6, ga, 0.0), (xf - 2.9, ga + 3.0, 8.5), 0)
    _box(bm, (xf - 6, gb - 3.0, 0.0), (xf - 2.9, gb, 8.5), 0)
    front = _obj("体育馆_东立面", bm, m_body)

    # 红字
    font = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
                        "14_V3写实增强版", "公共资源", "fonts", "wqy-zenhei.ttc")
    me = _text_mesh("体育馆_字", "体 育 馆", 1.9, font)
    me.materials.clear()
    me.materials.append(red)
    old_t = bpy.data.objects.get("体育馆_字")
    if old_t:
        bpy.data.objects.remove(old_t, do_unlink=True)
    t = bpy.data.objects.new("体育馆_字", me)
    _coll().objects.link(t)
    # 字面朝 +x：文字本地 XY 平面 → 世界 YZ 平面
    t.matrix_world = Matrix.Translation((xf - 1.45, (yl + yr) / 2, 21.6)) @ Matrix.Rotation(math.pi / 2, 4, "Z") @ Matrix.Rotation(math.pi / 2, 4, "X")

    # 大屋顶：网格板，两端上翘、前沿略抬
    rx0, rx1, ry0, ry1 = x0 - 5, xf + 12, y0 - 7, y1 + 7
    TH = 2.4

    def ztop(x, y):
        u = abs(y - yc) / ((ry1 - ry0) / 2)
        v = max(0.0, min(1.0, (x - (xf - 20)) / (rx1 - (xf - 20))))
        return 26.0 + 2.6 * u * u + 0.9 * v * v

    nx, ny = 72, 40
    xs = [rx0 + (rx1 - rx0) * i / nx for i in range(nx + 1)]
    ys = [ry0 + (ry1 - ry0) * j / ny for j in range(ny + 1)]
    bm = bmesh.new()
    T = [[bm.verts.new((x, y, ztop(x, y))) for y in ys] for x in xs]
    B = [[bm.verts.new((x, y, ztop(x, y) - TH)) for y in ys] for x in xs]
    for i in range(nx):
        for j in range(ny):
            f = bm.faces.new((T[i][j], T[i + 1][j], T[i + 1][j + 1], T[i][j + 1]))
            f.material_index = 0
            f = bm.faces.new((B[i][j], B[i][j + 1], B[i + 1][j + 1], B[i + 1][j]))
            f.material_index = 1
    rim = [(i, 0) for i in range(nx)] + [(nx, j) for j in range(ny)] + [(i, ny) for i in range(nx, 0, -1)] + [(0, j) for j in range(ny, 0, -1)]
    for k in range(len(rim)):
        (i, j), (i2, j2) = rim[k], rim[(k + 1) % len(rim)]
        f = bm.faces.new((T[i][j], B[i][j], B[i2][j2], T[i2][j2]))
        f.material_index = 2
    # 檐口上下两道浅色线脚
    roof = _obj("体育馆_屋顶", bm, [roofm, soffit, alu])

    # 网架：悬挑范围（东侧 x ≥ xf-6，南北两侧）；上弦贴屋底，下弦低 1.3 m，四角锥腹杆
    bm = bmesh.new()
    S = 3.0
    D = 1.3

    def zb(x, y):
        return ztop(x, y) - TH - 0.05

    def in_frame(x, y):
        return x >= xf - 6 or y <= y0 + 0.5 or y >= y1 - 0.5

    gx = [rx1 - 0.6 - S * k for k in range(int((rx1 - rx0) / S))]
    gy = [ry0 + 0.6 + S * k for k in range(int((ry1 - ry0 - 1.2) / S) + 1)]
    gx = [x for x in gx if x >= rx0 + 0.6]
    for x in gx:
        for y in gy:
            if not in_frame(x, y):
                continue
            p = (x, y, zb(x, y))
            if x - S >= gx[-1] and in_frame(x - S, y):
                _bar(bm, p, (x - S, y, zb(x - S, y)), 0.06)
            if y + S <= gy[-1] and in_frame(x, y + S):
                _bar(bm, p, (x, y + S, zb(x, y + S)), 0.06)
            # 下弦节点在四个上弦节点中心
            cx, cy = x - S / 2, y + S / 2
            if cy <= gy[-1] and cx >= gx[-1] and all(in_frame(a, b) for a in (x, x - S) for b in (y, y + S)):
                q = (cx, cy, zb(cx, cy) - D)
                for a in (x, x - S):
                    for b in (y, y + S):
                        _bar(bm, q, (a, b, zb(a, b)), 0.045)
                if cx - S >= gx[-1] + S / 2 - 1e-6 and all(in_frame(a, b) for a in (x - S, x - 2 * S) for b in (y, y + S)):
                    _bar(bm, q, (cx - S, cy, zb(cx - S, cy) - D), 0.06)
                if cy + S <= gy[-1] - S / 2 + 1e-6 and all(in_frame(a, b) for a in (x, x - S) for b in (y + S, y + 2 * S)):
                    _bar(bm, q, (cx, cy + S, zb(cx, cy + S) - D), 0.06)
    # 采光板：东侧悬挑两端各 3 块（贴在屋底下，屋面上对应位置一块玻璃）
    for side in (-1, 1):
        for k in range(3):
            ya = yc + side * (16.0 + k * 6.5)
            yb = ya + side * 5.0
            a, b = sorted((ya, yb))
            x_a, x_b = xf + 2.0, xf + 9.5
            zm = zb((x_a + x_b) / 2, (a + b) / 2)
            _box(bm, (x_a, a, zm - 0.04), (x_b, b, zm + 0.02), 1)
            zt = ztop((x_a + x_b) / 2, (a + b) / 2)
            _box(bm, (x_a, a, zt + 0.01), (x_b, b, zt + 0.08), 2)
    frame = _obj("体育馆_网架", bm, [steel, sky, glass])

    # 门前平台、台阶、广场
    bm = bmesh.new()
    _box(bm, (xf + 0.5, y0 + 6, 0), (xf + 9.0, y1 - 6, 0.45), 0)
    for k in range(3):
        _box(bm, (xf + 9.0 + 0.4 * k, y0 + 6 - 0.0, 0), (xf + 9.4 + 0.4 * k, y1 - 6, 0.45 - 0.15 * (k + 1) + 0.0001), 0)
    _box(bm, (xf + 0.5, y0 - 6, -0.05), (xf + 32.0, y1 + 5, 0.04), 1)
    pl = _obj("体育馆_门前广场", bm, [stone, plaza])
    cleared = _clear(xf + 0.3, xf + 32.5, y0 - 6.5, y1 + 5.5)
    sc["v4_gym"] = 1
    return dict(objects=5, cleared=cleared)


# ---------------------------------------------------------------------------------------------- 博雅东苑
def dorms():
    sc = bpy.context.scene
    if sc.get("v4_dorms"):
        return "skip"
    dorm = _mat("fac_dorm")
    panel = _mat("tile_w")
    dark = _mat("shadow_glass")
    alu = _mat("canopy_alu")
    roofm = _mat("roof")
    n = 0
    for i in range(1, 6):
        o = bpy.data.objects.get(f"东楼{i}")
        if o is None:
            continue
        for s in o.material_slots:
            if s.material and s.material.name == "fac_generic":
                s.material = dorm
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        x0, x1 = min(v.x for v in bb), max(v.x for v in bb)
        y0, y1 = min(v.y for v in bb), max(v.y for v in bb)
        h = max(v.z for v in bb)
        bm = bmesh.new()
        L = x1 - x0
        for yy, sgn in ((y0, -1), (y1, 1)):
            for fx in (0.3, 0.7):
                cx = x0 + L * fx
                a, b = (yy - 2.2, yy + 0.2) if sgn < 0 else (yy - 0.2, yy + 2.2)
                _box(bm, (cx - 2.1, a, 0), (cx + 2.1, b, h + 2.6), 0)
                yo = a - 0.02 if sgn < 0 else b + 0.02
                _box(bm, (cx - 0.45, min(yo, yo + sgn * 0.05), 1.2), (cx + 0.45, max(yo, yo + sgn * 0.05), h + 1.4), 1)
                _box(bm, (cx - 2.3, min(a, b) - 0.1, h + 2.6), (cx + 2.3, max(a, b) + 0.1, h + 2.85), 3)
            # 入口雨棚（立面中间）
            cx = (x0 + x1) / 2
            a, b = (yy - 2.6, yy) if sgn < 0 else (yy, yy + 2.6)
            _box(bm, (cx - 3.0, a, 3.3), (cx + 3.0, b, 3.55), 2)
        _obj(f"东楼{i}_楼梯间塔", bm, [panel, dark, alu, roofm])
        n += 1
    sc["v4_dorms"] = 1
    return n


# ---------------------------------------------------------------------------------------------- 新镜头
def cams():
    import camera_v4 as C
    sc = bpy.context.scene
    d, shots = C.load()
    by = {s["id"]: s for s in shots}
    done = []
    for sid in C.NEW_SITES:
        s = by[sid]
        cam = bpy.data.objects.get("V4_" + sid)
        if cam is None:
            raise KeyError("缺少相机 V4_" + sid)
        cam.animation_data_clear()
        cam.data.lens = s["lens_mm"]
        g = [s]
        ck, tk = C.group_keys(g, "camera_waypoints_m"), C.group_keys(g, "target_waypoints_m")
        at = C.arc_param(g, ck)
        prev = None
        for f in range(s["start_frame"], s["end_frame"] + 1):
            loc = at(f)
            tgt = C.hermite(tk, f)
            q = (tgt - loc).to_track_quat("-Z", "Y")
            if prev is not None and q.dot(prev) < 0:
                q.negate()
            prev = q
            cam.location = loc
            cam.rotation_quaternion = q
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_quaternion", frame=f)
        done.append(sid)
    sc["v4_shots"] = __import__("json").dumps([dict(id=s["id"], start=s["start_frame"], end=s["end_frame"],
                                                    adjust=s.get("adjust_reason", "")) for s in shots], ensure_ascii=False)
    return done


def apply(mode=None, steps=None):
    steps = steps or [k for k in os.environ.get("V4_NEWSITES_STEPS", ",".join(STEPS)).split(",") if k]
    st = {}
    for k in steps:
        st[k] = globals()[k]()
    # 只给这一步新建的网架底板材质接积雪（用到的其余材质原本就有积雪）。不能调 weather_v4.apply_materials()：
    # 人物衣服、国旗、条幅等材质是有意不接积雪的，它会把这些也一并加上。
    import weather_v4
    m = bpy.data.materials.get("gym_soffit")
    if m is not None and not m.get("v4_snow"):
        weather_v4.cover(m, "roof", "snow_soft")
    print("newsites_v4:", st)
    bpy.context.scene["v4_newsites"] = str(st)
    return st

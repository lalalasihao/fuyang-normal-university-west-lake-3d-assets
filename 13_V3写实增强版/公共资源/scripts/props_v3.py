"""V3 校园附属设施与人车：
  · 广场铺装纹样：浅灰花岗岩方砖 + 红褐色分隔带（02_079 / 02_119 航拍），圆形广场同心圆铺装（02_128 雪景航拍）
  · 南门前城市道路的黄色网格禁停标线（02_003 / 02_113 航拍）
  · 城市道路行驶车辆（沿车道路径匀速行驶，双向）、校内道路少量低速车辆和路边停车
  · 共享单车停放点、骑行者、行人（静止人群和沿人行道行走的人）、广场座椅
人车只是“生活气息”的示意，数量、位置不是实测；雪天版行人穿深色冬装，停放车辆车顶积雪由 snow_v3 处理。
"""
import math
import random

import bpy
from shapely.geometry import LineString, Point
from shapely.prepared import prep

import build_campus as bc
import realism as R
import xihu_px as X

m, S = X.m, X.S
rng = random.Random(11)
FPS, F0, F1 = 30, 1, 1620


# ------------------------------------------------------------------ paving patterns
def plaza_material():
    """Light granite 0.6 m tiles, every 9.6 m a 1.2 m red-brown band in both directions."""
    def make():
        b = R.NB("plaza_v3")
        P = b.xyz(b.node("ShaderNodeTexCoord").outputs["Object"])
        fx = b.math("FRACT", b.math("DIVIDE", P[0], 0.6))
        fy = b.math("FRACT", b.math("DIVIDE", P[1], 0.6))
        joint = b.math("MULTIPLY", b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fx, 0.5)), 0.485),
                       b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fy, 0.5)), 0.485))
        bx = b.math("LESS_THAN", b.math("FRACT", b.math("DIVIDE", P[0], 9.6)), 0.125)
        by = b.math("LESS_THAN", b.math("FRACT", b.math("DIVIDE", P[1], 9.6)), 0.125)
        band = b.math("MAXIMUM", bx, by)
        cid = b.combine(b.math("FLOOR", b.math("DIVIDE", P[0], 0.6)), b.math("FLOOR", b.math("DIVIDE", P[1], 0.6)))
        wn = b.node("ShaderNodeTexWhiteNoise", noise_dimensions="2D")
        b.link(cid, wn.inputs["Vector"])
        light = b.mix(wn.outputs["Value"], R.rgba("#b9b5ab"), R.rgba("#cdc9bf"))
        red = b.mix(wn.outputs["Value"], R.rgba("#8b5a49"), R.rgba("#9d6a56"))
        col = b.mix(band, light, red)
        stain = b.noise(b.coords(), 0.06, 5, 0.6)
        col = b.mix(b.math("MULTIPLY", b.math("SUBTRACT", stain, 0.5), 0.6, clamp=True), col, R.rgba("#7d776d"))
        col = b.mix(joint, R.rgba("#7a756c"), col)
        b.link(col, b.bsdf.inputs["Base Color"])
        b.link(b.mixf(joint, 0.9, 0.62), b.bsdf.inputs["Roughness"])
        b.link(b.bump(joint, 0.3, 0.01), b.bsdf.inputs["Normal"])
        return b.m
    return R.cached(("plaza_v3",), make)


def ring_material():
    """Concentric rings 1.5 m wide alternating grey / warm brown, radial joints every ~0.9 m (object space)."""
    def make():
        b = R.NB("plaza_ring_v3")
        P = b.xyz(b.node("ShaderNodeTexCoord").outputs["Object"])
        r = b.math("SQRT", b.math("ADD", b.math("MULTIPLY", P[0], P[0]), b.math("MULTIPLY", P[1], P[1])))
        ring = b.math("FLOOR", b.math("DIVIDE", r, 1.5))
        alt = b.math("FLOORED_MODULO", ring, 2.0)
        fr = b.math("FRACT", b.math("DIVIDE", r, 1.5))
        ang = b.math("ARCTAN2", P[1], P[0])
        seg = b.math("FRACT", b.math("DIVIDE", b.math("MULTIPLY", ang, r), 0.9))
        joint = b.math("MULTIPLY", b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fr, 0.5)), 0.48),
                       b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", seg, 0.5)), 0.47))
        col = b.mix(alt, R.rgba("#c4c0b6"), R.rgba("#8f6c58"))
        col = b.mix(joint, R.rgba("#6f6a62"), col)
        b.link(col, b.bsdf.inputs["Base Color"])
        b.link(b.bump(joint, 0.3, 0.01), b.bsdf.inputs["Normal"])
        b.bsdf.inputs["Roughness"].default_value = 0.65
        return b.m
    return R.cached(("plaza_ring_v3",), make)


def paving(C):
    ob = bpy.data.objects.get("广场")
    if ob:
        ob.data.materials.clear()
        ob.data.materials.append(plaza_material())
    # concentric-ring plazas: replace the V2 ring + centre with a full ring-patterned disc
    for name in ("圆形铺装", "圆心铺装"):
        for o in [o for o in bpy.data.objects if o.name.startswith(name)]:
            bpy.data.objects.remove(o, do_unlink=True)
    for c, rad in X.CIRCLES:
        cx, cy = m(*c)
        g = Point(0, 0).buffer(rad * S, quad_segs=48)
        o = bc.geom_to_mesh(g, 0.1, "同心圆铺装", ring_material(), C)
        o.location = (cx, cy, 0)


def yellow_grid(C, center, size=(26, 14), rot=-8):
    """Yellow hatched no-stopping box on the city road in front of the south gate."""
    from shapely import affinity
    from shapely.geometry import box as sbox
    from shapely.ops import unary_union
    w, h = size
    cx, cy = center
    frame = sbox(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
    lines = [frame.exterior.buffer(0.15)]
    for k in range(-30, 31, 3):
        lines.append(LineString([(cx + k - h, cy - h / 2 - 1), (cx + k + h, cy + h / 2 + 1)]).buffer(0.1))
        lines.append(LineString([(cx + k + h, cy - h / 2 - 1), (cx + k - h, cy + h / 2 + 1)]).buffer(0.1))
    g = unary_union(lines).intersection(frame)
    g = affinity.rotate(g, rot, origin=(cx, cy))
    bc.geom_to_mesh(g, 0.085, "黄色网格线", R.plain("marking_yellow_grid", "#d8b234", 0.6), C)


# ------------------------------------------------------------------ meshes
def _box(v, f, x0, y0, z0, x1, y1, z1, mi, mats):
    b = len(v)
    v += [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        f.append([b + i for i in q])
        mats.append(mi)


def _prism_x(v, f, prof, y0, y1, mi, mats):
    """Extrude an x–z profile along y (car bodies)."""
    b = len(v)
    n = len(prof)
    v += [(x, y0, z) for x, z in prof] + [(x, y1, z) for x, z in prof]
    for i in range(n):
        j = (i + 1) % n
        f.append([b + i, b + j, b + n + j, b + n + i])
        mats.append(mi)
    f.append([b + i for i in range(n)][::-1])
    mats.append(mi)
    f.append([b + n + i for i in range(n)])
    mats.append(mi)


def _wheel(v, f, x, y, r, w, mi, mats, seg=10):
    b = len(v)
    for s in (y - w / 2, y + w / 2):
        for k in range(seg):
            a = 2 * math.pi * k / seg
            v.append((x + r * math.cos(a), s, r + r * math.sin(a)))
    for k in range(seg):
        j = (k + 1) % seg
        f.append([b + k, b + j, b + seg + j, b + seg + k])
        mats.append(mi)
    f.append([b + k for k in range(seg)][::-1])
    mats.append(mi)
    f.append([b + seg + k for k in range(seg)])
    mats.append(mi)


def car_materials():
    def paint():
        b = R.NB("car_paint")
        at = b.node("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="paint")
        b.link(at.outputs["Color"], b.bsdf.inputs["Base Color"])
        b.bsdf.inputs["Roughness"].default_value = 0.22
        b.bsdf.inputs["Metallic"].default_value = 0.35
        b.bsdf.inputs["Coat Weight"].default_value = 0.8
        return b.m
    return [R.cached(("car_paint",), paint), R.plain("car_window", "#151a1f", 0.08, noise=0.02),
            R.plain("car_tyre", "#1b1b1b", 0.8, noise=0.02), R.plain("car_trim", "#2a2c2e", 0.5),
            R.emissive("car_light", "#ffd9a8", 0.6)]


def car_mesh(kind):
    """Low-poly car (x forward, y left, z up). kind: sedan / suv / hatch / van / bus."""
    dims = dict(sedan=(4.7, 1.82, 1.45), suv=(4.7, 1.9, 1.72), hatch=(4.1, 1.75, 1.5), van=(5.2, 1.95, 2.1),
                bus=(11.5, 2.5, 3.1))[kind]
    L, W, H = dims
    v, f, mats = [], [], []
    hw = W / 2
    cl = 0.32
    if kind == "bus":
        _box(v, f, -L / 2, -hw, cl, L / 2, hw, H, 0, mats)
        _box(v, f, -L / 2 + 0.3, -hw - 0.01, 1.3, L / 2 - 0.2, hw + 0.01, 2.6, 1, mats)
        _box(v, f, L / 2 - 0.01, -hw + 0.1, 1.0, L / 2 + 0.01, hw - 0.1, 2.7, 1, mats)
    else:
        belt = cl + (H - cl) * (0.5 if kind != "van" else 0.45)
        body = [(-L / 2, cl), (L / 2, cl), (L / 2, belt - 0.12), (L / 2 - 0.25, belt), (-L / 2 + 0.15, belt),
                (-L / 2, belt - 0.1)]
        _prism_x(v, f, body, -hw, hw, 0, mats)
        if kind == "sedan":
            cab = [(-L / 2 + 0.55, belt), (L / 2 - 1.25, belt), (L / 2 - 2.0, H), (-L / 2 + 1.25, H)]
        elif kind == "hatch":
            cab = [(-L / 2 + 0.2, belt), (L / 2 - 1.1, belt), (L / 2 - 1.8, H), (-L / 2 + 0.35, H)]
        elif kind == "suv":
            cab = [(-L / 2 + 0.2, belt), (L / 2 - 1.15, belt), (L / 2 - 1.75, H), (-L / 2 + 0.3, H)]
        else:
            cab = [(-L / 2 + 0.05, belt), (L / 2 - 0.3, belt), (L / 2 - 0.9, H), (-L / 2 + 0.05, H)]
        _prism_x(v, f, cab, -hw + 0.08, hw - 0.08, 1, mats)
        # roof panel in paint colour, slightly above the glass
        rx0, rx1 = cab[3][0] + 0.1, cab[2][0] - 0.1
        _box(v, f, rx0, -hw + 0.12, H - 0.02, rx1, hw - 0.12, H + 0.03, 0, mats)
        _box(v, f, L / 2 - 0.02, -hw + 0.15, belt - 0.3, L / 2 + 0.02, -hw + 0.45, belt - 0.15, 4, mats)
        _box(v, f, L / 2 - 0.02, hw - 0.45, belt - 0.3, L / 2 + 0.02, hw - 0.15, belt - 0.15, 4, mats)
        _box(v, f, -L / 2 - 0.03, -hw, cl, -L / 2 + 0.02, hw, cl + 0.25, 3, mats)
    r = 0.34 if kind != "bus" else 0.5
    for x in ((-L / 2 + 0.85, L / 2 - 0.85) if kind != "bus" else (-L / 2 + 2.4, L / 2 - 2.2)):
        for y in (-hw + 0.12, hw - 0.12):
            _wheel(v, f, x, y, r, 0.24, 2, mats)
    me = bpy.data.meshes.new("车_" + kind)
    me.from_pydata(v, [], f)
    for mt in car_materials():
        me.materials.append(mt)
    me.polygons.foreach_set("material_index", mats)
    # V3: round every edge (body, cabin, wheels) so the cars stop reading as boxes; done once per prototype mesh
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.07 if kind != "bus" else 0.12, segments=3,
                    affect="EDGES", profile=0.6, clamp_overlap=True)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def person_mesh(seed):
    rr = random.Random(seed)
    v, f, mats = [], [], []
    h = rr.uniform(1.6, 1.82)
    s = h / 1.75
    lw = 0.13 * s
    stance = rr.uniform(-0.12, 0.12)
    _box(v, f, -0.05 + stance, -0.17 * s, 0, 0.07 + stance, -0.17 * s + lw, 0.86 * s, 1, mats)     # legs
    _box(v, f, -0.05 - stance, 0.04 * s, 0, 0.07 - stance, 0.04 * s + lw, 0.86 * s, 1, mats)
    _box(v, f, -0.12 * s, -0.21 * s, 0.84 * s, 0.11 * s, 0.21 * s, 1.44 * s, 0, mats)          # torso
    _box(v, f, -0.05, -0.29 * s, 0.86 * s, 0.06, -0.21 * s, 1.40 * s, 0, mats)                 # arms
    _box(v, f, -0.05, 0.21 * s, 0.86 * s, 0.06, 0.29 * s, 1.40 * s, 0, mats)
    _box(v, f, -0.09 * s, -0.08 * s, 1.47 * s, 0.09 * s, 0.08 * s, 1.72 * s, 2, mats)          # head
    _box(v, f, -0.1 * s, -0.09 * s, 1.62 * s, 0.07 * s, 0.09 * s, 1.75 * s, 3, mats)           # hair
    me = bpy.data.meshes.new("行人_%d" % seed)
    me.from_pydata(v, [], f)
    for mt in person_materials():
        me.materials.append(mt)
    me.polygons.foreach_set("material_index", mats)
    return me


def person_materials():
    def attr_mat(name, attr):
        def mk():
            b = R.NB(name)
            at = b.node("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name=attr)
            b.link(at.outputs["Color"], b.bsdf.inputs["Base Color"])
            b.bsdf.inputs["Roughness"].default_value = 0.85
            return b.m
        return R.cached((name,), mk)
    return [attr_mat("cloth_top", "top"), attr_mat("cloth_low", "low"), R.plain("skin", "#c99a7c", 0.6),
            R.plain("hair", "#1d1a18", 0.7)]


def bike_mesh(color):
    v, f, mats = [], [], []
    for x in (-0.55, 0.55):
        b = len(v)
        seg = 10
        for k in range(seg):
            a = 2 * math.pi * k / seg
            for rr_ in (0.33, 0.30):
                v.append((x + rr_ * math.cos(a), 0, 0.33 + rr_ * math.sin(a)))
        for k in range(seg):
            j = (k + 1) % seg
            f.append([b + 2 * k, b + 2 * j, b + 2 * j + 1, b + 2 * k + 1])
            mats.append(1)
    _box(v, f, -0.5, -0.025, 0.32, 0.45, 0.025, 0.36, 0, mats)      # down tube
    _box(v, f, -0.1, -0.025, 0.36, -0.05, 0.025, 0.78, 0, mats)     # seat tube
    _box(v, f, -0.2, -0.08, 0.78, 0.05, 0.08, 0.82, 1, mats)        # saddle
    _box(v, f, 0.42, -0.025, 0.33, 0.47, 0.025, 0.95, 0, mats)      # fork / stem
    _box(v, f, 0.40, -0.28, 0.93, 0.48, 0.28, 0.97, 1, mats)        # bar
    _box(v, f, 0.48, -0.15, 0.72, 0.78, 0.15, 0.85, 0, mats)        # basket
    me = bpy.data.meshes.new("单车")
    me.from_pydata(v, [], f)
    me.materials.append(R.plain("bike_" + color[1:], color, 0.45))
    me.materials.append(R.plain("bike_black", "#222222", 0.6))
    me.polygons.foreach_set("material_index", mats)
    return me


def bench_mesh():
    v, f, mats = [], [], []
    _box(v, f, -0.9, -0.22, 0.42, 0.9, 0.22, 0.47, 0, mats)
    _box(v, f, -0.9, 0.18, 0.47, 0.9, 0.24, 0.85, 0, mats)
    for x in (-0.75, 0.7):
        _box(v, f, x, -0.2, 0, x + 0.06, 0.2, 0.42, 1, mats)
    me = bpy.data.meshes.new("座椅")
    me.from_pydata(v, [], f)
    me.materials.append(R.plain("bench_wood", "#8a6243", 0.7))
    me.materials.append(R.metal("bench_iron", "#3b3e40", 0.5, 0.7))
    me.polygons.foreach_set("material_index", mats)
    return me


# ------------------------------------------------------------------ placement helpers
PAINT = ["#f1f1ef", "#f1f1ef", "#e9e9e6", "#b9bcbf", "#9da1a5", "#1c1e20", "#2a2d31", "#4d5156", "#7b1f23",
         "#2b4466", "#8a8e8f", "#c7c2b5"]
SUMMER_TOP = ["#f2f2ef", "#e8e4da", "#1f2a3a", "#3c4f74", "#b8433f", "#e7c75a", "#7aa0c4", "#2d2d2d", "#d77f9c",
              "#6f8f5c"]
WINTER_TOP = ["#1d1f22", "#2c2f35", "#3b3a3a", "#5a4234", "#22344f", "#7b2328", "#c9c4ba", "#514f4a", "#2e3b2c"]
LOW = ["#23262b", "#2f3d57", "#3a3a3a", "#5b5d63", "#1c1c1c", "#c8c2b4"]


def _obj(C, name, me, loc, yaw, props=None):
    ob = bpy.data.objects.new(name, me)
    C.objects.link(ob)
    ob.location = loc
    ob.rotation_euler.z = yaw
    for k, val in (props or {}).items():
        ob[k] = val
    return ob


def lane_curve(C, line, name):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("POLY")
    pts = list(line.coords)
    sp.points.add(len(pts) - 1)
    for p, (x, y) in zip(sp.points, pts):
        p.co = (x, y, 0.08, 1)
    cu.path_duration = F1
    cu.use_path = True
    ob = bpy.data.objects.new(name, cu)
    C.objects.link(ob)
    ob.hide_render = True
    return ob


def drive(C, car, path, length, f0, speed):
    """Car follows the lane curve at constant speed for the whole shot (linear offset keys)."""
    con = car.constraints.new("FOLLOW_PATH")
    con.target = path
    con.use_curve_follow = True
    con.use_fixed_location = True
    con.forward_axis = "FORWARD_X"
    con.up_axis = "UP_Z"
    df = speed * (F1 - F0) / FPS / length
    con.offset_factor = max(0.0, f0)
    con.keyframe_insert("offset_factor", frame=F0)
    con.offset_factor = min(1.0, max(0.0, f0 + df))
    con.keyframe_insert("offset_factor", frame=F1)
    _linear(car)
    if f0 < 0 or f0 + df > 1:      # hide while waiting off the ends of the lane
        t_in = F0 + (-f0) / df * (F1 - F0) if f0 < 0 else F0
        t_out = F0 + (1 - f0) / df * (F1 - F0) if f0 + df > 1 else F1 + 1
        for fr, hid in ((F0, f0 < 0), (int(t_in), False), (int(t_out), True)):
            if F0 <= fr <= F1:
                car.hide_render = hid
                car.keyframe_insert("hide_render", frame=fr)
                car.hide_viewport = hid
                car.keyframe_insert("hide_viewport", frame=fr)


def _linear(ob):
    ad = ob.animation_data
    if ad and ad.action:
        try:
            fcs = ad.action.fcurves
        except AttributeError:
            fcs = [fc for layer in ad.action.layers for strip in layer.strips
                   for bag in strip.channelbags for fc in bag.fcurves]
        for fc in fcs:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def traffic(C, surf, snow=False):
    cars = {k: car_mesh(k) for k in ("sedan", "suv", "hatch", "van", "bus")}
    kinds = ["sedan"] * 6 + ["suv"] * 3 + ["hatch"] * 2 + ["van"]
    n_move = n_park = 0
    for ri, (line, w) in enumerate(surf["roads"][:3]):
        for off in (-4.4, -8.4, 4.4, 8.4):
            ln = line.offset_curve(off)
            if off > 0:        # left of the drawing direction: traffic runs the other way
                ln = LineString(list(ln.coords)[::-1])
            L = ln.length
            path = lane_curve(C, ln, "车道_%d_%s" % (ri, off))
            speed = rng.uniform(8, 12) if abs(off) < 6 else rng.uniform(6, 9)
            d = rng.uniform(0, 30)
            df = speed * (F1 - F0) / FPS / L
            while d < L * (1 + df):
                k = rng.choice(kinds) if rng.random() > 0.03 else "bus"
                car = _obj(C, "行驶车辆", cars[k], (0, 0, 0), 0, {"paint": R.srgb(rng.choice(PAINT))[:3]})
                drive(C, car, path, L, d / L - df, speed)
                n_move += 1
                d += rng.uniform(28, 90)
    # parked cars along campus roads (both kerbs, in short runs)
    for line, w in surf["roads"][3:]:
        if w < 7:
            continue
        for side in (1, -1):
            ln = line.offset_curve(side * (w / 2 - 1.2))
            t = rng.uniform(5, 40)
            while t < ln.length - 6:
                if rng.random() < 0.35:
                    for k in range(rng.randint(2, 7)):
                        if t > ln.length - 6:
                            break
                        p = ln.interpolate(t)
                        q = ln.interpolate(min(ln.length, t + 1))
                        yaw = math.atan2(q.y - p.y, q.x - p.x)
                        car = _obj(C, "停放车辆", cars[rng.choice(kinds)], (p.x, p.y, 0.07), yaw,
                                   {"paint": R.srgb(rng.choice(PAINT))[:3]})
                        car["parked"] = 1
                        n_park += 1
                        t += rng.uniform(5.6, 6.4)
                t += rng.uniform(25, 70)
    # a few slow cars inside the campus
    for li, (line, w) in enumerate(surf["roads"][3:]):
        if w < 7 or rng.random() < 0.5:
            continue
        ln = line.offset_curve(-w / 4)
        path = lane_curve(C, ln, "校内车道_%d" % li)
        car = _obj(C, "校内行驶车辆", cars[rng.choice(kinds)], (0, 0, 0), 0, {"paint": R.srgb(rng.choice(PAINT))[:3]})
        drive(C, car, path, ln.length, rng.uniform(0, 0.4), 5.5)
        n_move += 1
    print("cars moving", n_move, "parked", n_park)


def people(C, surf, prints, snow=False):
    tops = WINTER_TOP if snow else SUMMER_TOP
    protos = [person_mesh(i) for i in range(8)]
    free = prep(surf["plazas"].union(surf["walk"].difference(surf["road_geom"])))
    from shapely.ops import unary_union
    blocked = prep(unary_union([p.buffer(1.0) for p in prints]))
    n = 0

    def put(x, y, yaw):
        nonlocal n
        ob = _obj(C, "行人", rng.choice(protos), (x, y, 0.1), yaw,
                  {"top": R.srgb(rng.choice(tops))[:3], "low": R.srgb(rng.choice(LOW))[:3]})
        s = rng.uniform(0.94, 1.06)
        ob.scale = (s, s, s)
        n += 1
        return ob

    # groups on the plazas
    x0, y0, x1, y1 = surf["plazas"].bounds
    for _ in range(140 if not snow else 70):
        for _t in range(30):
            gx, gy = rng.uniform(x0, x1), rng.uniform(y0, y1)
            if free.contains(Point(gx, gy)) and not blocked.contains(Point(gx, gy)):
                break
        else:
            continue
        for k in range(rng.choice([1, 1, 2, 2, 3, 4])):
            x, y = gx + rng.uniform(-1.6, 1.6), gy + rng.uniform(-1.6, 1.6)
            if free.contains(Point(x, y)):
                put(x, y, rng.uniform(0, 6.28))
    # walkers along campus sidewalks (1.2–1.5 m/s for the whole shot)
    for line, w in surf["roads"][3:]:
        for side in (1, -1):
            ln = line.offset_curve(side * (w / 2 + 1.0))
            t = rng.uniform(0, 30)
            while t < ln.length:
                if rng.random() < (0.45 if not snow else 0.25):
                    sp = rng.uniform(1.2, 1.5) * rng.choice([1, -1])
                    p = ln.interpolate(t)
                    q = ln.interpolate(min(ln.length, t + 1))
                    yaw = math.atan2(q.y - p.y, q.x - p.x) + (0 if sp > 0 else math.pi)
                    ob = put(p.x + rng.uniform(-0.6, 0.6), p.y + rng.uniform(-0.6, 0.6), yaw)
                    dist = sp * (F1 - F0) / FPS
                    ob.keyframe_insert("location", frame=F0)
                    ob.location.x += math.cos(yaw) * abs(dist)
                    ob.location.y += math.sin(yaw) * abs(dist)
                    ob.keyframe_insert("location", frame=F1)
                    _linear(ob)
                t += rng.uniform(14, 40)
    print("people", n)


def bikes(C, surf, prints, snow=False):
    meshes = [bike_mesh(c) for c in ("#e7c321", "#2f7fd0", "#e7c321", "#2f7fd0", "#f07d1a", "#5b8f4d")]
    n = 0
    # shared-bike rows along campus roads (near buildings), 1.0 m pitch, at an angle to the kerb
    for line, w in surf["roads"][3:]:
        for side in (1, -1):
            ln = line.offset_curve(side * (w / 2 + 2.2))
            t = rng.uniform(10, 60)
            while t < ln.length - 10:
                if rng.random() < 0.3:
                    me_set = [rng.choice(meshes)] * 3 + [rng.choice(meshes)]
                    for k in range(rng.randint(5, 18)):
                        p = ln.interpolate(min(ln.length, t + k * 0.75))
                        q = ln.interpolate(min(ln.length, t + k * 0.75 + 1))
                        yaw = math.atan2(q.y - p.y, q.x - p.x) + math.radians(70) * side
                        _obj(C, "共享单车", rng.choice(me_set), (p.x, p.y, 0.06), yaw)
                        n += 1
                t += rng.uniform(60, 160)
    # cyclists
    riders = [person_mesh(100 + i) for i in range(3)]
    tops = WINTER_TOP if snow else SUMMER_TOP
    for line, w in surf["roads"][3:]:
        if rng.random() < (0.5 if not snow else 0.8):
            continue
        ln = line.offset_curve(-(w / 2 - 0.8))
        t = rng.uniform(0, ln.length * 0.6)
        p = ln.interpolate(t)
        q = ln.interpolate(min(ln.length, t + 1))
        yaw = math.atan2(q.y - p.y, q.x - p.x)
        b = _obj(C, "骑行单车", rng.choice(meshes), (p.x, p.y, 0.07), yaw)
        r = _obj(C, "骑行者", rng.choice(riders), (-0.12, 0, 0.42), 0,
                 {"top": R.srgb(rng.choice(tops))[:3], "low": R.srgb(rng.choice(LOW))[:3]})
        r.parent = b
        r.scale = (0.85, 0.85, 0.78)
        b.keyframe_insert("location", frame=F0)
        dist = min(4.0 * (F1 - F0) / FPS, ln.length - t - 2)
        b.location.x += math.cos(yaw) * dist
        b.location.y += math.sin(yaw) * dist
        b.keyframe_insert("location", frame=F1)
        _linear(b)
        n += 1
    print("bikes", n)


def benches(C, surf):
    me = bench_mesh()
    ax = LineString([m(*p) for p in [(1374, 1522), (1352, 1645), (1328, 1795)]])
    n = 0
    for side in (9.0, -9.0):
        ln = ax.offset_curve(side)
        t = 6
        while t < ln.length:
            p = ln.interpolate(t)
            q = ln.interpolate(min(ln.length, t + 1))
            yaw = math.atan2(q.y - p.y, q.x - p.x) + (math.pi / 2 if side > 0 else -math.pi / 2)
            _obj(C, "座椅", me, (p.x, p.y, 0.09), yaw)
            n += 1
            t += 14
    print("benches", n)


def add_all(C, surf, prints, snow=False):
    paving(C)
    sg = m(*X.SOUTH_GATE)
    yellow_grid(C, (sg[0] - 4.0, sg[1] - 35.0))
    traffic(C, surf, snow)
    people(C, surf, prints, snow)
    bikes(C, surf, prints, snow)
    benches(C, surf)

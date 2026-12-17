"""V4 动态天气：同一场景、同一套几何，由一组全局天气属性逐帧驱动（不是两段视频交叉淡化）。

全局属性（挂在场景上，按 15_V4宣传片制作执行包/03_天气与积雪关键帧.csv 线性插值打关键帧）：
  w_cloud  云量          w_overcast  晴/阴 HDRI 混合     w_sun   太阳强度倍数
  w_snow   降雪强度      w_roof / w_grass / w_shrub / w_paving / w_road  各类表面积雪覆盖率
  w_wet    路面湿润      w_wind      风（雪花漂移）       w_mist  雾 / 空气透视
材质用 Attribute 节点（View Layer 类型）读这些属性；灯光、世界、合成和雪花用单属性驱动器读取。

积雪：
  · 只积在朝上的面上（法线 Z 映射 0.45→0.8），墙面、玻璃不变白；窗台、檐口、栏杆顶会有
  · 覆盖率用“阈值遮罩”而不是线性叠白：世界坐标下固定种子的分形噪声 n，雪 = clamp((t − n)/w)，
    t 随覆盖率单调增加，所以积雪只增不减、从零星到连片，位置每帧固定、不闪
  · 初期先出现细碎的薄雪（高频噪声、半透明），再连成片
  · 雪的表面用 13 目录的真实雪贴图：屋面/草地 松软积雪 snow_02，铺装/台阶 新雪与足迹 snow_01，
    道路 积雪沥青 asphalt_snow，车辙 车辙泥雪 snow_05
  · 道路：校内外道路按 road_cover 覆盖（终值 0.23，大部分是湿黑路面），路缘雪泥带、车辙和人行道上踩出的小路是
    单独的贴地网格，透明度随覆盖率变化
  · 湿路面：road_wetness 让沥青、铺装变暗、变光滑（反光）
  · 水面不结冰，只随阴天变暗
  · 雪花：近 / 中 / 远三层，世界坐标中下落（随风漂移、轻微摆动），粒子场以相机为中心循环包裹，
    视差正确、不随镜头平移；种子固定，数量随 w_snow 变化，w_snow=0 时完全没有雪花
"""
import csv
import math
import os

import bpy

import pbr_v4 as P

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CSV = os.path.join(REPO, "15_V4宣传片制作执行包", "03_天气与积雪关键帧.csv")
KEYS = ["cloud", "overcast_mix", "sun_multiplier", "snow_intensity", "roof_cover", "grass_cover", "shrub_cover",
        "paving_cover", "road_cover", "road_wetness", "wind", "mist"]
PROP = dict(cloud="w_cloud", overcast_mix="w_overcast", sun_multiplier="w_sun", snow_intensity="w_snow",
            roof_cover="w_roof", grass_cover="w_grass", shrub_cover="w_shrub", paving_cover="w_paving",
            road_cover="w_road", road_wetness="w_wet", wind="w_wind", mist="w_mist")

SKIP = ("leaf", "twig", "flake", "glass", "window", "car_window", "car_light", "cloth", "skin", "hair", "sign",
        "banner", "north_sign", "south_ink", "lamp_head", "emit", "snow_", "v4_flake", "street_lamp_01_glass",
        "street_lamp_01_bulb", "shadow_glass", "rail_glass", "recess_dark", "slot_shadow", "flag")
CATEGORY = [   # (prefix, category, snow texture)
    ("asphalt", "road", "snow_asphalt"), ("marking", "road", "snow_asphalt"), ("line_", "road", "snow_asphalt"),
    ("sidewalk", "paving", "snow_fresh"), ("plaza", "paving", "snow_fresh"), ("axis_paving", "paving", "snow_fresh"),
    ("granite", "paving", "snow_soft"), ("pool_edge", "paving", "snow_soft"), ("pool_stone", "paving", "snow_soft"),
    ("court", "paving", "snow_soft"), ("bridge_rubber", "paving", "snow_soft"), ("track", "paving", "snow_soft"),
    ("apron", "paving", "snow_soft"), ("stone_", "paving", "snow_soft"),
    ("grass", "grass", "snow_soft"), ("turf", "grass", "snow_soft"), ("sat", "grass", "snow_soft"),
    ("green_roof", "grass", "snow_soft"), ("roof_blue", "roof", "snow_soft"),
    ("hedge", "shrub", "snow_soft"),
]
THIN_SNOW = ("track", "court", "bridge_rubber", "apron")
COVER_PROP = dict(road="w_road", paving="w_paving", grass="w_grass", roof="w_roof", shrub="w_shrub")


def rows():
    with open(CSV, encoding="utf-8-sig") as f:
        return [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]


def keyframe(scene, static_row=None):
    """把 CSV 打成线性关键帧（static_row 给定时只设常量：晴天版 / 雪天版）。另外积分风速得到 w_wind_int（雪花漂移距离）。"""
    R = rows()
    for k in KEYS:
        p = PROP[k]
        if static_row is not None:
            scene[p] = static_row[k]
            continue
        for r in R:
            scene[p] = r[k]
            scene.keyframe_insert(f'["{p}"]', frame=int(r["frame"]))
    # 风的积分（米）：每秒一个关键帧，雪花水平漂移 = w_wind_int × 4 m/s
    if static_row is not None:
        scene["w_wind_int"] = 0.0
        scene["w_time"] = 0.0
    else:
        acc = 0.0
        fps = scene.render.fps
        last = 1
        for f in range(1, 3601, 15):
            w = value_at(R, "wind", f)
            acc += w * (f - last) / fps
            last = f
            scene["w_wind_int"] = acc
            scene.keyframe_insert('["w_wind_int"]', frame=f)
    if scene.animation_data and scene.animation_data.action:
        _linear(scene.animation_data.action)


def _linear(action):
    curves = []
    try:
        curves = list(action.fcurves)
    except AttributeError:
        for layer in getattr(action, "layers", []):
            for strip in layer.strips:
                for cb in strip.channelbags:
                    curves.extend(cb.fcurves)
    for fc in curves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def value_at(R, key, frame):
    for a, b in zip(R, R[1:]):
        if a["frame"] <= frame <= b["frame"]:
            t = (frame - a["frame"]) / max(1.0, b["frame"] - a["frame"])
            return a[key] + (b[key] - a[key]) * t
    return R[-1][key] if frame > R[-1]["frame"] else R[0][key]


def row_at(frame):
    R = rows()
    return {k: value_at(R, k, frame) for k in KEYS}


# ------------------------------------------------------------------ shader helpers
def _n(nt, t, **kw):
    n = nt.nodes.new(t)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def attr(nt, name):
    a = _n(nt, "ShaderNodeAttribute", attribute_type="VIEW_LAYER", attribute_name=name)
    return a.outputs["Fac"]


def M(nt, op, a, b=None, clamp=False):
    m = _n(nt, "ShaderNodeMath", operation=op, use_clamp=clamp)
    for i, s in enumerate((a, b)):
        if s is None:
            continue
        if isinstance(s, (int, float)):
            m.inputs[i].default_value = s
        else:
            nt.links.new(s, m.inputs[i])
    return m.outputs[0]


def rng(nt, x, a, b, lo=0.0, hi=1.0):
    m = _n(nt, "ShaderNodeMapRange", clamp=True)
    nt.links.new(x, m.inputs["Value"])
    m.inputs["From Min"].default_value, m.inputs["From Max"].default_value = a, b
    m.inputs["To Min"].default_value, m.inputs["To Max"].default_value = lo, hi
    return m.outputs[0]


def up_factor(nt, lo=0.45, hi=0.8):
    g = _n(nt, "ShaderNodeNewGeometry")
    s = _n(nt, "ShaderNodeSeparateXYZ")
    nt.links.new(g.outputs["Normal"], s.inputs[0])
    return rng(nt, s.outputs["Z"], lo, hi)


def world_noise(nt, scale, detail=6, rough=0.62):
    g = _n(nt, "ShaderNodeNewGeometry")
    nz = _n(nt, "ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = detail
    nz.inputs["Roughness"].default_value = rough
    nt.links.new(g.outputs["Position"], nz.inputs["Vector"])
    return rng(nt, nz.outputs["Fac"], 0.32, 0.68)   # 把噪声拉平到近似 0–1 均匀分布


def cover_mask(nt, cover, w=0.06, scale=0.11):
    """单调阈值遮罩：cover=0 → 0，cover=1 → 1；同一世界位置随 cover 增加只会由无雪变有雪。"""
    n = world_noise(nt, scale)
    t = M(nt, "SUBTRACT", M(nt, "MULTIPLY", cover, 1 + 2 * w), w)
    big = rng(nt, M(nt, "SUBTRACT", t, n), -w, w)
    # 初期零星薄雪：高频噪声，覆盖率的 3 倍先到，透明度 0.5
    # 薄雪过渡宽一些（±0.3），避免草坪上出现一格一格的硬边斑块
    n2 = world_noise(nt, 4.5, 4, 0.55)
    t2 = M(nt, "SUBTRACT", M(nt, "MINIMUM", M(nt, "MULTIPLY", cover, 2.5), 1.0), 0.1)
    dust = M(nt, "MULTIPLY", rng(nt, M(nt, "SUBTRACT", t2, n2), -0.3, 0.3), 0.55)
    return M(nt, "MAXIMUM", big, dust)


def snow_bsdf(mat, key, planar):
    nt = mat.node_tree
    gn = P.gnode(mat, key, "planar" if planar else "box")
    b = _n(nt, "ShaderNodeBsdfPrincipled")
    # 雪的颜色 = 白色 × 贴图明暗起伏（Detail = 贴图/均值）的 45%：保留雪面纹理，又不让足迹、颗粒按网格重复得太明显
    tint = _n(nt, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    tint.inputs["Factor"].default_value = 0.45
    tint.inputs[6].default_value = (1, 1, 1, 1)
    nt.links.new(gn.outputs["Detail"], tint.inputs[7])
    tint2 = _n(nt, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    tint2.inputs["Factor"].default_value = 1.0
    nt.links.new(tint.outputs[2], tint2.inputs[6])
    tint2.inputs[7].default_value = (0.86, 0.88, 0.91, 1) if key != "snow_rut" else (0.62, 0.62, 0.64, 1)
    nt.links.new(tint2.outputs[2], b.inputs["Base Color"])
    mr = _n(nt, "ShaderNodeMapRange")
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.45, 0.85
    nt.links.new(gn.outputs["Roughness"], mr.inputs["Value"])
    nt.links.new(mr.outputs[0], b.inputs["Roughness"])
    if planar:
        nt.links.new(gn.outputs["Normal"], b.inputs["Normal"])
    else:
        bp = _n(nt, "ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.3
        nt.links.new(gn.outputs["Height"], bp.inputs["Height"])
        nt.links.new(bp.outputs[0], b.inputs["Normal"])
    b.inputs["Subsurface Weight"].default_value = 0.12
    b.inputs["Subsurface Radius"].default_value = (0.6, 0.7, 0.9)
    b.inputs["Subsurface Scale"].default_value = 0.02
    b.inputs["Specular IOR Level"].default_value = 0.35
    return b


def out_node(nt):
    return next((x for x in nt.nodes if x.bl_idname == "ShaderNodeOutputMaterial" and x.is_active_output), None)


def wet(mat, darken=0.5, rough_wet=0.16):
    """湿润：Base Color × (1 − darken·wet)，Roughness 向 rough_wet 插值。"""
    nt = mat.node_tree
    b = P.bsdf_of(mat)
    if b is None:
        return
    w = attr(nt, "w_wet")
    s = P.src(nt, b.inputs["Base Color"])
    mul = _n(nt, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    nt.links.new(M(nt, "MULTIPLY", w, darken), mul.inputs["Factor"])
    if s is not None:
        nt.links.new(s, mul.inputs[6])
    else:
        mul.inputs[6].default_value = tuple(b.inputs["Base Color"].default_value)
    mul.inputs[7].default_value = (0.35, 0.36, 0.38, 1)
    nt.links.new(mul.outputs[2], b.inputs["Base Color"])
    r = P.src(nt, b.inputs["Roughness"])
    mx = _n(nt, "ShaderNodeMix", data_type="FLOAT")
    nt.links.new(rng(nt, w, 0.15, 0.65), mx.inputs["Factor"])
    if r is not None:
        nt.links.new(r, mx.inputs[2])
    else:
        mx.inputs[2].default_value = b.inputs["Roughness"].default_value
    mx.inputs[3].default_value = rough_wet
    nt.links.new(mx.outputs[0], b.inputs["Roughness"])


def cover(mat, cat, key, gate_attr=None):
    nt = mat.node_tree
    out = out_node(nt)
    if out is None or not out.inputs["Surface"].links:
        return False
    srcs = out.inputs["Surface"].links[0].from_socket
    planar = cat in ("road", "paving", "grass")
    sb = snow_bsdf(mat, key, planar)
    c = attr(nt, COVER_PROP[cat])
    if mat.name.startswith(THIN_SNOW):
        # 跑道、球场、塑胶桥面：雪后不扫也会被踩、被风吹，积雪偏薄，跑道局部露出（分镜 S24“跑道部分显露”）；
        # 覆盖率 × 0.8，过渡带放宽、噪声变细，读成一层均匀薄雪而不是大块粉白斑
        c = M(nt, "MULTIPLY", c, 0.8)
        mask = cover_mask(nt, c, w=0.22, scale=0.45)
    else:
        mask = cover_mask(nt, c, scale=0.09 if cat != "road" else 0.05)
    fac = M(nt, "MULTIPLY", up_factor(nt), mask)
    if gate_attr:
        a = _n(nt, "ShaderNodeAttribute", attribute_type="OBJECT", attribute_name=gate_attr)
        fac = M(nt, "MULTIPLY", fac, a.outputs["Fac"])
    if mat.name.startswith("sat"):
        fac = M(nt, "MULTIPLY", fac, 0.8)   # 卫星底图：保留一点道路、树影可读
    mix = _n(nt, "ShaderNodeMixShader")
    nt.links.new(fac, mix.inputs[0])
    nt.links.new(srcs, mix.inputs[1])
    nt.links.new(sb.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    mat["v4_snow"] = f"{cat}:{key}"
    P.USED.setdefault(mat.name, []).append((f"snow:{key}", cat))
    return True


def trees():
    """常绿树和灌木：朝上的叶面随 shrub_cover 挂雪；树枝上表面薄雪（覆盖率 × 0.7）。"""
    n = 0
    for mat in bpy.data.materials:
        kind = mat.get("v3_leaf") or mat.get("v3_bark")
        if kind is None or mat.get("v4_snow"):
            continue
        nt = mat.node_tree
        b = P.bsdf_of(mat)
        if b is None:
            continue
        s = P.src(nt, b.inputs["Base Color"])
        if s is None:
            continue
        is_leaf = mat.get("v3_leaf") is not None
        cov = attr(nt, "w_shrub")
        if not is_leaf:
            cov = M(nt, "MULTIPLY", cov, 0.7)
        fac = M(nt, "MULTIPLY", up_factor(nt, 0.1 if is_leaf else 0.35, 0.75), cover_mask(nt, cov, 0.1, 0.6))
        dull = _n(nt, "ShaderNodeMix", data_type="RGBA")
        nt.links.new(M(nt, "MULTIPLY", attr(nt, "w_overcast"), 0.25 if is_leaf else 0.0), dull.inputs["Factor"])
        nt.links.new(s, dull.inputs[6])
        dull.inputs[7].default_value = P.lin("#26301f")
        white = _n(nt, "ShaderNodeMix", data_type="RGBA")
        nt.links.new(fac, white.inputs["Factor"])
        nt.links.new(dull.outputs[2], white.inputs[6])
        white.inputs[7].default_value = P.lin("#eef1f4")
        for l in list(nt.links):
            if l.from_socket == s and l.to_node not in (dull,):
                nt.links.new(white.outputs[2], l.to_socket)
        mat["v4_snow"] = "shrub"
        n += 1
    return n


def water():
    for mat in bpy.data.materials:
        if not mat.name.startswith("water"):
            continue
        nt = mat.node_tree
        b = P.bsdf_of(mat)
        if b is None or b.inputs["Base Color"].links:
            continue
        mx = _n(nt, "ShaderNodeMix", data_type="RGBA")
        nt.links.new(attr(nt, "w_overcast"), mx.inputs["Factor"])
        mx.inputs[6].default_value = tuple(b.inputs["Base Color"].default_value)
        mx.inputs[7].default_value = P.lin("#2a3134")
        nt.links.new(mx.outputs[2], b.inputs["Base Color"])
        mat["v4_snow"] = "water(not frozen)"


def apply_materials():
    n = 0
    for mat in list(bpy.data.materials):
        nm = mat.name.lower()
        if mat.node_tree is None or mat.get("v4_snow") or any(nm.startswith(s) for s in SKIP):
            continue
        if mat.get("v3_leaf") or mat.get("v3_bark") or nm.startswith("water"):
            continue
        cat, key = next(((c, k) for p, c, k in CATEGORY if nm.startswith(p)), ("roof", "snow_soft"))
        if cat in ("road", "paving"):
            wet(mat, 0.5 if cat == "road" else 0.3, 0.14 if cat == "road" else 0.3)
        if cover(mat, cat, key, "parked" if nm.startswith("car_") else None):
            n += 1
    nt_ = trees()
    water()
    print("weather_v4: snow on", n, "materials,", nt_, "tree materials")


# ------------------------------------------------------------------ ground overlays (geometry from V3 snow_v3)
def overlay_mat(name, key, cover_expr):
    """贴地雪泥 / 车辙 / 踩出的小路：透明度 = 阈值遮罩(cover_expr)。"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        if nd.type == "BSDF_PRINCIPLED":
            nt.nodes.remove(nd)
    out = out_node(nt)
    sb = snow_bsdf(m, key, True)
    c = cover_expr(nt)
    a = cover_mask(nt, c, 0.08, 0.6)
    tr = _n(nt, "ShaderNodeBsdfTransparent")
    mx = _n(nt, "ShaderNodeMixShader")
    nt.links.new(a, mx.inputs[0])
    nt.links.new(tr.outputs[0], mx.inputs[1])
    nt.links.new(sb.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], out.inputs["Surface"])
    m["v4_snow"] = "overlay"
    m.blend_method = "HASHED" if hasattr(m, "blend_method") else None
    return m


def ground_overlays(surf):
    import random
    from shapely.ops import unary_union
    import build_campus as bc
    import realism as R
    rnd = random.Random(23)
    C = R.collection("V4_雪泥车辙小路")
    roads = surf["roads"]
    city, campus = roads[:3], roads[3:]
    slush = overlay_mat("v4_snow_slush", "snow_rut", lambda nt: M(nt, "MINIMUM", M(nt, "MULTIPLY", attr(nt, "w_road"), 3.0), 1.0))
    rut = overlay_mat("v4_snow_rut", "snow_rut", lambda nt: rng(nt, attr(nt, "w_road"), 0.02, 0.15, 0.0, 0.85))
    trod = overlay_mat("v4_snow_trodden", "snow_fresh", lambda nt: rng(nt, attr(nt, "w_paving"), 0.15, 0.55, 0.0, 0.8))
    bands = []
    for line, w in city:
        for d, bw in ((w / 2 - 0.9, 1.8), (-(w / 2 - 0.9), 1.8), (0.0, 0.9)):
            bands.append(line.offset_curve(d).buffer(bw / 2, cap_style="flat"))
    road_city = unary_union([l.buffer(w / 2, cap_style="flat") for l, w in city])
    bc.geom_to_mesh(unary_union(bands).intersection(road_city), 0.078, "路缘雪泥带", slush, C)
    road_campus = unary_union([l.buffer(w / 2, cap_style="flat") for l, w in campus]).difference(road_city.buffer(0.5))
    tracks = []
    for line, w in campus:
        lanes = (-w / 4, w / 4) if w >= 7 else (0.0,)
        for c in lanes:
            for t in (-0.8, 0.8):
                tracks.append(line.offset_curve(c + t + rnd.uniform(-0.1, 0.1)).buffer(0.22, cap_style="flat"))
    bc.geom_to_mesh(unary_union(tracks).intersection(road_campus), 0.083, "车辙", rut, C)
    paths = []
    for line, w in campus:
        for side in (1, -1):
            paths.append(line.offset_curve(side * (w / 2 + 1.0)).buffer(0.45, cap_style="flat"))
    walk = surf["walk"].difference(surf["road_geom"])
    bc.geom_to_mesh(unary_union(paths).intersection(walk), 0.058, "人行道踩出的小路", trod, C)
    for o in C.objects:
        o.visible_shadow = False


# ------------------------------------------------------------------ snowflakes (geometry nodes, world space)
def _drv(sock_owner, path, prop, scale=1.0, index=-1):
    d = sock_owner.driver_add(path, index) if index >= 0 else sock_owner.driver_add(path)
    dr = d.driver
    dr.type = "SCRIPTED" if scale != 1.0 else "SUM"
    v = dr.variables.new()
    v.name = "v"
    v.type = "SINGLE_PROP"
    v.targets[0].id_type = "SCENE"
    v.targets[0].id = bpy.context.scene
    v.targets[0].data_path = f'["{prop}"]'
    if scale != 1.0:
        dr.expression = f"v*{scale}"
    return d


def flake_material():
    m = bpy.data.materials.new("v4_flake")
    m.use_nodes = True
    b = P.bsdf_of(m)
    b.inputs["Base Color"].default_value = (0.92, 0.94, 0.97, 1)
    b.inputs["Roughness"].default_value = 0.6
    b.inputs["Subsurface Weight"].default_value = 0.3
    b.inputs["Subsurface Scale"].default_value = 0.002
    return m


def flakes(anchor=None, seed=7):
    """三层雪花。返回物体。层：(名, 包裹盒边长 m, 数量, 半径 m)。"""
    # 半径：试渲 960×540 时 2.5–5.5 mm 的近景雪片几乎看不见，放大到 4–9 mm（直径约 1–2 cm 的雪团）
    layers = [("近", 18.0, 16000, (0.004, 0.009)), ("中", 80.0, 70000, (0.006, 0.012)),
              ("远", 260.0, 120000, (0.015, 0.028))]
    mesh = bpy.data.meshes.new("v4_flake_proto")
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    for v in bm.verts:
        v.co.z *= 0.45   # 扁平的雪片
    bm.to_mesh(mesh)
    bm.free()
    mat = flake_material()
    mesh.materials.append(mat)
    proto = bpy.data.objects.new("V4_雪花原型", mesh)
    coll = bpy.data.collections.new("V4_雪花")
    bpy.context.scene.collection.children.link(coll)
    coll.objects.link(proto)
    proto.hide_render = True
    proto.hide_viewport = True
    objs = []
    for i, (nm, box, count, rad) in enumerate(layers):
        me = bpy.data.meshes.new(f"v4_flakes_{nm}")
        ob = bpy.data.objects.new(f"V4_雪花_{nm}景", me)
        coll.objects.link(ob)
        ob.visible_shadow = False
        mod = ob.modifiers.new("snowfall", "NODES")
        mod.node_group = _flake_tree(f"V4_雪花_{nm}", box, count, rad, seed + i * 101, proto, anchor)
        # 驱动器直接挂在节点组里的 Value 节点上（读场景天气属性）
        ng = mod.node_group
        _drv(ng, 'nodes["Intensity"].outputs[0].default_value', "w_snow")
        _drv(ng, 'nodes["WindDrift"].outputs[0].default_value', "w_wind_int", 4.0)
        _drv(ng, 'nodes["Wind"].outputs[0].default_value', "w_wind")
        objs.append(ob)
    return objs


def _flake_tree(name, box, count, rad, seed, proto, anchor):
    g = bpy.data.node_groups.new(name, "GeometryNodeTree")
    io = g.interface
    io.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    io.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s1 = io.new_socket("Intensity", in_out="INPUT", socket_type="NodeSocketFloat")
    s2 = io.new_socket("WindDrift", in_out="INPUT", socket_type="NodeSocketFloat")
    s3 = io.new_socket("Wind", in_out="INPUT", socket_type="NodeSocketFloat")
    N, L = g.nodes, g.links

    def n(t, **kw):
        x = N.new(t)
        for k, v in kw.items():
            setattr(x, k, v)
        return x
    gi, go = n("NodeGroupInput"), n("NodeGroupOutput")
    vals = {}
    for nm_ in ("Intensity", "WindDrift", "Wind"):
        v_ = n("ShaderNodeValue")
        v_.name = v_.label = nm_
        vals[nm_] = v_.outputs[0]
    pts = n("GeometryNodePoints")
    pts.inputs["Count"].default_value = count
    idx = n("GeometryNodeInputIndex")
    r0 = n("FunctionNodeRandomValue", data_type="FLOAT_VECTOR")
    r0.inputs["Min"].default_value = (-box / 2, -box / 2, -box / 2)
    r0.inputs["Max"].default_value = (box / 2, box / 2, box / 2)
    r0.inputs["Seed"].default_value = seed
    L.new(idx.outputs[0], r0.inputs["ID"])
    L.new(r0.outputs["Value"], pts.inputs["Position"])
    t = n("GeometryNodeInputSceneTime")
    # per-point fall speed 0.7–1.3 m/s, flutter amplitude 0.15 m
    rs = n("FunctionNodeRandomValue", data_type="FLOAT")
    rs.inputs["Min"].default_value, rs.inputs["Max"].default_value = 0.7, 1.3
    rs.inputs["Seed"].default_value = seed + 1
    L.new(idx.outputs[0], rs.inputs["ID"])

    def math(op, a, b):
        m = n("ShaderNodeMath", operation=op)
        for i, s in enumerate((a, b)):
            if s is None:
                continue
            if isinstance(s, (int, float)):
                m.inputs[i].default_value = s
            else:
                L.new(s, m.inputs[i])
        return m.outputs[0]
    fall = math("MULTIPLY", math("MULTIPLY", rs.outputs["Value"], t.outputs["Seconds"]), -1.0)
    ph = n("FunctionNodeRandomValue", data_type="FLOAT")
    ph.inputs["Min"].default_value, ph.inputs["Max"].default_value = 0.0, 6.283
    ph.inputs["Seed"].default_value = seed + 2
    L.new(idx.outputs[0], ph.inputs["ID"])
    wob = math("MULTIPLY", math("SINE", math("ADD", math("MULTIPLY", t.outputs["Seconds"], 1.7), ph.outputs["Value"]), None), 0.15)
    wob2 = math("MULTIPLY", math("COSINE", math("ADD", math("MULTIPLY", t.outputs["Seconds"], 1.3), ph.outputs["Value"]), None), 0.12)
    dx = math("ADD", math("MULTIPLY", vals["WindDrift"], 0.8), wob)
    dy = math("ADD", math("MULTIPLY", vals["WindDrift"], 0.45), wob2)
    off = n("ShaderNodeCombineXYZ")
    L.new(dx, off.inputs[0])
    L.new(dy, off.inputs[1])
    L.new(fall, off.inputs[2])
    pos = n("GeometryNodeInputPosition")
    oi = n("GeometryNodeObjectInfo")
    oi.transform_space = "RELATIVE"
    if anchor is None:   # 雪花场包裹当前活动相机（切镜时自动跟随，雪花本身在世界坐标中下落）
        ac = n("GeometryNodeInputActiveCamera")
        L.new(ac.outputs[0], oi.inputs["Object"])
    else:
        oi.inputs["Object"].default_value = anchor
    va = n("ShaderNodeVectorMath", operation="ADD")
    L.new(pos.outputs[0], va.inputs[0])
    L.new(off.outputs[0], va.inputs[1])
    vs = n("ShaderNodeVectorMath", operation="SUBTRACT")
    L.new(va.outputs[0], vs.inputs[0])
    L.new(oi.outputs["Location"], vs.inputs[1])
    wr = n("ShaderNodeVectorMath", operation="WRAP")
    L.new(vs.outputs[0], wr.inputs[0])
    wr.inputs[1].default_value = (box / 2, box / 2, box / 2)
    wr.inputs[2].default_value = (-box / 2, -box / 2, -box / 2)
    vb = n("ShaderNodeVectorMath", operation="ADD")
    L.new(wr.outputs[0], vb.inputs[0])
    L.new(oi.outputs["Location"], vb.inputs[1])
    sp = n("GeometryNodeSetPosition")
    L.new(pts.outputs[0], sp.inputs["Geometry"])
    L.new(vb.outputs[0], sp.inputs["Position"])
    # delete: random > intensity, or closer than 1.2 m to the camera
    rk = n("FunctionNodeRandomValue", data_type="FLOAT")
    rk.inputs["Seed"].default_value = seed + 3
    L.new(idx.outputs[0], rk.inputs["ID"])
    gt = n("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_THAN")
    L.new(rk.outputs["Value"], gt.inputs[0])
    L.new(vals["Intensity"], gt.inputs[1])
    ln = n("ShaderNodeVectorMath", operation="LENGTH")
    L.new(wr.outputs[0], ln.inputs[0])
    near = n("FunctionNodeCompare", data_type="FLOAT", operation="LESS_THAN")
    L.new(ln.outputs["Value"], near.inputs[0])
    near.inputs[1].default_value = 1.2
    orr = n("FunctionNodeBooleanMath", operation="OR")
    L.new(gt.outputs[0], orr.inputs[0])
    L.new(near.outputs[0], orr.inputs[1])
    dl = n("GeometryNodeDeleteGeometry", domain="POINT")
    L.new(sp.outputs[0], dl.inputs["Geometry"])
    L.new(orr.outputs[0], dl.inputs["Selection"])
    io_ = n("GeometryNodeInstanceOnPoints")
    L.new(dl.outputs[0], io_.inputs["Points"])
    po = n("GeometryNodeObjectInfo")
    po.inputs["Object"].default_value = proto
    L.new(po.outputs["Geometry"], io_.inputs["Instance"])
    rr = n("FunctionNodeRandomValue", data_type="FLOAT")
    rr.inputs["Min"].default_value, rr.inputs["Max"].default_value = rad
    rr.inputs["Seed"].default_value = seed + 4
    L.new(idx.outputs[0], rr.inputs["ID"])
    L.new(rr.outputs["Value"], io_.inputs["Scale"])
    rot = n("FunctionNodeRandomValue", data_type="FLOAT_VECTOR")
    rot.inputs["Max"].default_value = (6.283, 6.283, 6.283)
    rot.inputs["Seed"].default_value = seed + 5
    L.new(idx.outputs[0], rot.inputs["ID"])
    L.new(rot.outputs["Value"], io_.inputs["Rotation"])
    L.new(io_.outputs[0], go.inputs[0])
    return g


def anchor_follow(anchor, cam_for_frame, f0=1, f1=3600):
    """雪花跟随点：逐帧放在当前镜头的相机位置（只用于包裹雪花场，雪花本身在世界坐标中运动）。"""
    for f in range(f0, f1 + 1):
        anchor.location = cam_for_frame(f)
        anchor.keyframe_insert("location", frame=f)

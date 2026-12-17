"""V4 真实 PBR 贴图接入（13_写实渲染素材_CC0，Poly Haven CC0）。

色彩空间：BaseColor 用 sRGB；NormalGL / Roughness / Height 用 Non-Color。
投影方式：
  · 地面（道路、人行道、广场、跑道、草地、屋面、积雪）：物体坐标 XY 平面投影；水平面的切线空间正好是物体空间，
    所以 NormalGL 用法线贴图节点（物体空间）接入，方向正确。
  · 墙面和立体构件：物体坐标盒式投影（Box，边缘融合 0.25）；盒式投影没有切线，法线贴图会错向，
    所以墙面用 Height 贴图做凹凸（Bump），Roughness 直接接入。
  · 树皮和 glTF 模型自带 UV：用 UV + 切线空间 NormalGL。
尺寸：每套贴图按实际铺贴尺寸（米）缩放，见 SETS 第二列（按贴图内容估计：砖缝、石材分格、骨料粒径）。
调色：大部分材质保留 V3 依照片取的颜色，只把真实贴图的“细节”（贴图色 / 贴图平均色）乘上去，强度 k；
    这样颜色和照片一致，表面纹理来自真实扫描贴图，而不是纯色或程序噪声。
重复感：地面再用旋转 37°、缩放 0.73 的第二次采样，按大尺度噪声混合，避免航拍时看出 2–4 米的重复格子。
"""
import glob
import os

import bpy
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
A13 = os.path.join(REPO, "13_写实渲染素材_CC0")

SETS = {
    "concrete": ("01_建筑墙面/01_浅灰混凝土_concrete_wall_008", 2.5),
    "tilefacade": ("01_建筑墙面/02_浅灰石材拼缝_concrete_tile_facade", 3.0),
    "plaster": ("01_建筑墙面/03_白色抹灰_white_plaster_02", 2.0),
    "facadetile": ("01_建筑墙面/04_矩形外墙砖_rectangular_facade_tiles", 1.6),
    "granite": ("01_建筑墙面/05_花岗岩石材_granite_tile_03", 2.4),
    "pavement": ("02_道路广场/01_灰色步道铺装_pavement_01", 2.5),
    "sandstone": ("02_道路广场/02_红褐色砂岩铺装_red_sandstone_pavement", 2.0),
    "asphalt": ("02_道路广场/03_清洁沥青_clean_asphalt", 4.0),
    "asphalt_old": ("02_道路广场/04_旧沥青_asphalt_02", 4.0),
    "track": ("02_道路广场/05_塑胶跑道_rubberized_track", 2.0),
    "grass": ("03_绿化与树皮/01_草地地表_grass_ground", 3.0),
    "leafygrass": ("03_绿化与树皮/02_落叶草地_leafy_grass", 3.0),
    "withered": ("03_绿化与树皮/03_冬季枯草_withered_grass", 3.0),
    "bark_camphor": ("03_绿化与树皮/04_香樟树皮_japanese_camphor_bark", 1.0),
    "bark_maple": ("03_绿化与树皮/05_三角枫树皮_trident_maple_bark", 1.0),
    "snow_fresh": ("04_雪景/01_新雪与足迹_snow_01", 2.5),
    "snow_soft": ("04_雪景/02_松软积雪_snow_02", 3.0),
    "snow_rut": ("04_雪景/03_车辙泥雪_snow_05", 3.0),
    "snow_asphalt": ("04_雪景/04_积雪沥青_asphalt_snow", 4.0),
}

USED = {}          # 材质名 -> [(贴图集, 用法)]，导出为材质与物体映射表
_IMG = {}
_MEAN = {}
_GROUP = {}


def files(key):
    d = os.path.join(A13, SETS[key][0])
    f = {}
    for k, pat in (("color", "BaseColor_*"), ("normal", "NormalGL_*"), ("rough", "Roughness_*"), ("height", "Height_*")):
        g = sorted(glob.glob(os.path.join(d, pat)))
        if not g:
            raise FileNotFoundError(f"{key}: {pat} missing in {d}")
        f[k] = g[-1]
    return f


def image(path, noncolor):
    key = (path, noncolor)
    if key not in _IMG:
        im = bpy.data.images.load(path, check_existing=True)
        im.colorspace_settings.name = "Non-Color" if noncolor else "sRGB"
        _IMG[key] = im
    return _IMG[key]


def mean_linear(key):
    """贴图平均色（线性）。用于把真实贴图归一成“细节”再乘到照片取色上。"""
    if key not in _MEAN:
        a = np.asarray(Image.open(files(key)["color"]).convert("RGB").resize((128, 128)), np.float32) / 255.0
        lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
        _MEAN[key] = tuple(float(x) for x in lin.reshape(-1, 3).mean(0))
    return _MEAN[key]


def _new(nt, t, **kw):
    n = nt.nodes.new(t)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def group(key, mode):
    """共享节点组：输出 Color（贴图色）、Detail（贴图色/平均色）、Roughness、Height、Normal（仅 planar/uv）。
    mode: planar（物体 XY）、box（物体坐标盒式）、uv（UV + 切线法线）。"""
    gk = (key, mode)
    if gk in _GROUP:
        return _GROUP[gk]
    f = files(key)
    size = SETS[key][1]
    g = bpy.data.node_groups.new(f"PBR_{key}_{mode}", "ShaderNodeTree")
    io = g.interface
    for nm, st in (("Color", "NodeSocketColor"), ("Detail", "NodeSocketColor"), ("Roughness", "NodeSocketFloat"),
                   ("Height", "NodeSocketFloat"), ("Normal", "NodeSocketVector")):
        io.new_socket(nm, in_out="OUTPUT", socket_type=st)
    go = _new(g, "NodeGroupOutput")
    tc = _new(g, "ShaderNodeTexCoord")
    L = g.links.new

    def mapping(scale, rot=0.0):
        mp = _new(g, "ShaderNodeMapping")
        L(tc.outputs["UV" if mode == "uv" else "Object"], mp.inputs["Vector"])
        if mode == "uv":
            mp.inputs["Scale"].default_value = (scale, scale * 0.5, 1)
        else:
            s = 1.0 / (size * scale)
            mp.inputs["Scale"].default_value = (s, s, s)
            mp.inputs["Rotation"].default_value = (0, 0, rot)
        return mp.outputs[0]

    def tex(path, noncolor, vec):
        t = _new(g, "ShaderNodeTexImage")
        t.image = image(path, noncolor)
        t.interpolation = "Linear"
        if mode == "box":
            t.projection = "BOX"
            t.projection_blend = 0.25
        L(vec, t.inputs["Vector"])
        return t

    va = mapping(1.0)
    ca, ra, ha = tex(f["color"], False, va), tex(f["rough"], True, va), tex(f["height"], True, va)
    if mode == "uv":
        col, rough, height = ca.outputs["Color"], ra.outputs["Color"], ha.outputs["Color"]
    else:
        vb = mapping(0.73, 0.65)
        cb, rb = tex(f["color"], False, vb), tex(f["rough"], True, vb)
        nz = _new(g, "ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 0.6 / size
        nz.inputs["Detail"].default_value = 3
        L(tc.outputs["Object"], nz.inputs["Vector"])
        mr = _new(g, "ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 0.42
        mr.inputs["From Max"].default_value = 0.58
        L(nz.outputs["Fac"], mr.inputs["Value"])
        mc = _new(g, "ShaderNodeMix", data_type="RGBA")
        L(mr.outputs[0], mc.inputs["Factor"])
        L(ca.outputs["Color"], mc.inputs[6])
        L(cb.outputs["Color"], mc.inputs[7])
        mf = _new(g, "ShaderNodeMix", data_type="FLOAT")
        L(mr.outputs[0], mf.inputs["Factor"])
        L(ra.outputs["Color"], mf.inputs[2])
        L(rb.outputs["Color"], mf.inputs[3])
        col, rough, height = mc.outputs[2], mf.outputs[0], ha.outputs["Color"]
    L(col, go.inputs["Color"])
    m = mean_linear(key)
    dv = _new(g, "ShaderNodeVectorMath", operation="DIVIDE")
    L(col, dv.inputs[0])
    dv.inputs[1].default_value = m
    L(dv.outputs[0], go.inputs["Detail"])
    L(rough, go.inputs["Roughness"])
    L(height, go.inputs["Height"])
    if mode in ("planar", "uv"):
        nm = tex(f["normal"], True, va)
        nmap = _new(g, "ShaderNodeNormalMap", space="OBJECT" if mode == "planar" else "TANGENT")
        if mode == "uv":
            nmap.uv_map = "UVMap"
        nmap.inputs["Strength"].default_value = 1.0
        L(nm.outputs["Color"], nmap.inputs["Color"])
        L(nmap.outputs[0], go.inputs["Normal"])
    else:
        gm = _new(g, "ShaderNodeNewGeometry")
        L(gm.outputs["Normal"], go.inputs["Normal"])
    _GROUP[gk] = g
    return g


# ------------------------------------------------------------------ material surgery helpers
def bsdf_of(mat):
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def src(nt, sock):
    l = next((l for l in nt.links if l.to_socket == sock), None)
    return l.from_socket if l else None


def unwrap(nt, sock):
    """跳过 V3 mats_v3 加在最外层的积灰（MULTIPLY 混合）和色差（色相/饱和度）节点，回到原材质的颜色输出。"""
    while sock is not None:
        n = sock.node
        if n.type == "MIX" and getattr(n, "blend_type", "MIX") == "MULTIPLY":
            sock = src(nt, n.inputs[6])
        elif n.type == "HUE_SAT":
            sock = src(nt, n.inputs["Color"])
        else:
            return sock
    return sock


def gnode(mat, key, mode):
    nt = mat.node_tree
    n = nt.nodes.new("ShaderNodeGroup")
    n.node_tree = group(key, mode)
    USED.setdefault(mat.name, []).append((key, mode))
    return n


def color_value(sock):
    v = sock.default_value
    return (v[0], v[1], v[2], 1.0)


def modulate(mat, key, mode, k=1.0, rough=None, bump=0.35, color_sock=None, target=None, normal_strength=0.8):
    """Base Color × lerp(1, 贴图细节, k)；Roughness 换成贴图（rough=(lo,hi) 映射范围）；凹凸叠加。
    target 给定时用 target × 细节 取代原有颜色来源（地面类）。"""
    nt = mat.node_tree
    b = bsdf_of(mat)
    if b is None:
        return False
    gn = gnode(mat, key, mode)
    bc_sock = color_sock or b.inputs["Base Color"]
    s = src(nt, bc_sock)
    det = gn.outputs["Detail"]
    if k < 1.0:
        mk = nt.nodes.new("ShaderNodeMix")
        mk.data_type = "RGBA"
        mk.inputs["Factor"].default_value = k
        mk.inputs[6].default_value = (1, 1, 1, 1)
        nt.links.new(det, mk.inputs[7])
        det = mk.outputs[2]
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    if target is not None:
        mul.inputs[6].default_value = target
    elif s is not None:
        nt.links.new(s, mul.inputs[6])
    else:
        mul.inputs[6].default_value = color_value(bc_sock)
    nt.links.new(det, mul.inputs[7])
    nt.links.new(mul.outputs[2], bc_sock)
    if rough is not None and color_sock is None:
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = rough
        nt.links.new(gn.outputs["Roughness"], mr.inputs["Value"])
        nt.links.new(mr.outputs[0], b.inputs["Roughness"])
    # normal: planar/uv → normal map, chained into any existing bump; box → height bump
    old_n = src(nt, b.inputs["Normal"])
    if target is not None:
        old_n = None   # 地面：真实贴图自带缝和颗粒，不再叠 V3 程序砖缝的凹凸
    if mode in ("planar", "uv"):
        nm_out = gn.outputs["Normal"]
        if normal_strength < 1.0 or old_n is not None:
            # 法线贴图与原有凹凸混合：以贴图法线为基础，原有凹凸（砖缝等）叠加在上面
            if old_n is not None and old_n.node.type == "BUMP":
                if not old_n.node.inputs["Normal"].links:
                    nt.links.new(nm_out, old_n.node.inputs["Normal"])
                nm_out = old_n
        nt.links.new(nm_out, b.inputs["Normal"])
    else:
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        bp.inputs["Distance"].default_value = 0.02
        nt.links.new(gn.outputs["Height"], bp.inputs["Height"])
        if old_n is not None:
            nt.links.new(old_n, bp.inputs["Normal"])
        nt.links.new(bp.outputs[0], b.inputs["Normal"])
    mat["v4_pbr"] = key
    return True


def facade(mat, key, k=0.85):
    """V3 立面材质（窗洞程序生成）：只在墙面分支上叠真实贴图，窗框和玻璃保持不变。
    链路：Base Color ← mix(inner, ·, glass) ← mix(outer, ·, frame) ← mix(sill, wallc, sill色)。"""
    nt = mat.node_tree
    b = bsdf_of(mat)
    m3 = unwrap(nt, src(nt, b.inputs["Base Color"]))
    try:
        m2 = src(nt, m3.node.inputs[6]).node
        m1 = src(nt, m2.inputs[6]).node
        wall_sock = m1.inputs[6]
        outer = src(nt, m2.inputs["Factor"])
    except AttributeError:
        return modulate(mat, key, "box", k * 0.7, None, 0.3)
    gn = gnode(mat, key, "box")
    s = src(nt, wall_sock)
    mk = nt.nodes.new("ShaderNodeMix")
    mk.data_type = "RGBA"
    mk.inputs["Factor"].default_value = k
    mk.inputs[6].default_value = (1, 1, 1, 1)
    nt.links.new(gn.outputs["Detail"], mk.inputs[7])
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    if s is not None:
        nt.links.new(s, mul.inputs[6])
    else:
        mul.inputs[6].default_value = color_value(wall_sock)
    nt.links.new(mk.outputs[2], mul.inputs[7])
    nt.links.new(mul.outputs[2], wall_sock)
    # 墙面粗糙度：rough 链 mix(inner, mix(outer, rough_w, 0.4), 0.12)
    r3 = src(nt, b.inputs["Roughness"])
    try:
        r2 = src(nt, r3.node.inputs[2]).node
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.62, 0.95
        nt.links.new(gn.outputs["Roughness"], mr.inputs["Value"])
        nt.links.new(mr.outputs[0], r2.inputs[2])
    except AttributeError:
        pass
    # 墙面凹凸：Height × (1 − 窗洞)，叠在原窗洞凹凸之上
    old_n = src(nt, b.inputs["Normal"])
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    if outer is not None:
        nt.links.new(outer, inv.inputs[1])
    hm = nt.nodes.new("ShaderNodeMath")
    hm.operation = "MULTIPLY"
    nt.links.new(gn.outputs["Height"], hm.inputs[0])
    nt.links.new(inv.outputs[0], hm.inputs[1])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.35
    bp.inputs["Distance"].default_value = 0.015
    nt.links.new(hm.outputs[0], bp.inputs["Height"])
    if old_n is not None:
        nt.links.new(old_n, bp.inputs["Normal"])
    nt.links.new(bp.outputs[0], b.inputs["Normal"])
    mat["v4_pbr"] = key
    return True


def lin(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple([x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0])


def grass_winter(mat, k_withered=0.4):
    """草坪：真实草地贴图为底，按大尺度噪声混入冬季枯草（初冬物候），V3 的大块色差保留在细节里。"""
    nt = mat.node_tree
    b = bsdf_of(mat)
    g1 = gnode(mat, "grass", "planar")
    g2 = gnode(mat, "withered", "planar")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.03
    nz.inputs["Detail"].default_value = 4
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.35, 0.7
    mr.inputs["To Max"].default_value = k_withered * 1.6
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(mr.outputs[0], mx.inputs["Factor"])
    nt.links.new(g1.outputs["Color"], mx.inputs[6])
    nt.links.new(g2.outputs["Color"], mx.inputs[7])
    # 亮度对齐 V3 照片取色（贴图偏亮）
    gain = nt.nodes.new("ShaderNodeMix")
    gain.data_type = "RGBA"
    gain.blend_type = "MULTIPLY"
    gain.inputs["Factor"].default_value = 1.0
    nt.links.new(mx.outputs[2], gain.inputs[6])
    gain.inputs[7].default_value = (0.78, 0.8, 0.72, 1)
    nt.links.new(gain.outputs[2], b.inputs["Base Color"])
    mrr = nt.nodes.new("ShaderNodeMapRange")
    mrr.inputs["To Min"].default_value, mrr.inputs["To Max"].default_value = 0.8, 1.0
    nt.links.new(g1.outputs["Roughness"], mrr.inputs["Value"])
    nt.links.new(mrr.outputs[0], b.inputs["Roughness"])
    nt.links.new(g1.outputs["Normal"], b.inputs["Normal"])
    mat["v4_pbr"] = "grass+withered"
    return True


def bark(mat, kind):
    key = "bark_camphor" if kind in ("camphor", "osmanthus", "pine", "cedar") else "bark_maple"
    return modulate(mat, key, "uv", 1.0, (0.75, 0.95))


def leaves(mat, path):
    """V3 叶簇材质：把程序生成的叶簇贴图换成由真实叶片拼成的贴图（同一 UV，同一卡片）。"""
    nt = mat.node_tree
    t = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
    if t is None:
        return False
    im = bpy.data.images.load(path, check_existing=True)
    im.colorspace_settings.name = "sRGB"
    im.alpha_mode = "STRAIGHT"
    t.image = im
    t.interpolation = "Linear"
    # V3 的色相偏移以 0.5 为中心，保留（每棵树轻微色差）；明度随机范围收窄一点
    USED.setdefault(mat.name, []).append(("leaf_cards:" + os.path.basename(path), "uv"))
    mat["v4_leaf_texture"] = os.path.basename(path)
    return True


# 材质 → 贴图分配（与 15_V4宣传片制作执行包/08_材质与模型搭配.csv 对应；未列出的材质保持 V3 程序材质）
FACADE = {
    "fac_jingxing": "tilefacade", "fac_library": "tilefacade", "fac_zhengxing": "facadetile",
    "fac_zx_wing": "facadetile", "fac_zx_pod": "tilefacade", "fac_duxing": "facadetile",
    "fac_gatehouse": "concrete", "fac_guard": "plaster", "fac_gym": "concrete", "fac_dorm": "facadetile",
    "fac_res_v3": "facadetile", "fac_village_v3": "facadetile", "fac_tower_v3": "concrete",
    "fac_shop_v3": "plaster", "fac_generic": "concrete",
}
GROUND = {   # name prefix: (set, target colour or None, k, rough range)
    "asphalt": ("asphalt", "#3d3f41", 1.0, (0.72, 0.95)),
    "sidewalk": ("pavement", "#a5a198", 1.0, (0.7, 0.92)),
    "plaza_granite": ("granite", "#a8a499", 1.0, (0.5, 0.8)),
    "plaza_ring": ("sandstone", "#9b8f80", 1.0, (0.65, 0.9)),
    "axis_paving": ("pavement", "#a29d92", 1.0, (0.7, 0.92)),
    "plaza": ("pavement", "#c0bbb0", 1.0, (0.65, 0.9)),
    "track#": ("track", None, 1.0, (0.75, 0.95)),
    "apron#": ("track", None, 1.0, (0.75, 0.95)),
    "court_acrylic": ("track", "#3f7d6c", 0.8, (0.55, 0.8)),
    "bridge_rubber": ("track", "#c55636", 1.0, (0.75, 0.95)),
}
MODULATE = {   # name prefix: (set, mode, k, rough)
    "plaza_v3": ("granite", "planar", 0.65, None),
    "plaza_ring_v3": ("sandstone", "planar", 0.6, None),
    "granite": ("granite", "box", 0.8, (0.45, 0.75)),
    "stone_w": ("tilefacade", "box", 0.7, None),
    "stone_lt": ("tilefacade", "box", 0.7, None),
    "tile_": ("facadetile", "box", 0.6, None),
    "white_paint": ("plaster", "box", 0.8, (0.6, 0.85)),
    "parapet": ("concrete", "box", 0.7, (0.7, 0.95)),
    "roof_box": ("concrete", "box", 0.7, (0.7, 0.95)),
    "roof": ("concrete", "planar", 0.55, None),
    "pool_stone": ("granite", "box", 0.8, (0.5, 0.8)),
    "pool_edge": ("granite", "box", 0.8, (0.5, 0.8)),
    "trim_": ("concrete", "box", 0.45, None),
    "turf": ("grass", "planar", 0.45, None),
    "hedge": ("leafygrass", "box", 0.8, (0.8, 1.0)),
    "green_roof": ("leafygrass", "planar", 0.8, (0.8, 1.0)),
    "coffer": ("concrete", "box", 0.6, None),
    "canopy_top": ("concrete", "box", 0.5, None),
}


def apply(leaf_paths):
    n = dict(facade=0, ground=0, mod=0, grass=0, bark=0, leaf=0)
    for mat in list(bpy.data.materials):
        if mat.node_tree is None or mat.get("v4_pbr") or mat.get("v4_leaf_texture"):
            continue
        nm = mat.name
        if nm in FACADE:
            n["facade"] += bool(facade(mat, FACADE[nm]))
            continue
        if mat.get("v3_bark"):
            n["bark"] += bool(bark(mat, mat["v3_bark"]))
            continue
        if mat.get("v3_leaf"):
            kind = mat["v3_leaf"]
            if kind in leaf_paths:
                n["leaf"] += bool(leaves(mat, leaf_paths[kind]))
            continue
        if nm == "grass":
            n["grass"] += bool(grass_winter(mat))
            continue
        # V3 依照片做的图案铺装（plaza_v3 网格分隔带、plaza_ring_v3 同心圆）只叠贴图纹理，不换颜色，否则图案会丢
        g = None if nm.endswith("_v3") else next((v for k, v in GROUND.items() if nm.startswith(k)), None)
        if g:
            key, tgt, k, rr = g
            if tgt is None:   # 跑道：颜色来自材质名（V3 依照片取色，例如 track#3a63b8 蓝色跑道）
                tgt = "#" + nm.split("#")[1][:6]
            n["ground"] += bool(modulate(mat, key, "planar", k, rr, target=lin(tgt)))
            continue
        m = next((v for k, v in MODULATE.items() if nm.startswith(k)), None)
        if m:
            key, mode, k, rr = m
            n["mod"] += bool(modulate(mat, key, mode, k, rr))
    print("pbr_v4:", n)
    return n

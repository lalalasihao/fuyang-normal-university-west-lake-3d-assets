"""V4 表面写实化修补（在已保存的 .blend 上改材质和雪花，不动几何布局）：

  windows   立面窗户：每扇窗随机为 全拉窗帘 18% / 半拉 18% / 百叶 8% / 空窗 56%，窗帘 5 种偏灰的颜色，窗内上亮下暗；
            玻璃更光滑、反射更强（粗糙度 0.12→0.05，Specular 0.6→0.85），天空和对面楼会映在窗上。
            不用细条纹（远景会摩尔纹、闪烁），百叶只做成浅灰色块。
  stand     看台顶棚：原来和柱子共用白漆，大面积纯白无细节 → 单独的直立锁边金属屋面（0.6 m 一条缝、
            板块明暗差、雨痕），仍接积雪。
  sports    足球场人造草、跑道、球场：降低饱和度、加使用磨损，不再像纯色块。
  ground    卫星底图地面：叠加 13 目录草地 PBR 的明暗细节和凹凸，近处不再是一片糊色。
  flakes    雪花：近景层离相机最近 1.2 m → 2.5 m、半径 4–9 mm → 3–6 mm（原来偶尔有一片贴着镜头的大白块）；
            雪花只绕竖轴随机旋转、竖向拉长 3.5 倍，模拟 1/60 s 快门下的下落拖影。
            （试过整场景运动模糊：M5 上晴天帧从 8 s 变成 142 s，雪天帧 Metal 报错，所以不用。）
  haze      空气透视：雾的底量 0.1 → 0.3、线性衰减、1500 m，外围城区高楼退到背景里。
"""
import bpy

import pbr_v4 as P

CURTAINS = ["#cfc6b2", "#d6d3cc", "#a3acb3", "#a8a196", "#8f948a"]


def _n(nt, t, **kw):
    n = nt.nodes.new(t)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def _math(nt, op, a, b=None, clamp=False):
    m = _n(nt, "ShaderNodeMath", operation=op, use_clamp=clamp)
    for i, s in enumerate((a, b)):
        if s is None:
            continue
        if isinstance(s, (int, float)):
            m.inputs[i].default_value = s
        else:
            nt.links.new(s, m.inputs[i])
    return m.outputs[0]


def _mix(nt, fac, a, b):
    m = _n(nt, "ShaderNodeMix", data_type="RGBA")
    for sock, v in ((m.inputs["Factor"], fac), (m.inputs[6], a), (m.inputs[7], b)):
        if isinstance(v, (int, float)):
            sock.default_value = v
        elif isinstance(v, (tuple, list)):
            sock.default_value = tuple(v) if len(v) == 4 else tuple(v) + (1.0,)
        else:
            nt.links.new(v, sock)
    return m.outputs[2]


def _band(nt, x, lo, hi):
    return _math(nt, "MULTIPLY", _math(nt, "GREATER_THAN", x, lo), _math(nt, "LESS_THAN", x, hi))


# ---------------------------------------------------------------------------------------------- windows
def _window(mat):
    nt = mat.node_tree
    b = P.bsdf_of(mat)
    if b is None or mat.get("v4_window"):
        return False
    rl, bl, sl = b.inputs["Roughness"].links, b.inputs["Base Color"].links, b.inputs["Specular IOR Level"].links
    fr = [n for n in nt.nodes if n.bl_idname == "ShaderNodeMath" and n.operation == "FRACT"]
    wn = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeTexWhiteNoise"), None)
    if not (rl and bl and len(fr) >= 2 and wn and wn.inputs["Vector"].links):
        return False
    rmix = rl[0].from_node
    if rmix.bl_idname != "ShaderNodeMix" or abs(rmix.inputs[3].default_value - 0.12) > 1e-3 \
            or not rmix.inputs["Factor"].links:
        return False
    inner = rmix.inputs["Factor"].links[0].from_socket
    fu = fz = None
    for f in fr:
        d = f.inputs[0].links[0].from_node
        src = d.inputs[0].links[0].from_socket
        if src.name == "Z" and fz is None:
            fz = f.outputs[0]
        elif fu is None:
            fu = f.outputs[0]
    if fu is None or fz is None:
        return False
    cid = wn.inputs["Vector"].links[0].from_socket

    def rnd(off):
        va = _n(nt, "ShaderNodeVectorMath", operation="ADD")
        nt.links.new(cid, va.inputs[0])
        va.inputs[1].default_value = off
        w = _n(nt, "ShaderNodeTexWhiteNoise", noise_dimensions="3D")
        nt.links.new(va.outputs[0], w.inputs["Vector"])
        return w.outputs["Value"]
    r1, r2, r3 = rnd((13.7, 5.1, 0.0)), rnd((-7.3, 21.9, 3.3)), rnd((41.1, -3.7, 9.9))
    # 窗内：深色，上亮下暗（室内天花反光），每窗明暗不同
    dark = _mix(nt, r1, P.lin("#161d22"), P.lin("#33404a"))
    grad = _math(nt, "ADD", _math(nt, "MULTIPLY", fz, 0.9), 0.45)
    mul = _n(nt, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(dark, mul.inputs[6])
    gcol = _n(nt, "ShaderNodeCombineColor")
    for i in range(3):
        nt.links.new(_math(nt, "MINIMUM", grad, 1.15), gcol.inputs[i])
    nt.links.new(gcol.outputs[0], mul.inputs[7])
    inside = mul.outputs[2]
    # 窗帘颜色：r3 选 5 种之一
    cur = P.lin(CURTAINS[0])
    cur_s = None
    for i, c in enumerate(CURTAINS[1:], 1):
        sel = _math(nt, "GREATER_THAN", r3, i / len(CURTAINS))
        cur_s = _mix(nt, sel, cur_s if cur_s is not None else cur, P.lin(c))
    # 覆盖：r2 < 0.18 全拉；0.18–0.36 半拉（窗的左半或右半）；0.36–0.44 百叶（浅灰）；其余空窗
    full = _math(nt, "LESS_THAN", r2, 0.18)
    half_side = _math(nt, "GREATER_THAN", r1, 0.5)
    left = _math(nt, "LESS_THAN", fu, 0.5)
    side = _math(nt, "ABSOLUTE", _math(nt, "SUBTRACT", left, half_side))   # 0/1：左或右半
    half = _math(nt, "MULTIPLY", _band(nt, r2, 0.18, 0.36), side)
    blind = _band(nt, r2, 0.36, 0.44)
    cov = _math(nt, "MINIMUM", _math(nt, "ADD", full, half), 1.0)
    glass = _mix(nt, _math(nt, "MULTIPLY", cov, 0.7), inside, cur_s)
    glass = _mix(nt, _math(nt, "MULTIPLY", blind, 0.75), glass, P.lin("#b4b6b4"))
    # 只替换窗玻璃（inner）部分的颜色
    old = bl[0].from_socket
    nt.links.new(_mix(nt, inner, old, glass), b.inputs["Base Color"])
    rmix.inputs[3].default_value = 0.05
    if sl and sl[0].from_node.bl_idname == "ShaderNodeMix":
        sl[0].from_node.inputs[3].default_value = 0.85
    mat["v4_window"] = 1
    return True


def windows():
    n = 0
    for m in bpy.data.materials:
        if m.node_tree and m.name.startswith("fac_") and _window(m):
            n += 1
    return n


# ---------------------------------------------------------------------------------------------- stand roof
def _metal_roof_mat():
    import weather_v4 as W
    m = bpy.data.materials.get("v4_metal_roof")
    if m:
        return m
    m = bpy.data.materials.new("v4_metal_roof")
    m.use_nodes = True
    nt = m.node_tree
    b = P.bsdf_of(m)
    tc = _n(nt, "ShaderNodeTexCoord")
    sep = _n(nt, "ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    # 板缝沿较长方向：两个方向都算，取 X 方向条纹（看台顶棚沿 X 拉长时缝垂直于看台）
    u = _math(nt, "DIVIDE", sep.outputs["Y"], 0.6)
    f = _math(nt, "FRACT", u)
    seam = _math(nt, "LESS_THAN", _math(nt, "ABSOLUTE", _math(nt, "SUBTRACT", f, 0.5)), 0.46)
    seam = _math(nt, "SUBTRACT", 1.0, seam)
    panel = _n(nt, "ShaderNodeTexWhiteNoise", noise_dimensions="1D")
    nt.links.new(_math(nt, "FLOOR", u), panel.inputs["W"])
    stain = _n(nt, "ShaderNodeTexNoise")
    stain.inputs["Scale"].default_value = 0.35
    stain.inputs["Detail"].default_value = 6
    nt.links.new(tc.outputs["Object"], stain.inputs["Vector"])
    base = _mix(nt, panel.outputs["Value"], P.lin("#a9adb0"), P.lin("#c2c5c6"))
    base = _mix(nt, _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", stain.outputs["Fac"], 0.45), 1.6, True),
                base, P.lin("#7c7f80"))
    base = _mix(nt, seam, base, P.lin("#8a8d8f"))
    nt.links.new(base, b.inputs["Base Color"])
    b.inputs["Metallic"].default_value = 0.55
    rr = _n(nt, "ShaderNodeMapRange")
    rr.inputs["To Min"].default_value, rr.inputs["To Max"].default_value = 0.35, 0.6
    nt.links.new(stain.outputs["Fac"], rr.inputs["Value"])
    nt.links.new(rr.outputs[0], b.inputs["Roughness"])
    bp = _n(nt, "ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.6
    bp.inputs["Distance"].default_value = 0.02
    nt.links.new(seam, bp.inputs["Height"])
    nt.links.new(bp.outputs[0], b.inputs["Normal"])
    W.cover(m, "roof", "snow_soft")
    return m


def stand():
    obs = [o for o in bpy.data.objects if o.name.startswith("看台顶棚") and o.type == "MESH"]
    if not obs:
        return 0
    m = _metal_roof_mat()
    for o in obs:
        for s in o.material_slots:
            if s.material and s.material.name.startswith("white_paint"):
                s.link = "OBJECT"
                s.material = m
    return len(obs)


# ---------------------------------------------------------------------------------------------- sports
def _desat(mat, sat, val, wear):
    nt = mat.node_tree
    b = P.bsdf_of(mat)
    if b is None or mat.get("v4_desat") or not b.inputs["Base Color"].links:
        return False
    s = b.inputs["Base Color"].links[0].from_socket
    hs = _n(nt, "ShaderNodeHueSaturation")
    hs.inputs["Saturation"].default_value = sat
    hs.inputs["Value"].default_value = val
    nt.links.new(s, hs.inputs["Color"])
    # 磨损：低频噪声处偏灰白（草皮踩秃、塑胶褪色）
    tc = _n(nt, "ShaderNodeTexCoord")
    nz = _n(nt, "ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.08
    nz.inputs["Detail"].default_value = 5
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    w = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", nz.outputs["Fac"], 0.5), wear, True)
    nt.links.new(_mix(nt, w, hs.outputs[0], P.lin("#8a8670")), b.inputs["Base Color"])
    mat["v4_desat"] = 1
    return True


def sports():
    n = 0
    for m in bpy.data.materials:
        if not m.node_tree:
            continue
        nm = m.name
        if nm.startswith("turf"):
            n += _desat(m, 0.72, 0.9, 1.4)
        elif nm.startswith(("track", "apron")):
            n += _desat(m, 0.78, 0.92, 0.9)
        elif nm.startswith("court"):
            n += _desat(m, 0.8, 0.95, 0.8)
    return n


# ---------------------------------------------------------------------------------------------- ground
def ground():
    m = bpy.data.materials.get("sat")
    if m is None or m.get("v4_detail"):
        return 0
    key = next((k for k in (("grass", "planar"), ("grass", "box")) if k in P._GROUP), None)
    if key is None:
        print("surfaces_v4: 没有可复用的草地 PBR 节点组，跳过 sat")
        return 0
    nt = m.node_tree
    b = P.bsdf_of(m)
    s = b.inputs["Base Color"].links[0].from_socket
    gn = _n(nt, "ShaderNodeGroup")
    gn.node_tree = P._GROUP[key]
    mk = _mix(nt, 0.85, (1, 1, 1, 1), gn.outputs["Detail"])
    mul = _n(nt, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(s, mul.inputs[6])
    nt.links.new(mk, mul.inputs[7])
    # 中频变化（土块、枯草斑）
    tc = _n(nt, "ShaderNodeTexCoord")
    nz = _n(nt, "ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.6
    nz.inputs["Detail"].default_value = 6
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    # 卫星图只有约 0.5 m/像素，近景发糊：颜色一半换成草地贴图本身的颜色（按卫星图明暗调），一半保留卫星图
    grass = _n(nt, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    grass.inputs["Factor"].default_value = 0.6
    nt.links.new(gn.outputs["Color"], grass.inputs[6])
    nt.links.new(s, grass.inputs[7])
    base = _mix(nt, 0.5, mul.outputs[2], grass.outputs[2])
    col = _mix(nt, _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", nz.outputs["Fac"], 0.5), 0.8, True),
               base, P.lin("#6e6448"))
    nt.links.new(col, b.inputs["Base Color"])
    if "Normal" in gn.outputs and not b.inputs["Normal"].links:
        nt.links.new(gn.outputs["Normal"], b.inputs["Normal"])
    m["v4_detail"] = key[0]
    return 1


# ---------------------------------------------------------------------------------------------- flakes / haze
def flakes():
    n = 0
    for ng in bpy.data.node_groups:
        if not ng.name.startswith("V4_雪花_"):
            continue
        for nd in ng.nodes:
            if nd.bl_idname == "FunctionNodeCompare" and nd.operation == "LESS_THAN" \
                    and abs(nd.inputs[1].default_value - 1.2) < 1e-3:
                nd.inputs[1].default_value = 2.5
                n += 1
            if ng.name.endswith("近") and nd.bl_idname == "FunctionNodeRandomValue" and nd.data_type == "FLOAT" \
                    and abs(nd.inputs["Min"].default_value - 0.004) < 1e-4:
                nd.inputs["Min"].default_value, nd.inputs["Max"].default_value = 0.003, 0.006
        _streak(ng)
    bpy.context.scene.render.use_motion_blur = False
    return n


def _streak(ng):
    io_ = next((x for x in ng.nodes if x.bl_idname == "GeometryNodeInstanceOnPoints"), None)
    if io_ is None or ng.get("v4_streak") or not io_.inputs["Scale"].links:
        return
    r = io_.inputs["Scale"].links[0].from_socket
    cx = ng.nodes.new("ShaderNodeCombineXYZ")
    mz = ng.nodes.new("ShaderNodeMath")
    mz.operation = "MULTIPLY"
    ng.links.new(r, mz.inputs[0])
    mz.inputs[1].default_value = 3.5
    ng.links.new(r, cx.inputs[0])
    ng.links.new(r, cx.inputs[1])
    ng.links.new(mz.outputs[0], cx.inputs[2])
    ng.links.new(cx.outputs[0], io_.inputs["Scale"])
    if io_.inputs["Rotation"].links:
        rot = io_.inputs["Rotation"].links[0].from_node
        if rot.bl_idname == "FunctionNodeRandomValue":
            rot.inputs["Max"].default_value = (0.0, 0.0, 6.283)
    ng["v4_streak"] = 1


def haze():
    sc = bpy.context.scene
    ng = sc.compositing_node_group
    if ng is None or ng.get("v4_haze2"):
        return 0
    sc.world.mist_settings.falloff = "LINEAR"
    sc.world.mist_settings.depth = 1500
    n = 0
    if ng.animation_data:
        for d in ng.animation_data.drivers:
            if d.driver.expression == "0.1+v*0.9":
                d.driver.expression = "0.3+v*0.7"
                n += 1
    ng["v4_haze2"] = 1
    return n


def apply(mode):
    st = dict(windows=windows(), stand=stand(), sports=sports(), ground=ground(), flakes=flakes(), haze=haze())
    print("surfaces_v4:", st)
    bpy.context.scene["v4_surfaces"] = str(st)
    return st

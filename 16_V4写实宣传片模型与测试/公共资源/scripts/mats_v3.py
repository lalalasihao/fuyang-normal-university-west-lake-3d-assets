"""V3 建筑材质升级：在 V2 程序化 PBR 材质上统一加入
  · 倒角（Bevel 着色节点，渲染时圆滑棱角，不增加面数）
  · 缝隙积灰（Ambient Occlusion 节点：墙角、窗洞、檐下略暗、略偏棕）
  · 每栋楼的轻微色差（Object Info 随机数，避免同一材质整片完全一样）
  · 地面材质的轻微污渍和磨损
只改材质节点，不改几何。"""
import bpy

import realism as R

BUILDING = ("fac", "stone", "granite", "tile_", "white_paint", "grey_cladding", "parapet", "roof", "canopy",
            "trim_", "pool_stone", "pool_edge", "coffer", "dark_metal", "steel", "roof_box", "ac_unit", "gold")
GROUND = ("sidewalk", "plaza", "axis_paving", "asphalt", "court_acrylic", "apron", "track")
SKIP = ("leaf", "bark", "twig", "water", "glass", "sat", "flake", "sky", "line_", "marking")


def _src(nt, sock):
    """What feeds a socket: (output socket or None, default value)."""
    for l in nt.links:
        if l.to_socket == sock:
            return l.from_socket, None
    return None, tuple(sock.default_value) if hasattr(sock.default_value, "__len__") else sock.default_value


def _bevel(nt, bsdf, radius):
    nrm_src, _ = _src(nt, bsdf.inputs["Normal"])
    bv = nt.nodes.new("ShaderNodeBevel")
    bv.samples = 4
    bv.inputs["Radius"].default_value = radius
    if nrm_src is not None:
        nt.links.new(nrm_src, bv.inputs["Normal"])
    nt.links.new(bv.outputs[0], bsdf.inputs["Normal"])


def _grime(nt, bsdf, amount=0.5, dist=1.4, var=0.05):
    col_src, col_val = _src(nt, bsdf.inputs["Base Color"])
    if col_src is None:
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = col_val
        col_src = rgb.outputs[0]
    # per-object brightness / warmth variation
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    hs = nt.nodes.new("ShaderNodeHueSaturation")
    nt.links.new(col_src, hs.inputs["Color"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 1 - var
    mr.inputs["To Max"].default_value = 1 + var
    nt.links.new(oi.outputs["Random"], mr.inputs["Value"])
    nt.links.new(mr.outputs[0], hs.inputs["Value"])
    # cavity dirt
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 4
    ao.inputs["Distance"].default_value = dist
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(ao.outputs["AO"], inv.inputs[1])
    f = nt.nodes.new("ShaderNodeMath")
    f.operation = "MULTIPLY"
    f.use_clamp = True
    nt.links.new(inv.outputs[0], f.inputs[0])
    f.inputs[1].default_value = amount
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    nt.links.new(f.outputs[0], mul.inputs["Factor"])
    nt.links.new(hs.outputs[0], mul.inputs[6])
    mul.inputs[7].default_value = (0.52, 0.47, 0.41, 1)
    nt.links.new(mul.outputs[2], bsdf.inputs["Base Color"])


def _wear(nt, bsdf, amount=0.25, scale=0.08):
    """Large soft stains and tyre / foot wear on ground surfaces."""
    col_src, col_val = _src(nt, bsdf.inputs["Base Color"])
    if col_src is None:
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = col_val
        col_src = rgb.outputs[0]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 6
    nz.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.45
    mr.inputs["From Max"].default_value = 0.75
    mr.inputs["To Max"].default_value = amount
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    nt.links.new(mr.outputs[0], mx.inputs["Factor"])
    nt.links.new(col_src, mx.inputs[6])
    mx.inputs[7].default_value = (0.62, 0.6, 0.56, 1)
    nt.links.new(mx.outputs[2], bsdf.inputs["Base Color"])


def upgrade(snow=False):
    nb = ng = 0
    for mat in bpy.data.materials:
        nt = mat.node_tree
        if nt is None or mat.get("v3_upgraded"):
            continue
        name = mat.name.lower()
        if any(name.startswith(s) or s in name for s in SKIP):
            continue
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        if any(name.startswith(p) for p in BUILDING):
            _bevel(nt, bsdf, 0.035)
            _grime(nt, bsdf, 0.45 if not snow else 0.35)
            nb += 1
        elif any(name.startswith(p) for p in GROUND):
            _wear(nt, bsdf, 0.22)
            ng += 1
        mat["v3_upgraded"] = 1
    print("mats_v3: building", nb, "ground", ng)

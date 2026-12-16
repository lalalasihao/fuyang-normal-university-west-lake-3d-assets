"""V3 雪景（参考 02_128、02_137 高位雪景航拍，03_132 街景雨雪，07_037 门厅雪景）：
  · 屋面、草坪、广场、操场等水平面为明亮的厚雪（法线朝上的面），立面保持原色，窗台、檐口、栏杆顶有积雪
  · 城市主干道已清扫：湿润的深色沥青，路缘和中线残留脏雪泥，雪泥带断续不齐
  · 校内道路积雪被压实：车道上两道深色车辙，人行道上有被踩出的灰色小路
  · 楼脚、树冠下积雪较薄、局部露出草地；常绿树（香樟、桂花、雪松、松）树冠向上的叶面挂雪，落叶树为光枝、枝条上方带一点雪
  · 停放车辆车顶、引擎盖积雪，行驶车辆和行人身上没有积雪
  · 阴天均匀天光、远处城市被雪雾冲淡，镜头前飘落雪花
雪的分布是按照照片规律程序化生成的，不是逐处实测。"""
import math
import random

import bpy
from shapely.geometry import LineString
from shapely.ops import unary_union

import build_campus as bc
import realism as R
import snow as SNOW2

rng = random.Random(23)
SKIP = ("leaf", "twig", "bark", "flake", "glass", "window", "car_window", "car_light", "cloth", "skin", "hair",
        "sign", "banner", "north_sign", "south_ink", "lamp_head", "water", "emit", "marking", "line_", "snow_")
# how much of the surface the snow keeps (1 = all of it); the rest shows through in noise patches
COVER = {"sat_far": 0.75, "sat": 0.8, "asphalt": 0.0, "sidewalk": 0.86, "plaza_ring": 0.6, "plaza": 0.8,
         "axis_paving": 0.85,
         "pool_edge": 0.95, "court": 0.97, "apron": 0.98, "track": 0.98, "turf": 0.99, "grass": 0.97,
         "car_paint": 1.0, "hedge": 0.95}


def snow_bsdf(nt, rough=0.55, tint=("#e8ebef", "#fafbfc"), scale=0.35):
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 6
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    sb = N.new("ShaderNodeBsdfPrincipled")
    tm = N.new("ShaderNodeMix")
    tm.data_type = "RGBA"
    L.new(nz.outputs["Fac"], tm.inputs["Factor"])
    tm.inputs[6].default_value = R.rgba(tint[0])
    tm.inputs[7].default_value = R.rgba(tint[1])
    L.new(tm.outputs[2], sb.inputs["Base Color"])
    sb.inputs["Roughness"].default_value = rough
    sb.inputs["Specular IOR Level"].default_value = 0.3
    try:   # a little subsurface keeps snow from looking like white paint
        sb.inputs["Subsurface Weight"].default_value = 0.15
        sb.inputs["Subsurface Radius"].default_value = (0.4, 0.5, 0.6)
        sb.inputs["Subsurface Scale"].default_value = 0.02
    except KeyError:
        pass
    bump = N.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.2
    bump.inputs["Distance"].default_value = 0.02
    nb = N.new("ShaderNodeTexNoise")
    nb.inputs["Scale"].default_value = 14
    nb.inputs["Detail"].default_value = 4
    L.new(tc.outputs["Object"], nb.inputs["Vector"])
    L.new(nb.outputs["Fac"], bump.inputs["Height"])
    L.new(bump.outputs[0], sb.inputs["Normal"])
    return sb, nz


def _M(nt, op, a, b=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def _range(nt, x, a, b, lo=0.0, hi=1.0):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.inputs["From Min"].default_value = a
    n.inputs["From Max"].default_value = b
    n.inputs["To Min"].default_value = lo
    n.inputs["To Max"].default_value = hi
    nt.links.new(x, n.inputs["Value"])
    return n.outputs[0]


def up_factor(nt, lo=0.45, hi=0.8):
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs[0])
    return _range(nt, sep.outputs["Z"], lo, hi)


# satellite ground: keep part of the photo showing through (roads, tree lines, building shadows stay readable)
STRENGTH = {"sat_far": 0.72, "sat": 0.8}


def cover_material(mat, cover, gate_attr=None, strength=1.0):
    nt = mat.node_tree
    out = next((x for x in nt.nodes if x.bl_idname == "ShaderNodeOutputMaterial" and x.is_active_output), None)
    if out is None or not out.inputs["Surface"].links:
        return False
    src = out.inputs["Surface"].links[0].from_socket
    sb, nz = snow_bsdf(nt)
    fac = up_factor(nt)
    if cover < 0.999:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        n2 = nt.nodes.new("ShaderNodeTexNoise")
        n2.inputs["Scale"].default_value = 0.25
        n2.inputs["Detail"].default_value = 8
        n2.inputs["Roughness"].default_value = 0.7
        nt.links.new(tc.outputs["Object"], n2.inputs["Vector"])
        cut = _range(nt, n2.outputs["Fac"], 1.0 - cover - 0.05, 1.0 - cover + 0.05)
        fac = _M(nt, "MULTIPLY", fac, cut)
    if gate_attr:
        at = nt.nodes.new("ShaderNodeAttribute")
        at.attribute_type = "OBJECT"
        at.attribute_name = gate_attr
        fac = _M(nt, "MULTIPLY", fac, at.outputs["Fac"])
    if strength < 1.0:
        fac = _M(nt, "MULTIPLY", fac, strength)
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(fac, mix.inputs[0])
    nt.links.new(src, mix.inputs[1])
    nt.links.new(sb.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return True


def wet_asphalt():
    """Cleared city roads: dark, wet, a little reflective, with darker wheel paths."""
    for mat in bpy.data.materials:
        if not mat.name.startswith("asphalt"):
            continue
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        for l in list(nt.links):
            if l.to_socket == bsdf.inputs["Roughness"]:
                nt.links.remove(l)
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 0.15
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        nt.links.new(_range(nt, nz.outputs["Fac"], 0.35, 0.65, 0.12, 0.38), bsdf.inputs["Roughness"])
        src = next((l.from_socket for l in nt.links if l.to_socket == bsdf.inputs["Base Color"]), None)
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs["Factor"].default_value = 1.0
        if src is not None:
            nt.links.new(src, mx.inputs[6])
        else:
            mx.inputs[6].default_value = tuple(bsdf.inputs["Base Color"].default_value)
        mx.inputs[7].default_value = (0.55, 0.56, 0.58, 1)
        nt.links.new(mx.outputs[2], bsdf.inputs["Base Color"])


def flat_snow_mat(name, cover=1.0, grey=False):
    """Material for the snow overlays (slush bands, packed snow on campus roads, trodden paths)."""
    def make():
        b = R.NB(name)
        nt = b.nt
        out = b.out
        tint = ("#b9bcbd", "#d9dcde") if grey else ("#e3e6ea", "#f6f7f9")
        sb, nz = snow_bsdf(nt, 0.6, tint, 0.6)
        # alpha from noise: ragged edges, gaps
        tc = nt.nodes.new("ShaderNodeTexCoord")
        n2 = nt.nodes.new("ShaderNodeTexNoise")
        n2.inputs["Scale"].default_value = 0.9
        n2.inputs["Detail"].default_value = 8
        n2.inputs["Roughness"].default_value = 0.7
        nt.links.new(tc.outputs["Object"], n2.inputs["Vector"])
        a = _range(nt, n2.outputs["Fac"], 1.0 - cover - 0.06, 1.0 - cover + 0.06)
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mx = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(a, mx.inputs[0])
        nt.links.new(tr.outputs[0], mx.inputs[1])
        nt.links.new(sb.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs["Surface"])
        return b.m
    return R.cached(("snowflat", name, cover, grey), make)


def track_mat():
    """Wheel tracks / trodden lines: wet dark grey slush."""
    def make():
        b = R.NB("snow_track")
        nz = b.noise(b.coords(), 2.0, 4, 0.6)
        b.principled(b.mix(nz, R.rgba("#55595c"), R.rgba("#8a8f93")), 0.3)
        return b.m
    return R.cached(("snow_track",), make)


def ground_overlays(surf):
    C = R.collection("雪地车辙与雪泥")
    roads = surf["roads"]
    city, campus = roads[:3], roads[3:]
    # slush along kerbs and the centre line of the cleared city roads
    bands = []
    for line, w in city:
        for d, bw in ((w / 2 - 0.9, 1.8), (-(w / 2 - 0.9), 1.8), (0.0, 0.9)):
            bands.append(line.offset_curve(d).buffer(bw / 2, cap_style="flat"))
    road_city = unary_union([l.buffer(w / 2, cap_style="flat") for l, w in city])
    bc.geom_to_mesh(unary_union(bands).intersection(road_city), 0.078, "道路雪泥", flat_snow_mat("snow_slush", 0.6, True), C)
    # campus roads: packed snow, two dark wheel tracks in each direction
    road_campus = unary_union([l.buffer(w / 2, cap_style="flat") for l, w in campus]).difference(road_city.buffer(0.5))
    bc.geom_to_mesh(road_campus, 0.078, "校内道路积雪", flat_snow_mat("snow_packed", 0.88), C)
    tracks = []
    for line, w in campus:
        lanes = (-w / 4, w / 4) if w >= 7 else (0.0,)
        for c in lanes:
            for t in (-0.8, 0.8):
                ln = line.offset_curve(c + t + rng.uniform(-0.1, 0.1))
                tracks.append(ln.buffer(0.22, cap_style="flat"))
    tg = unary_union(tracks).intersection(road_campus)
    bc.geom_to_mesh(tg, 0.083, "车辙", track_mat(), C)
    # trodden paths on the sidewalks
    paths = []
    for line, w in campus:
        for side in (1, -1):
            paths.append(line.offset_curve(side * (w / 2 + 1.0)).buffer(0.45, cap_style="flat"))
    walk = surf["walk"].difference(surf["road_geom"])
    bc.geom_to_mesh(unary_union(paths).intersection(walk), 0.058, "踩出的小路", flat_snow_mat("snow_trodden", 0.7, True), C)


def winter_trees():
    """Evergreen crowns: upward-facing leaves carry snow; branches of bare trees get a thin white top."""
    for mat in bpy.data.materials:
        kind = mat.get("v3_leaf") or mat.get("v3_bark")
        if kind is None and not mat.name.startswith("twig"):
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        src = next((l.from_socket for l in nt.links if l.to_socket == bsdf.inputs["Base Color"]), None)
        if src is None:
            continue
        is_leaf = mat.get("v3_leaf") is not None
        fac = up_factor(nt, 0.1 if is_leaf else 0.35, 0.75)
        tc = nt.nodes.new("ShaderNodeTexCoord")
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 1.2 if is_leaf else 4.0
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        fac = _M(nt, "MULTIPLY", fac, _range(nt, nz.outputs["Fac"], 0.35, 0.6, 0.0, 0.9 if is_leaf else 0.75))
        dull = nt.nodes.new("ShaderNodeMix")
        dull.data_type = "RGBA"
        dull.inputs["Factor"].default_value = 0.35 if is_leaf else 0.0
        nt.links.new(src, dull.inputs[6])
        dull.inputs[7].default_value = R.rgba("#26301f")
        white = nt.nodes.new("ShaderNodeMix")
        white.data_type = "RGBA"
        nt.links.new(fac, white.inputs["Factor"])
        nt.links.new(dull.outputs[2], white.inputs[6])
        white.inputs[7].default_value = R.rgba("#eef1f4")
        for l in list(nt.links):
            if l.from_socket == src and l.to_node not in (dull,):
                nt.links.new(white.outputs[2], l.to_socket)


def frozen_water():
    """Water in winter: still, dark grey-green, no bright sky reflections (whether the pools freeze or are
    drained in winter is not shown in the reference photos)."""
    for mat in bpy.data.materials:
        if not mat.name.startswith("water"):
            continue
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf and not bsdf.inputs["Base Color"].links:
            bsdf.inputs["Base Color"].default_value = R.rgba("#2a3134")


def cover_all():
    n = 0
    for mat in list(bpy.data.materials):
        nm = mat.name.lower()
        if mat.node_tree is None or any(nm.startswith(s) for s in SKIP) or mat.get("v3_leaf") or mat.get("v3_bark"):
            continue
        cov = next((v for k, v in COVER.items() if nm.startswith(k)), 1.0)
        if cov <= 0.0:
            continue
        st = next((v for k, v in STRENGTH.items() if nm.startswith(k)), 1.0)
        if cover_material(mat, cov, "parked" if nm.startswith("car_") else None, st):
            n += 1
    return n


def apply(surf):
    wet_asphalt()
    n = cover_all()
    winter_trees()
    frozen_water()
    ground_overlays(surf)
    print("snow_v3 on", n, "materials")


flakes = SNOW2.flakes
animate_flakes = SNOW2.animate_flakes

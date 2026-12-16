"""Snow version of the campus (v2.2): snow on every upward face, snow-dusted / partly bare trees,
overcast sky, falling flakes near the camera. References: 02_128, 02_137 (high snowy aerials), 03_132."""
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import realism as R

SKIP = ("leaf_", "north_sign", "south_ink", "flake", "lamp_head", "sign_", "banner", "glass", "window")
# partial cover: roads and paths show tyre tracks and wet patches
PARTIAL = {"road": 0.55, "asphalt": 0.55, "parking": 0.8, "walk": 0.88, "pave": 0.9}


def _snow_shader(nt, cover):
    N, L = nt.nodes, nt.links
    geo = N.new("ShaderNodeNewGeometry")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(geo.outputs["Normal"], sep.inputs[0])
    up = N.new("ShaderNodeMapRange")
    up.inputs["From Min"].default_value = 0.45
    up.inputs["From Max"].default_value = 0.8
    L.new(sep.outputs["Z"], up.inputs["Value"])
    tc = N.new("ShaderNodeTexCoord")
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.35
    nz.inputs["Detail"].default_value = 6
    L.new(tc.outputs["Object"], nz.inputs["Vector"])
    fac = up.outputs[0]
    if cover < 0.999:
        cut = N.new("ShaderNodeMapRange")
        cut.inputs["From Min"].default_value = 1.0 - cover - 0.06
        cut.inputs["From Max"].default_value = 1.0 - cover + 0.06
        L.new(nz.outputs["Fac"], cut.inputs["Value"])
        mul = N.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        L.new(up.outputs[0], mul.inputs[0])
        L.new(cut.outputs[0], mul.inputs[1])
        fac = mul.outputs[0]
    sb = N.new("ShaderNodeBsdfPrincipled")
    tint = N.new("ShaderNodeMix")
    tint.data_type = "RGBA"
    L.new(nz.outputs["Fac"], tint.inputs["Factor"])
    tint.inputs[6].default_value = R.rgba("#e6e9ee")
    tint.inputs[7].default_value = R.rgba("#f7f8fa")
    L.new(tint.outputs[2], sb.inputs["Base Color"])
    sb.inputs["Roughness"].default_value = 0.55
    sb.inputs["Specular IOR Level"].default_value = 0.35
    bump = N.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 0.02
    nb = N.new("ShaderNodeTexNoise")
    nb.inputs["Scale"].default_value = 18
    L.new(nb.outputs["Fac"], bump.inputs["Height"])
    L.new(bump.outputs[0], sb.inputs["Normal"])
    return fac, sb


def cover_materials():
    n = 0
    for m in list(bpy.data.materials):
        nt = m.node_tree
        if nt is None or any(m.name.lower().startswith(s) or s in m.name.lower() for s in SKIP):
            continue
        out = next((x for x in nt.nodes if x.bl_idname == "ShaderNodeOutputMaterial" and x.is_active_output), None)
        if out is None or not out.inputs["Surface"].links:
            continue
        src = out.inputs["Surface"].links[0].from_socket
        cover = next((v for k, v in PARTIAL.items() if k in m.name.lower()), 1.0)
        fac, sb = _snow_shader(nt, cover)
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(fac, mix.inputs[0])
        nt.links.new(src, mix.inputs[1])
        nt.links.new(sb.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        n += 1
    return n


def winter_leaves():
    """Broadleaf cards: about half the leaves gone (bare limbs show), the rest dusted white on top.
    Evergreen (leaf_g3) keeps its cards and gets the same dusting."""
    for m in bpy.data.materials:
        if not m.name.startswith("leaf_"):
            continue
        nt = m.node_tree
        N, L = nt.nodes, nt.links
        bsdf = N.get("Principled BSDF")
        tex = next(x for x in N if x.bl_idname == "ShaderNodeTexImage")
        col_src = bsdf.inputs["Base Color"].links[0].from_socket
        geo = N.new("ShaderNodeNewGeometry")
        sep = N.new("ShaderNodeSeparateXYZ")
        L.new(geo.outputs["Normal"], sep.inputs[0])
        up = N.new("ShaderNodeMapRange")
        up.inputs["From Min"].default_value = -0.1
        up.inputs["From Max"].default_value = 0.7
        up.inputs["To Max"].default_value = 0.5
        L.new(sep.outputs["Z"], up.inputs["Value"])
        dull = N.new("ShaderNodeMix")
        dull.data_type = "RGBA"
        dull.inputs["Factor"].default_value = 0.55
        L.new(col_src, dull.inputs[6])
        dull.inputs[7].default_value = R.rgba("#2c3128")
        white = N.new("ShaderNodeMix")
        white.data_type = "RGBA"
        L.new(up.outputs[0], white.inputs["Factor"])
        L.new(dull.outputs[2], white.inputs[6])
        white.inputs[7].default_value = R.rgba("#eef0f3")
        for lk in list(col_src.links):
            if lk.to_node != dull:
                L.new(white.outputs[2], lk.to_socket)
        if m.name != "leaf_g3":
            # thin the crown: keep cards where a coarse noise is high
            tc = N.new("ShaderNodeTexCoord")
            nz = N.new("ShaderNodeTexNoise")
            nz.inputs["Scale"].default_value = 0.9
            L.new(tc.outputs["Object"], nz.inputs["Vector"])
            keep = N.new("ShaderNodeMath")
            keep.operation = "GREATER_THAN"
            keep.inputs[1].default_value = 0.52
            L.new(nz.outputs["Fac"], keep.inputs[0])
            a = N.new("ShaderNodeMath")
            a.operation = "MULTIPLY"
            L.new(tex.outputs["Alpha"], a.inputs[0])
            L.new(keep.outputs[0], a.inputs[1])
            for lk in list(tex.outputs["Alpha"].links):
                if lk.to_node != a:
                    L.new(a.outputs[0], lk.to_socket)


def overcast(sun, haze_color="#c3c8cf", haze=0.26):
    sc = bpy.context.scene
    nt = sc.world.node_tree
    for n in list(nt.nodes):
        if n.bl_idname == "ShaderNodeTexSky":
            nt.nodes.remove(n)
    bg = nt.nodes.get("Background")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 0.6
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(mr.outputs[0], mx.inputs["Factor"])
    mx.inputs[6].default_value = R.rgba("#d9dce0")
    mx.inputs[7].default_value = R.rgba("#b9bec6")
    nt.links.new(mx.outputs[2], bg.inputs[0])
    bg.inputs[1].default_value = 1.7
    sun.data.energy = 1.3
    sun.data.angle = math.radians(25)
    sun.data.color = (0.95, 0.97, 1.0)
    sun.rotation_euler = (math.radians(90 - 28), 0, math.radians(180 - 160))
    ng = sc.compositing_node_group
    for n in ng.nodes:
        if n.bl_idname == "ShaderNodeMath":
            n.inputs[1].default_value = haze
        if n.bl_idname == "ShaderNodeMix":
            n.inputs[7].default_value = R.rgba(haze_color)
    bpy.data.worlds[sc.world.name].mist_settings.start = 40
    bpy.data.worlds[sc.world.name].mist_settings.depth = 1300


def flakes(cam, count=14000, near=2.0, far=60.0, seed=7, lens=None):
    """Falling flakes in the camera's view, parented to the camera (stills).
    Each flake is a tiny octahedron stretched a little downward, like a short fall streak."""
    rnd = random.Random(seed)
    old = bpy.data.objects.get("雪花")
    if old:
        bpy.data.objects.remove(old, do_unlink=True)
    fov = cam.data.angle
    asp = bpy.context.scene.render.resolution_y / bpy.context.scene.render.resolution_x
    t = math.tan(fov / 2) * 1.1
    if lens:   # 动画：按最广的焦距铺雪花
        t = (cam.data.sensor_width / 2) / lens * 1.1
    import numpy as np
    rs = np.random.default_rng(seed)
    d = (near ** 3 + (far ** 3 - near ** 3) * rs.random(count)) ** (1 / 3)
    x = rs.uniform(-t, t, count) * d
    y = rs.uniform(-t * asp, t * asp, count) * d
    sz = rs.uniform(0.003, 0.006, count) * (1 + d * 0.06)
    oct_v = np.array([(1, 0, 0), (-1, 0, 0), (0, 2.2, 0), (0, -2.2, 0), (0, 0, 1), (0, 0, -1)], float)
    oct_f = np.array([(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)])
    V = (oct_v[None] * sz[:, None, None] + np.stack([x, y, -d], 1)[:, None, :]).reshape(-1, 3)
    F = (oct_f[None] + (np.arange(count) * 6)[:, None, None]).reshape(-1, 3)
    me = bpy.data.meshes.new("雪花")
    me.from_pydata(V.tolist(), [], F.tolist())
    # 每个顶点记下所属雪花中心的 y 和距离，动画按整片雪花循环，不会把一片雪花拉成长线
    for name, vals in (("flake_cy", np.repeat(y, 6)), ("flake_d", np.repeat(d, 6))):
        at = me.attributes.new(name, "FLOAT", "POINT")
        at.data.foreach_set("value", vals.astype(np.float32))
    m = R.cached(("flake",), lambda: R.NB("flake").principled("#f4f6f8", 0.6, alpha=0.75, emit="#ffffff", emit_strength=0.25))
    me.materials.append(m)
    ob = bpy.data.objects.new("雪花", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = cam
    ob.visible_shadow = False
    return ob


def apply(sun):
    n = cover_materials()
    winter_leaves()
    overcast(sun)
    print("snow on", n, "materials")


def animate_flakes(ob, cam_lens_min=20.0, fall=1.1, drift=0.25):
    """视频用：几何节点让雪花在相机视野内持续下落（相机局部坐标 -Y 方向），落出画面后从上方循环出现，
    并带一点左右飘动。每片雪花的循环高度按其离相机的距离计算，所以远近雪花都铺满画面。"""
    cam = ob.parent
    sc = bpy.context.scene
    asp = sc.render.resolution_y / sc.render.resolution_x
    t = (cam.data.sensor_width / 2) / cam_lens_min * 1.1
    ng = bpy.data.node_groups.new("雪花飘落", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    sp = N.new("GeometryNodeSetPosition")
    pos = N.new("GeometryNodeInputPosition")
    tm = N.new("GeometryNodeInputSceneTime")
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(pos.outputs[0], sep.inputs[0])

    def M(op, a, b):
        n = N.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]
    def attr(name):
        n = N.new("GeometryNodeInputNamedAttribute")
        n.data_type = "FLOAT"
        n.inputs["Name"].default_value = name
        return n.outputs["Attribute"]
    cy, d = attr("flake_cy"), attr("flake_d")                  # 雪花中心的 y、离相机的距离
    h = M("MULTIPLY", d, t * asp)                                # 该距离处画面半高
    secs = tm.outputs["Seconds"]
    c = M("SUBTRACT", M("ADD", cy, h), M("MULTIPLY", secs, fall))
    c = M("SUBTRACT", M("FLOORED_MODULO", c, M("MULTIPLY", h, 2.0)), h)   # 循环后的中心
    y = M("ADD", sep.outputs["Y"], M("SUBTRACT", c, cy))
    x = M("ADD", sep.outputs["X"], M("MULTIPLY", M("SINE", M("ADD", M("MULTIPLY", secs, 1.3), d), 0), drift))
    cmb = N.new("ShaderNodeCombineXYZ")
    L.new(x, cmb.inputs[0])
    L.new(y, cmb.inputs[1])
    L.new(sep.outputs["Z"], cmb.inputs[2])
    L.new(gi.outputs[0], sp.inputs["Geometry"])
    L.new(cmb.outputs[0], sp.inputs["Position"])
    L.new(sp.outputs[0], go.inputs[0])
    mod = ob.modifiers.new("雪花飘落", "NODES")
    mod.node_group = ng
    return mod

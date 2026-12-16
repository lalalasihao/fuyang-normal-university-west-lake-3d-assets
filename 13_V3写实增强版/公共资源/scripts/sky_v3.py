"""V3 天空：晴天为物理天空 + 程序化积云层（随视线方向投影到云层平面，向阳面亮、背阳面暗），
雪天为阴天均匀天光 + 低对比度层云。不使用外部 HDRI 文件。"""
import math

import bpy

import realism as R


class W:
    def __init__(self, world):
        self.nt = world.node_tree
        self.N, self.L = self.nt.nodes, self.nt.links

    def node(self, t, **kw):
        n = self.N.new(t)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.L.new(a, b)

    def set(self, sock, v):
        if isinstance(v, (int, float, tuple, list)):
            sock.default_value = v
        else:
            self.L.new(v, sock)

    def math(self, op, a, b=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        return n.outputs[0]

    def mix(self, fac, a, b):
        n = self.node("ShaderNodeMix", data_type="RGBA")
        self.set(n.inputs["Factor"], fac)
        self.set(n.inputs[6], a)
        self.set(n.inputs[7], b)
        return n.outputs[2]

    def noise(self, vec, scale, detail, rough=0.55, w=0.0, four=False):
        n = self.node("ShaderNodeTexNoise", noise_dimensions="4D" if four else "3D")
        self.link(vec, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        if four:
            n.inputs["W"].default_value = w
        return n.outputs["Fac"]

    def smooth(self, x, e0, e1):
        n = self.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        self.link(x, n.inputs["Value"])
        n.inputs["From Min"].default_value = e0
        n.inputs["From Max"].default_value = e1
        return n.outputs["Result"]


def _cloud_uv(w, height=0.08, scale=0.5, offset=(0.0, 0.0)):
    d = w.node("ShaderNodeTexCoord").outputs["Generated"]
    s = w.node("ShaderNodeSeparateXYZ")
    w.link(d, s.inputs[0])
    den = w.math("ADD", w.math("MAXIMUM", s.outputs[2], 0.0), height)
    u = w.math("ADD", w.math("MULTIPLY", w.math("DIVIDE", s.outputs[0], den), scale), offset[0])
    v = w.math("ADD", w.math("MULTIPLY", w.math("DIVIDE", s.outputs[1], den), scale), offset[1])
    c = w.node("ShaderNodeCombineXYZ")
    w.link(u, c.inputs[0])
    w.link(v, c.inputs[1])
    return c.outputs[0], s.outputs[2]


def sunny(azimuth=150, elevation=46, sun_energy=8.0, sky_strength=0.15, cover=0.5, seed=0.0, cloud_lum=2.3):
    """Clear blue sky with scattered fair-weather cumulus (as in the campus aerial photos)."""
    sc = bpy.context.scene
    world = bpy.data.worlds.new("晴天天空")
    sc.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    w = W(world)
    bg = w.N.get("Background")
    sky = w.node("ShaderNodeTexSky", sky_type="MULTIPLE_SCATTERING", sun_disc=False)
    sky.sun_elevation = math.radians(elevation)
    sky.sun_rotation = math.radians(azimuth)
    sky.altitude = 80
    sky.air_density = 1.0
    sky.aerosol_density = 0.45
    sky.ozone_density = 3.0
    # below the horizon repeat the horizon colour (the far ground hides most of it; avoids a dark band)
    gd = w.node("ShaderNodeTexCoord").outputs["Generated"]
    sp = w.node("ShaderNodeSeparateXYZ")
    w.link(gd, sp.inputs[0])
    cz = w.node("ShaderNodeCombineXYZ")
    w.link(sp.outputs[0], cz.inputs[0])
    w.link(sp.outputs[1], cz.inputs[1])
    w.link(w.math("MAXIMUM", sp.outputs[2], 0.035), cz.inputs[2])
    nv = w.node("ShaderNodeVectorMath", operation="NORMALIZE")
    w.link(cz.outputs[0], nv.inputs[0])
    w.link(nv.outputs[0], sky.inputs["Vector"])
    # clouds: two noise octaves projected on a plane, density mask, sun-side lighting
    uv, z = _cloud_uv(w)
    big = w.noise(uv, 0.9, 2.0, 0.5, seed, four=True)
    fine = w.noise(uv, 3.2, 8.0, 0.6, seed + 3, four=True)
    dens_raw = w.math("ADD", w.math("MULTIPLY", big, 0.65), w.math("MULTIPLY", fine, 0.45))
    dens = w.smooth(dens_raw, 0.70 - cover * 0.3, 0.84 - cover * 0.3)
    horizon = w.smooth(z, 0.015, 0.16)
    dens = w.math("MULTIPLY", dens, horizon)
    # light: sample the density a little toward the sun; thinner toward the sun = brighter edge
    a = math.radians(azimuth)
    off = (0.035 * math.sin(a), 0.035 * math.cos(a))
    uv2, _ = _cloud_uv(w, offset=off)
    big2 = w.noise(uv2, 0.9, 2.0, 0.5, seed, four=True)
    fine2 = w.noise(uv2, 3.2, 8.0, 0.6, seed + 3, four=True)
    d2 = w.math("ADD", w.math("MULTIPLY", big2, 0.65), w.math("MULTIPLY", fine2, 0.45))
    lit = w.math("SUBTRACT", 1.0, w.math("MULTIPLY", w.math("SUBTRACT", d2, dens_raw), 7.0), clamp=True)
    cloud = w.mix(lit, R.rgba("#8c97a6"), R.rgba("#ffffff"))
    bright = w.node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    bright.inputs["Factor"].default_value = 1.0
    w.link(cloud, bright.inputs[6])
    # cloud radiance is set in absolute terms (a white surface lit by sun + sky), independent of the sky strength
    k = cloud_lum / sky_strength
    bright.inputs[7].default_value = (k, k, k, 1)
    out = w.mix(w.math("MULTIPLY", dens, 0.92), sky.outputs[0], bright.outputs[2])
    w.link(out, bg.inputs[0])
    bg.inputs[1].default_value = sky_strength
    # camera sees clouds, but they light the scene only a little (keeps the blue sky light)
    sd = bpy.data.lights.new("sun", "SUN")
    sd.energy = sun_energy
    sd.angle = math.radians(0.6)
    sd.color = (1.0, 0.95, 0.88)
    sun = bpy.data.objects.new("sun", sd)
    sc.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(90 - elevation), 0, math.radians(180 - azimuth))
    world.mist_settings.start = 250
    world.mist_settings.depth = 3200
    world.mist_settings.falloff = "QUADRATIC"
    return sun


def overcast(strength=2.2, sun_energy=0.9):
    """Bright snowy overcast: near-white sky, faint stratus texture, soft light from above."""
    sc = bpy.context.scene
    world = bpy.data.worlds.new("雪天阴天天空")
    sc.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    w = W(world)
    bg = w.N.get("Background")
    uv, z = _cloud_uv(w, height=0.12, scale=0.35)
    n = w.noise(uv, 1.6, 6.0, 0.6)
    grad = w.smooth(z, -0.05, 0.6)
    base = w.mix(grad, R.rgba("#eef0f1"), R.rgba("#d3d8de"))
    out = w.mix(w.math("MULTIPLY", w.smooth(n, 0.45, 0.75), 0.25), base, R.rgba("#b9bfc7"))
    w.link(out, bg.inputs[0])
    bg.inputs[1].default_value = strength
    sd = bpy.data.lights.new("sun", "SUN")
    sd.energy = sun_energy
    sd.angle = math.radians(30)
    sd.color = (0.96, 0.98, 1.0)
    sun = bpy.data.objects.new("sun", sd)
    sc.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(35), 0, math.radians(30))
    world.mist_settings.start = 60
    world.mist_settings.depth = 1500
    world.mist_settings.falloff = "QUADRATIC"
    return sun

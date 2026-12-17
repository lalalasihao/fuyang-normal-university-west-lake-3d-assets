"""Realism toolkit for the v2 campus model (Blender 5 / Cycles).

Procedural PBR materials (facades with real-looking windows, glass, stone, paving, asphalt,
grass, water, track rubber), a physical sky with a matching sun, leaf-card trees, street lamps,
generic background buildings, and a haze pass in the compositor. Nothing here downloads
anything: textures that need pixels (leaves, bark) are drawn with Pillow at build time.
"""
import math
import os
import random

import bpy  # noqa: F401  (must come before bmesh)
import bmesh
import numpy as np
from mathutils import Matrix, Vector
from PIL import Image, ImageDraw, ImageFilter

rng = random.Random(11)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # 公共资源目录（相对路径）
TEXDIR = os.path.join(ROOT, "textures", "generated")                    # 构建时生成的树叶贴图
FONT = os.path.join(ROOT, "fonts", "wqy-zenhei.ttc")
if not os.path.exists(FONT):   # V4：字体沿用 14_V3写实增强版/公共资源/fonts，不重复提交
    FONT = os.path.join(os.path.dirname(os.path.dirname(ROOT)), "14_V3写实增强版", "公共资源", "fonts", "wqy-zenhei.ttc")
if not os.path.exists(FONT):
    FONT = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"


# ------------------------------------------------------------------ basics
def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]


def rgba(h, a=1.0):
    return (*srgb(h), a)


def collection(name, parent=None):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in [x.name for x in (parent or bpy.context.scene.collection).children]:
        (parent or bpy.context.scene.collection).children.link(c)
    return c


class NB:
    """Small node-building helper for one material."""

    def __init__(self, name):
        self.m = bpy.data.materials.new(name)
        try:
            self.m.use_nodes = True
        except Exception:
            pass
        self.nt = self.m.node_tree
        self.N, self.L = self.nt.nodes, self.nt.links
        self.bsdf = self.N.get("Principled BSDF")
        self.out = self.N.get("Material Output")

    def node(self, t, **props):
        n = self.N.new(t)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.L.new(a, b)

    def set(self, sock, v):
        if isinstance(v, (int, float)):
            sock.default_value = v
        elif isinstance(v, (tuple, list)):
            sock.default_value = v
        else:
            self.L.new(v, sock)

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, s in enumerate((a, b, c)):
            if s is not None:
                self.set(n.inputs[i], s)
        return n.outputs[0]

    def mix(self, fac, a, b):
        n = self.node("ShaderNodeMix", data_type="RGBA")
        self.set(n.inputs["Factor"], fac)
        self.set(n.inputs[6], a if not isinstance(a, str) else rgba(a))
        self.set(n.inputs[7], b if not isinstance(b, str) else rgba(b))
        return n.outputs[2]

    def mixf(self, fac, a, b):
        n = self.node("ShaderNodeMix", data_type="FLOAT")
        self.set(n.inputs["Factor"], fac)
        self.set(n.inputs[2], a)
        self.set(n.inputs[3], b)
        return n.outputs[0]

    def noise(self, vec, scale, detail=4.0, rough=0.55):
        n = self.node("ShaderNodeTexNoise")
        if vec is not None:
            self.link(vec, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        return n.outputs["Fac"]

    def coords(self, kind="Object"):
        return self.node("ShaderNodeTexCoord").outputs[kind]

    def xyz(self, vec):
        n = self.node("ShaderNodeSeparateXYZ")
        self.link(vec, n.inputs[0])
        return n.outputs

    def combine(self, x, y, z=0.0):
        n = self.node("ShaderNodeCombineXYZ")
        for i, s in enumerate((x, y, z)):
            self.set(n.inputs[i], s)
        return n.outputs[0]

    def bump(self, height, strength=0.3, dist=0.05, normal=None):
        n = self.node("ShaderNodeBump")
        n.inputs["Strength"].default_value = strength
        n.inputs["Distance"].default_value = dist
        self.link(height, n.inputs["Height"])
        if normal is not None:
            self.link(normal, n.inputs["Normal"])
        return n.outputs[0]

    def ramp(self, fac, a, b):
        return self.mix(fac, a, b)

    def principled(self, color=None, rough=None, metal=None, normal=None, spec=None, alpha=None, emit=None,
                   emit_strength=None):
        b = self.bsdf
        if color is not None:
            self.set(b.inputs["Base Color"], rgba(color) if isinstance(color, str) else color)
        if rough is not None:
            self.set(b.inputs["Roughness"], rough)
        if metal is not None:
            self.set(b.inputs["Metallic"], metal)
        if normal is not None:
            self.link(normal, b.inputs["Normal"])
        if spec is not None:
            self.set(b.inputs["Specular IOR Level"], spec)
        if alpha is not None:
            self.set(b.inputs["Alpha"], alpha)
        if emit is not None:
            self.set(b.inputs["Emission Color"], rgba(emit) if isinstance(emit, str) else emit)
            b.inputs["Emission Strength"].default_value = emit_strength or 1.0
        return self.m


_cache = {}


def cached(key, fn):
    if key not in _cache:
        _cache[key] = fn()
    return _cache[key]


# ------------------------------------------------------------------ materials
def plain(name, color, rough=0.7, metal=0.0, noise=0.08, scale=3.0, bump=0.0):
    """Base colour with gentle grime variation (no flat plastic look)."""
    def make():
        b = NB(name)
        co = b.coords()
        n1 = b.noise(co, scale, 6, 0.6)
        n2 = b.noise(co, scale * 9, 3, 0.5)
        dark = b.math("MULTIPLY", b.math("SUBTRACT", n1, 0.5), noise * 2)
        base = rgba(color)
        col = b.mix(b.math("ADD", dark, 0.5, clamp=True), [c * (1 - noise) for c in base[:3]] + [1],
                    [min(1, c * (1 + noise)) for c in base[:3]] + [1])
        nrm = b.bump(n2, bump, 0.02) if bump else None
        return b.principled(col, b.mixf(n2, rough - 0.08, rough + 0.08), metal, nrm)
    return cached(("plain", name, color, rough, metal, noise, scale, bump), make)


def emissive(name, color, strength=3.0):
    def make():
        b = NB(name)
        return b.principled(color, 0.4, 0.0, emit=color, emit_strength=strength)
    return cached(("emit", name, color, strength), make)


def glass(name="glass", tint="#3e5664", rough=0.04, mullion=None, cell=(1.5, 3.6), frame="#6d7378"):
    """Reflective curtain-wall glass; optional mullion grid (cell = [horizontal, vertical] m)."""
    def make():
        b = NB(name)
        b.principled(tint, rough, 0.0, spec=0.9)
        if mullion:
            co = b.node("ShaderNodeNewGeometry").outputs["Position"]
            nr = b.node("ShaderNodeNewGeometry").outputs["Normal"]
            P, Nn = b.xyz(co), b.xyz(nr)
            u = b.math("SUBTRACT", b.math("MULTIPLY", Nn[0], P[1]), b.math("MULTIPLY", Nn[1], P[0]))
            fu = b.math("FRACT", b.math("DIVIDE", u, cell[0]))
            fz = b.math("FRACT", b.math("DIVIDE", P[2], cell[1]))
            mu = b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fu, 0.5)), 0.5 - mullion / cell[0])
            mz = b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fz, 0.5)), 0.5 - mullion / cell[1])
            isg = b.math("MULTIPLY", mu, mz)
            # slight per-pane tint variation, as real curtain walls have
            cell_id = b.combine(b.math("FLOOR", b.math("DIVIDE", u, cell[0])),
                                b.math("FLOOR", b.math("DIVIDE", P[2], cell[1])))
            wn = b.node("ShaderNodeTexWhiteNoise", noise_dimensions="2D")
            b.link(cell_id, wn.inputs["Vector"])
            t = rgba(tint)
            pane = b.mix(wn.outputs["Value"], [c * 0.75 for c in t[:3]] + [1], [min(1, c * 1.35) for c in t[:3]] + [1])
            b.link(b.mix(isg, frame, pane), b.bsdf.inputs["Base Color"])
            b.link(b.mixf(isg, 0.45, rough), b.bsdf.inputs["Roughness"])
            b.link(b.mixf(isg, 0.6, 0.0), b.bsdf.inputs["Metallic"])
            b.link(b.bump(isg, 0.4, 0.05), b.bsdf.inputs["Normal"])
        return b.m
    return cached(("glass", name, tint, rough, mullion, cell, frame), make)


def facade(name, floor_h=3.6, cell=3.4, win=(0.2, 0.8), winz=(0.28, 0.84), wall=None, glass_c="#24333d",
           frame="#55595d", band=None, ground_floor=0.0, recess=0.08):
    """Facade with punched windows: frames, sills, recess bump, varied glass (some with curtains).

    Wall colour comes from the object's custom property 'wall' (RGB, linear) when `wall` is None,
    so one material can serve many buildings of different colours.
    """
    def make():
        b = NB(name)
        geo = b.node("ShaderNodeNewGeometry")
        P, Nn = b.xyz(geo.outputs["Position"]), b.xyz(geo.outputs["Normal"])
        u = b.math("SUBTRACT", b.math("MULTIPLY", Nn[0], P[1]), b.math("MULTIPLY", Nn[1], P[0]))
        z = P[2]
        fu = b.math("FRACT", b.math("DIVIDE", u, cell))
        fz = b.math("FRACT", b.math("DIVIDE", z, floor_h))
        vert = b.math("LESS_THAN", b.math("ABSOLUTE", Nn[2]), 0.5)

        def box(lo, hi, f):
            return b.math("MULTIPLY", b.math("GREATER_THAN", f, lo), b.math("LESS_THAN", f, hi))
        fr = 0.06  # frame width as fraction
        outer = b.math("MULTIPLY", box(win[0], win[1], fu), box(winz[0], winz[1], fz))
        inner = b.math("MULTIPLY", box(win[0] + fr * 0.5, win[1] - fr * 0.5, fu),
                       box(winz[0] + fr, winz[1] - fr, fz))
        above = b.math("GREATER_THAN", z, ground_floor)
        outer = b.math("MULTIPLY", b.math("MULTIPLY", outer, vert), above)
        inner = b.math("MULTIPLY", inner, outer)
        sill = b.math("MULTIPLY", b.math("MULTIPLY", box(win[0] - 0.02, win[1] + 0.02, fu),
                                         box(winz[0] - 0.05, winz[0], fz)), vert)
        # wall colour: attribute or constant, with vertical rain streaks and darker plinth
        if wall is None:
            at = b.node("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="wall")
            wcol = at.outputs["Color"]
        else:
            wcol = rgba(wall)
        streak_v = b.combine(b.math("MULTIPLY", u, 1.5), b.math("MULTIPLY", z, 0.12), 0)
        streak = b.noise(streak_v, 2.0, 3, 0.5)
        grime = b.math("MULTIPLY", b.math("SUBTRACT", streak, 0.45), 0.35, clamp=False)
        dark = b.mix(b.math("ADD", grime, 0.0, clamp=True), wcol, [0.35, 0.33, 0.30, 1])
        plinth = b.math("LESS_THAN", z, 1.0)
        wallc = b.mix(b.math("MULTIPLY", plinth, 0.25), dark, [0.25, 0.25, 0.25, 1])
        if band:
            bz = box(band[0], band[1], fz)
            wallc = b.mix(b.math("MULTIPLY", bz, vert), wallc, rgba(band[2]))
        # glass: per-window random tone, some lit curtains
        cid = b.combine(b.math("FLOOR", b.math("DIVIDE", u, cell)), b.math("FLOOR", b.math("DIVIDE", z, floor_h)))
        wn = b.node("ShaderNodeTexWhiteNoise", noise_dimensions="3D")
        at2 = b.node("ShaderNodeObjectInfo")
        b.link(b.node("ShaderNodeVectorMath", operation="ADD").outputs[0], wn.inputs["Vector"]) if False else None
        vm = b.node("ShaderNodeVectorMath", operation="ADD")
        b.link(cid, vm.inputs[0])
        b.link(b.combine(0, 0, at2.outputs["Random"]), vm.inputs[1])
        b.link(vm.outputs[0], wn.inputs["Vector"])
        r = wn.outputs["Value"]
        g = rgba(glass_c)
        gl = b.mix(r, [c * 0.45 for c in g[:3]] + [1], [min(1, c * 1.4) for c in g[:3]] + [1])
        curtain = b.math("GREATER_THAN", r, 0.82)
        gl = b.mix(b.math("MULTIPLY", curtain, 0.45), gl, rgba("#a89f8c"))
        col = b.mix(sill, wallc, rgba("#d9d6cf"))
        col = b.mix(outer, col, rgba(frame))
        col = b.mix(inner, col, gl)
        b.link(col, b.bsdf.inputs["Base Color"])
        rough_w = b.mixf(b.noise(None, 8, 2), 0.7, 0.9)
        rr = b.mixf(outer, rough_w, 0.4)
        rr = b.mixf(inner, rr, 0.12)
        b.link(rr, b.bsdf.inputs["Roughness"])
        b.link(b.mixf(inner, 0.5, 0.6), b.bsdf.inputs["Specular IOR Level"])
        h = b.math("SUBTRACT", 0.0, b.math("MULTIPLY", outer, recess))
        b.link(b.bump(h, 1.0, 1.0), b.bsdf.inputs["Normal"])
        return b.m
    return cached(("facade", name, floor_h, cell, win, winz, wall, glass_c, frame, band, ground_floor), make)


def stone_panels(name, color, w=1.2, h=0.6, joint=0.012, var=0.06, rough=0.55, speck=0.0):
    """Cladding in panels (granite / stone / tile): joints, per-panel tone, optional speckle."""
    def make():
        b = NB(name)
        geo = b.node("ShaderNodeNewGeometry")
        P, Nn = b.xyz(geo.outputs["Position"]), b.xyz(geo.outputs["Normal"])
        vert = b.math("LESS_THAN", b.math("ABSOLUTE", Nn[2]), 0.5)
        u = b.math("SUBTRACT", b.math("MULTIPLY", Nn[0], P[1]), b.math("MULTIPLY", Nn[1], P[0]))
        # on horizontal faces use x/y; on walls use u/z
        a1 = b.mixf(vert, P[0], u)
        a2 = b.mixf(vert, P[1], P[2])
        fa = b.math("FRACT", b.math("DIVIDE", a1, w))
        fb = b.math("FRACT", b.math("DIVIDE", a2, h))
        ja = b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fa, 0.5)), 0.5 - joint / w)
        jb = b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fb, 0.5)), 0.5 - joint / h)
        panel = b.math("MULTIPLY", ja, jb)
        cid = b.combine(b.math("FLOOR", b.math("DIVIDE", a1, w)), b.math("FLOOR", b.math("DIVIDE", a2, h)))
        wn = b.node("ShaderNodeTexWhiteNoise", noise_dimensions="2D")
        b.link(cid, wn.inputs["Vector"])
        c = rgba(color)
        col = b.mix(wn.outputs["Value"], [x * (1 - var) for x in c[:3]] + [1], [min(1, x * (1 + var)) for x in c[:3]] + [1])
        if speck:
            sp = b.noise(b.coords(), 180, 2, 0.5)
            col = b.mix(b.math("MULTIPLY", b.math("GREATER_THAN", sp, 0.62), speck), col, [0.05, 0.05, 0.05, 1])
        n2 = b.noise(b.coords(), 2.5, 5, 0.6)
        col = b.mix(b.math("MULTIPLY", b.math("SUBTRACT", n2, 0.5), 0.4, clamp=True), col, [0.3, 0.3, 0.28, 1])
        col = b.mix(panel, [x * 0.55 for x in c[:3]] + [1], col)
        b.link(col, b.bsdf.inputs["Base Color"])
        b.link(b.mixf(panel, 0.85, rough), b.bsdf.inputs["Roughness"])
        b.link(b.bump(panel, 0.5, 0.01), b.bsdf.inputs["Normal"])
        return b.m
    return cached(("stone", name, color, w, h, joint, var, rough, speck), make)


def grass(name="grass", c1="#3a5622", c2="#53652a", c3="#76733f"):
    def make():
        b = NB(name)
        co = b.coords()
        n_big = b.noise(co, 0.012, 4, 0.6)
        n_mid = b.noise(co, 0.15, 5, 0.6)
        n_fine = b.noise(co, 6.0, 2, 0.5)
        col = b.mix(n_mid, c1, c2)
        col = b.mix(b.math("MULTIPLY", b.math("SUBTRACT", n_big, 0.45), 2.2, clamp=True), col, rgba(c3))
        col = b.mix(b.math("MULTIPLY", n_fine, 0.35), col, rgba("#3e5f22"))
        return b.principled(col, 0.95, 0.0, b.bump(b.noise(co, 25, 3), 0.35, 0.05), spec=0.3)
    return cached(("grass", name), make)


def asphalt(name="asphalt", base="#3a3c3e"):
    def make():
        b = NB(name)
        co = b.coords()
        n1 = b.noise(co, 0.05, 4, 0.6)
        n2 = b.noise(co, 30, 2, 0.6)
        col = b.mix(n1, rgba(base), rgba("#4a4b4c"))
        col = b.mix(b.math("MULTIPLY", b.math("GREATER_THAN", n2, 0.66), 0.5), col, rgba("#6b6a66"))
        return b.principled(col, b.mixf(n1, 0.8, 0.95), 0.0, b.bump(n2, 0.25, 0.02))
    return cached(("asphalt", name, base), make)


def paving(name, c1="#a9a397", c2="#958f84", mortar="#7b766d", w=0.6, h=0.3, scale=1.0):
    def make():
        b = NB(name)
        co = b.coords()
        br = b.node("ShaderNodeTexBrick")
        b.link(co, br.inputs["Vector"])
        br.inputs["Color1"].default_value = rgba(c1)
        br.inputs["Color2"].default_value = rgba(c2)
        br.inputs["Mortar"].default_value = rgba(mortar)
        br.inputs["Scale"].default_value = scale
        br.inputs["Mortar Size"].default_value = 0.008
        br.inputs["Brick Width"].default_value = w
        br.inputs["Row Height"].default_value = h
        br.offset = 0.5
        n = b.noise(co, 0.08, 4, 0.6)
        col = b.mix(b.math("MULTIPLY", b.math("SUBTRACT", n, 0.4), 0.6, clamp=True), br.outputs["Color"], rgba("#6f6a60"))
        return b.principled(col, 0.85, 0.0, b.bump(br.outputs["Fac"], 0.3, 0.01))
    return cached(("paving", name, c1, c2, mortar, w, h, scale), make)


def water(name="water"):
    def make():
        b = NB(name)
        co = b.coords()
        n = b.noise(co, 0.6, 3, 0.5)
        return b.principled("#1f3a44", 0.03, 0.0, b.bump(n, 0.15, 0.05), spec=1.0)
    return cached(("water", name), make)


def rubber(name, color):
    def make():
        b = NB(name)
        co = b.coords()
        n = b.noise(co, 40, 2, 0.6)
        n2 = b.noise(co, 0.2, 3, 0.6)
        c = rgba(color)
        col = b.mix(n2, [x * 0.85 for x in c[:3]] + [1], [min(1, x * 1.1) for x in c[:3]] + [1])
        return b.principled(col, 0.9, 0.0, b.bump(n, 0.2, 0.01))
    return cached(("rubber", name, color), make)


def turf(name="turf", c1="#3f7f34", c2="#4e9440", stripe=6.0, axis=0):
    """Mown sports field: alternating stripes."""
    def make():
        b = NB(name)
        co = b.coords()
        x = b.xyz(co)[axis]
        s = b.math("GREATER_THAN", b.math("FRACT", b.math("DIVIDE", x, stripe * 2)), 0.5)
        col = b.mix(s, c1, c2)
        n = b.noise(co, 0.3, 4, 0.6)
        col = b.mix(b.math("MULTIPLY", n, 0.2), col, rgba("#2f5f26"))
        return b.principled(col, 0.95, 0.0, b.bump(b.noise(co, 30, 2), 0.2, 0.02))
    return cached(("turf", name, c1, c2, stripe, axis), make)


def metal(name, color="#5a5e62", rough=0.35, m=0.8):
    return plain(name, color, rough, m, noise=0.04, scale=4)


def roof_mat(name="roof", color="#8c8b86"):
    """V3 flat roof: concrete pavers (0.5 m) laid in zones of slightly different age, rain stains and
    darker wet patches toward the drains; walls and parapets keep their own materials."""
    def make():
        b = NB(name)
        P = b.xyz(b.node("ShaderNodeTexCoord").outputs["Object"])
        fx = b.math("FRACT", b.math("DIVIDE", P[0], 0.5))
        fy = b.math("FRACT", b.math("DIVIDE", P[1], 0.5))
        joint = b.math("MULTIPLY", b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fx, 0.5)), 0.47),
                       b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fy, 0.5)), 0.47))
        zone = b.node("ShaderNodeTexVoronoi")
        zone.inputs["Scale"].default_value = 0.06
        b.link(b.coords(), zone.inputs["Vector"])
        c = rgba(color)
        col = b.mix(zone.outputs["Distance"], [x * 0.82 for x in c[:3]] + [1], [min(1, x * 1.12) for x in c[:3]] + [1])
        st = b.noise(b.coords(), 0.25, 6, 0.65)
        col = b.mix(b.math("MULTIPLY", b.math("SUBTRACT", st, 0.48), 1.4, clamp=True), col, rgba("#4f4d49"))
        col = b.mix(joint, [x * 0.6 for x in c[:3]] + [1], col)
        b.link(col, b.bsdf.inputs["Base Color"])
        b.link(b.mixf(st, 0.75, 0.95), b.bsdf.inputs["Roughness"])
        b.link(b.bump(joint, 0.25, 0.01), b.bsdf.inputs["Normal"])
        return b.m
    return cached(("roof_v3", name, color), make)


def image_mat(name, path, rough=0.9, desat=0.0, gain=1.0, mirror=False):
    """Image on UVs (used for the satellite ground outside the campus)."""
    def make():
        b = NB(name)
        img = bpy.data.images.load(path, check_existing=True)
        tex = b.node("ShaderNodeTexImage")
        tex.image = img
        tex.interpolation = "Cubic"
        if mirror:
            tex.extension = "MIRROR"
        hs = b.node("ShaderNodeHueSaturation")
        hs.inputs["Saturation"].default_value = 1 - desat
        hs.inputs["Value"].default_value = gain
        b.link(tex.outputs["Color"], hs.inputs["Color"])
        b.link(hs.outputs["Color"], b.bsdf.inputs["Base Color"])
        b.bsdf.inputs["Roughness"].default_value = rough
        b.bsdf.inputs["Specular IOR Level"].default_value = 0.2
        return b.m
    return cached(("img", name, path, rough, desat, gain, mirror), make)


# ------------------------------------------------------------------ mesh helpers
def mesh_obj(name, verts, faces, mats, coll, mat_idx=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    for m in mats:
        me.materials.append(m)
    if mat_idx:
        for p, i in zip(me.polygons, mat_idx):
            p.material_index = i
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def box(coll, name, x0, y0, z0, x1, y1, z1, m, top=None):
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    mats = [m] + ([top] if top else [])
    idx = [1 if top else 0, 1 if top else 0, 0, 0, 0, 0]
    return mesh_obj(name, v, f, mats, coll, idx)


def cyl(coll, name, x, y, z0, z1, r, m, seg=16, r_top=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r if r_top is None else r_top,
                          depth=z1 - z0, matrix=Matrix.Translation((x, y, (z0 + z1) / 2)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def smooth(ob):
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def text_obj(coll, body, loc, size, m, rot=(90, 0, 0), name="text", extrude=0.04, align="CENTER", font=FONT,
             spacing=1.0):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.font = bpy.data.fonts.load(font, check_existing=True)
    cu.size = size
    cu.align_x = align
    cu.align_y = "CENTER"
    cu.extrude = extrude
    cu.space_character = spacing
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = tuple(math.radians(a) for a in rot)
    cu.materials.append(m)
    return ob


# ------------------------------------------------------------------ trees
def _leaf_texture(path, base, seed, n=900):
    """RGBA leaf-cluster card: many small leaves, darker inside, transparent around."""
    r = random.Random(seed)
    S = 512
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    bc = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    cx = cy = S / 2
    for k in range(n):
        a = r.uniform(0, 2 * math.pi)
        lobe = 0.72 + 0.28 * math.sin(3 * a + seed) * math.cos(5 * a)   # irregular clump outline
        rad = S * 0.46 * lobe * math.sqrt(r.random())
        x, y = cx + rad * math.cos(a), cy + rad * math.sin(a)
        L = r.uniform(14, 26)
        W = L * r.uniform(0.38, 0.55)
        ang = r.uniform(0, 2 * math.pi)
        shade = r.uniform(0.55, 1.25) * (1.05 - 0.4 * rad / (S * 0.46))
        col = tuple(max(0, min(255, int(c * shade + r.uniform(-12, 12)))) for c in bc) + (255,)
        pts = []
        for t in range(10):
            th = 2 * math.pi * t / 10
            px, py = L / 2 * math.cos(th), W / 2 * math.sin(th) * (1 - 0.3 * math.cos(th))
            pts.append((x + px * math.cos(ang) - py * math.sin(ang), y + px * math.sin(ang) + py * math.cos(ang)))
        d.polygon(pts, fill=col)
    # a few twigs
    for k in range(10):
        a = r.uniform(0, 2 * math.pi)
        d.line([(cx, cy), (cx + S * 0.4 * math.cos(a), cy + S * 0.4 * math.sin(a))], fill=(70, 55, 40, 255), width=3)
    im = im.filter(ImageFilter.SMOOTH)
    im.save(path)
    return path


def leaf_mat(name, base, seed):
    def make():
        os.makedirs(TEXDIR, exist_ok=True)
        p = _leaf_texture(os.path.join(TEXDIR, f"{name}.png"), base, seed)
        b = NB(name)
        img = bpy.data.images.load(p)
        img.pack()
        tex = b.node("ShaderNodeTexImage")
        tex.image = img
        uv = b.coords("UV")
        b.link(uv, tex.inputs["Vector"])
        # per-tree tint variation
        oi = b.node("ShaderNodeObjectInfo")
        col = b.mix(b.math("MULTIPLY", oi.outputs["Random"], 0.35), tex.outputs["Color"], rgba("#9a9a40"))
        b.link(col, b.bsdf.inputs["Base Color"])
        b.link(tex.outputs["Alpha"], b.bsdf.inputs["Alpha"])
        b.bsdf.inputs["Roughness"].default_value = 0.6
        b.bsdf.inputs["Specular IOR Level"].default_value = 0.35
        # translucency: light through the leaves
        b.bsdf.inputs["Subsurface Weight"].default_value = 0.0
        tr = b.node("ShaderNodeBsdfTranslucent")
        b.link(col, tr.inputs["Color"])
        tp = b.node("ShaderNodeBsdfTransparent")
        ms = b.node("ShaderNodeMixShader")
        ms.inputs[0].default_value = 0.25
        b.link(b.bsdf.outputs[0], ms.inputs[1])
        b.link(tr.outputs[0], ms.inputs[2])
        ma = b.node("ShaderNodeMixShader")
        b.link(tex.outputs["Alpha"], ma.inputs[0])
        b.link(tp.outputs[0], ma.inputs[1])
        b.link(ms.outputs[0], ma.inputs[2])
        b.link(ma.outputs[0], b.out.inputs["Surface"])
        return b.m
    return cached(("leaf", name, base, seed), make)


def bark_mat():
    return plain("bark", "#5a4a3c", 0.9, 0, noise=0.2, scale=8, bump=0.4)


def _card(verts, faces, uvs, c, size, normal):
    n = Vector(normal).normalized()
    t = n.cross(Vector((0, 0, 1)))
    if t.length < 1e-3:
        t = Vector((1, 0, 0))
    t.normalize()
    bt = n.cross(t)
    rot = Matrix.Rotation(rng.uniform(0, 6.28), 3, n)
    t, bt = rot @ t, rot @ bt
    h = size / 2
    base = len(verts)
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        verts.append(Vector(c) + t * sx * h + bt * sy * h)
    faces.append([base, base + 1, base + 2, base + 3])
    uvs += [(0, 0), (1, 0), (1, 1), (0, 1)]


def make_tree(name, kind, leaf_m, coll, seed=0):
    """Tree prototype mesh: tapered trunk, a few limbs, a crown of leaf cards."""
    r = random.Random(seed)
    verts, faces, uvs = [], [], []
    bm = bmesh.new()
    if kind == "broad":      # 香樟 / camphor-like, wide round crown
        H, cz, rx, rz, n, card, tr = 3.2, 6.6, 4.2, 3.4, 420, 1.6, 0.32
    elif kind == "oval":     # 银杏 / 杨树, taller narrow crown
        H, cz, rx, rz, n, card, tr = 4.5, 9.0, 2.6, 5.2, 380, 1.5, 0.28
    elif kind == "young":    # newly planted street tree
        H, cz, rx, rz, n, card, tr = 2.6, 4.8, 2.0, 2.0, 170, 1.3, 0.16
    elif kind == "pine":     # 雪松 / cedar, conical evergreen
        H, cz, rx, rz, n, card, tr = 1.2, 6.0, 3.2, 6.0, 420, 1.4, 0.3
    else:                    # shrub ball
        H, cz, rx, rz, n, card, tr = 0.0, 0.9, 1.1, 0.8, 45, 1.0, 0.0
    if tr:
        top = cz + (rz * 0.7 if kind == "pine" else 0)
        bmesh.ops.create_cone(bm, cap_ends=False, segments=7, radius1=tr, radius2=tr * 0.35, depth=top,
                              matrix=Matrix.Translation((0, 0, top / 2)))
        for k in range(4 if kind != "pine" else 0):
            a = r.uniform(0, 6.28)
            L = rx * 0.8
            m = (Matrix.Translation((0, 0, H + r.uniform(0, 1.5))) @ Matrix.Rotation(a, 4, "Z")
                 @ Matrix.Rotation(math.radians(r.uniform(35, 60)), 4, "Y") @ Matrix.Translation((0, 0, L / 2)))
            bmesh.ops.create_cone(bm, cap_ends=False, segments=5, radius1=tr * 0.45, radius2=tr * 0.12, depth=L, matrix=m)
    for k in range(n):
        while True:
            x, y, zz = r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(-1, 1)
            d2 = x * x + y * y + zz * zz
            if kind == "pine":
                # cone: radius shrinks with height
                hh = (zz + 1) / 2
                if x * x + y * y < (1 - hh) ** 2 and r.random() < 0.9:
                    break
            elif 0.35 < d2 <= 1.0:
                break
        c = (x * rx, y * rx, cz + zz * rz)
        _card(verts, faces, uvs, c, card * r.uniform(0.8, 1.2),
              (x + r.uniform(-.5, .5), y + r.uniform(-.5, .5), zz + 0.6 + r.uniform(-.5, .5)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    nb = len(me.vertices)
    nf_trunk = len(me.polygons)
    me.vertices.add(len(verts))
    for i, v in enumerate(verts):
        me.vertices[nb + i].co = v
    loops = []
    for f in faces:
        loops += [nb + i for i in f]
    l0 = len(me.loops)
    p0 = len(me.polygons)
    me.loops.add(len(loops))
    me.polygons.add(len(faces))
    for i, vi in enumerate(loops):
        me.loops[l0 + i].vertex_index = vi
    for i in range(len(faces)):
        me.polygons[p0 + i].loop_start = l0 + i * 4
        me.polygons[p0 + i].material_index = 1
    me.update(calc_edges=True)
    uvl = me.uv_layers.new(name="UVMap")
    for i, uv in enumerate(uvs):
        uvl.data[l0 + i].uv = uv
    me.materials.append(bark_mat())
    me.materials.append(leaf_m)
    for p in me.polygons[:nf_trunk]:
        p.use_smooth = True
    return me


def tree_set(coll):
    leaves = {
        "g1": leaf_mat("leaf_g1", "#3d6b2a", 1),
        "g2": leaf_mat("leaf_g2", "#557f2f", 2),
        "g3": leaf_mat("leaf_g3", "#2e5426", 3),
        "y1": leaf_mat("leaf_y1", "#7d8a35", 4),
    }
    protos = {
        "broad": [make_tree(f"broad{i}", "broad", leaves[k], coll, 10 + i) for i, k in enumerate(["g1", "g2", "g1"])],
        "oval": [make_tree(f"oval{i}", "oval", leaves[k], coll, 20 + i) for i, k in enumerate(["g2", "y1"])],
        "young": [make_tree(f"young{i}", "young", leaves[k], coll, 30 + i) for i, k in enumerate(["g2", "g1"])],
        "pine": [make_tree("pine0", "pine", leaves["g3"], coll, 40)],
        "shrub": [make_tree(f"shrub{i}", "shrub", leaves[k], coll, 50 + i) for i, k in enumerate(["g1", "g3"])],
    }
    return protos


def place(protos, kind, pts, coll, scale=(0.85, 1.2), name="tree"):
    n = 0
    for x, y in pts:
        me = rng.choice(protos[kind])
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        s = rng.uniform(*scale)
        ob.scale = (s, s, s * rng.uniform(0.9, 1.12))
        ob.rotation_euler.z = rng.uniform(0, 6.28)
        ob.location = (x, y, 0)
        n += 1
    return n


# ------------------------------------------------------------------ street furniture
def lamp_mesh():
    def make():
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=0.12, radius2=0.07, depth=8,
                              matrix=Matrix.Translation((0, 0, 4)))
        bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation((0.7, 0, 8.0)) @ Matrix.Diagonal((1.6, 0.08, 0.08, 1)))
        nf = len(bm.faces)
        bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation((1.35, 0, 7.92)) @ Matrix.Diagonal((0.7, 0.3, 0.14, 1)))
        me = bpy.data.meshes.new("lamp")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(metal("lamp_metal", "#4a4f55", 0.4, 0.7))
        me.materials.append(plain("lamp_head", "#d8d8d2", 0.3))
        for i, p in enumerate(me.polygons):
            p.material_index = 0 if i < nf else 1
        return me
    return cached(("lampmesh",), make)


def lamps_along(line, spacing, offset, coll, start=0.0):
    """Lamps along a shapely LineString at a side offset, arm pointing toward the road."""
    me = lamp_mesh()
    n = 0
    for side in (offset, -offset):
        l2 = line.offset_curve(side)
        d = spacing / 2 + start
        while d < l2.length:
            p = l2.interpolate(d)
            q = l2.interpolate(min(l2.length, d + 0.5))
            ang = math.atan2(q.y - p.y, q.x - p.x)
            ob = bpy.data.objects.new("lamp", me)
            coll.objects.link(ob)
            ob.location = (p.x, p.y, 0)
            ob.rotation_euler.z = ang + (-math.pi / 2 if side > 0 else math.pi / 2)
            d += spacing
            n += 1
    return n


# ------------------------------------------------------------------ world
def sun_and_sky(azimuth, elevation, strength=1.0, sun_energy=4.5, haze=0.25):
    sc = bpy.context.scene
    world = bpy.data.worlds.new("sky")
    sc.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = False
    sky.sun_elevation = math.radians(elevation)
    sky.sun_rotation = math.radians(azimuth)      # measured: equals compass azimuth (0 = north, 90 = east)
    sky.altitude = 50
    sky.air_density = 1.0
    sky.aerosol_density = 0.5 + haze * 2
    sky.ozone_density = 2.5
    nt.links.new(sky.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = strength
    sd = bpy.data.lights.new("sun", "SUN")
    sd.energy = sun_energy
    sd.angle = math.radians(0.8)
    sd.color = (1.0, 0.94, 0.86)
    sun = bpy.data.objects.new("sun", sd)
    sc.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(90 - elevation), 0, math.radians(180 - azimuth))
    world.mist_settings.start = 150
    world.mist_settings.depth = 2600
    world.mist_settings.falloff = "QUADRATIC"
    return sun


def haze_compositor(color="#b4c3cf", amount=0.3):
    sc = bpy.context.scene
    sc.view_layers[0].use_pass_mist = True
    sc.render.compositor_device = "CPU"   # GPU compositing needs EGL, which this machine lacks
    ng = bpy.data.node_groups.new("haze", "CompositorNodeTree")
    sc.compositing_node_group = ng
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    out = ng.nodes.new("NodeGroupOutput")
    mth = ng.nodes.new("ShaderNodeMath")
    mth.operation = "MULTIPLY"
    mth.inputs[1].default_value = amount
    ng.links.new(rl.outputs["Mist"], mth.inputs[0])
    mx = ng.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    ng.links.new(mth.outputs[0], mx.inputs["Factor"])
    ng.links.new(rl.outputs["Image"], mx.inputs[6])
    mx.inputs[7].default_value = rgba(color)
    ng.links.new(mx.outputs[2], out.inputs[0])
    return ng


def render_settings(samples=64, res=(1920, 1080), exposure=-1.0, look="AgX - Medium High Contrast"):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.03
    sc.cycles.use_denoising = True
    sc.cycles.use_animated_seed = False   # 动画逐帧同一噪点种子，降噪后不闪
    sc.cycles.max_bounces = 4
    sc.cycles.diffuse_bounces = 2
    sc.cycles.glossy_bounces = 2
    sc.cycles.transmission_bounces = 2
    sc.cycles.transparent_max_bounces = 48
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = False
    sc.cycles.blur_glossy = 1.0
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = look
    except Exception:
        pass
    sc.view_settings.exposure = exposure
    sc.render.image_settings.file_format = "PNG"

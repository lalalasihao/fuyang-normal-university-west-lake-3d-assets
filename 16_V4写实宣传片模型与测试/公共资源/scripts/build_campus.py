"""Build a stylised 3D campus in Blender from a layout JSON and render a fly-around.

Usage:
  python build_campus.py layout.json OUTDIR [--frames N] [--res 1280x720] [--samples 24]
                         [--still FRAME] [--no-render]

Layout JSON (all units metres, x east, y north):
{
  "buildings": [{"name": "图书馆", "label": true, "footprint": [[x,y],...],
                  "floors": 6, "floor_h": 3.6, "wall": "#d9cbb5", "glass": "#3d5566",
                  "roof": "flat|gable|hip", "roof_color": "#777777", "roof_h": 4,
                  "windows": true, "base": 0}],
  "roads":   [{"pts": [[x,y],...], "width": 8}],
  "plazas":  [[[x,y],...]],          paved areas
  "lawns":   [[[x,y],...]],
  "water":   [[[x,y],...]],
  "tracks":  [{"center": [x,y], "angle": 0}],        standard 400 m track
  "trees":   {"rows": [{"pts": [[x,y],...], "spacing": 9, "offset": 7}],
              "clusters": [{"poly": [[x,y],...], "count": 40}],
              "points": [[x,y],...]},
  "gates":   [{"center": [x,y], "angle": 0, "width": 30, "height": 12, "name": "校门"}],
  "camera":  {"center": [x,y], "radius": 700, "height": 380, "turn": 1.0,
              "zoom": 0.8, "target_z": 0}
}
"""
import argparse
import json
import math
import os
import random
import sys

import bpy
import bmesh  # noqa: E402 (needs bpy first)
import shapely
from mathutils import Vector
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

FONT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts", "wqy-zenhei.ttc")
if not os.path.exists(FONT):   # V4：字体沿用 14_V3写实增强版/公共资源/fonts
    FONT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
                        "14_V3写实增强版", "公共资源", "fonts", "wqy-zenhei.ttc")
if not os.path.exists(FONT):
    FONT = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"
rng = random.Random(7)


# ---------------------------------------------------------------- helpers
def hex_rgba(h, a=1.0):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, a)


def new_mat(name, color, rough=0.8, metal=0.0, emit=None):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = hex_rgba(color)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit:
        bsdf.inputs["Emission Color"].default_value = hex_rgba(emit)
        bsdf.inputs["Emission Strength"].default_value = 1.0
    return m


_mat_cache = {}


def mat(name, color, **kw):
    key = (name, color, tuple(sorted(kw.items())))
    if key not in _mat_cache:
        _mat_cache[key] = new_mat(name, color, **kw)
    return _mat_cache[key]


def window_mat(wall, glass, floor_h, cell_u=3.4, u_lo=0.22, u_hi=0.78, z_lo=0.30, z_hi=0.82):
    """Wall colour with a procedural grid of windows on vertical faces."""
    key = ("win", wall, glass, floor_h, cell_u, u_lo, u_hi, z_lo, z_hi)
    if key in _mat_cache:
        return _mat_cache[key]
    m = bpy.data.materials.new(f"wall_{wall}_{floor_h}")
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    bsdf = N.get("Principled BSDF")
    geo = N.new("ShaderNodeNewGeometry")
    sp = N.new("ShaderNodeSeparateXYZ")
    sn = N.new("ShaderNodeSeparateXYZ")
    L.new(geo.outputs["Position"], sp.inputs[0])
    L.new(geo.outputs["Normal"], sn.inputs[0])

    def math_node(op, a, b=None, val=None):
        n = N.new("ShaderNodeMath")
        n.operation = op
        for i, src in enumerate((a, b)):
            if src is None:
                continue
            if isinstance(src, (int, float)):
                n.inputs[i].default_value = src
            else:
                L.new(src, n.inputs[i])
        return n.outputs[0]

    # u along the wall = Nx*Py - Ny*Px (exact for any vertical wall)
    u = math_node("SUBTRACT", math_node("MULTIPLY", sn.outputs[0], sp.outputs[1]),
                  math_node("MULTIPLY", sn.outputs[1], sp.outputs[0]))
    fu = math_node("FRACT", math_node("DIVIDE", u, cell_u))
    fz = math_node("FRACT", math_node("DIVIDE", sp.outputs[2], floor_h))
    wu = math_node("MULTIPLY", math_node("GREATER_THAN", fu, u_lo), math_node("LESS_THAN", fu, u_hi))
    wz = math_node("MULTIPLY", math_node("GREATER_THAN", fz, z_lo), math_node("LESS_THAN", fz, z_hi))
    vert = math_node("LESS_THAN", math_node("ABSOLUTE", sn.outputs[2]), 0.5)
    w = math_node("MULTIPLY", math_node("MULTIPLY", wu, wz), vert)

    mix = N.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    L.new(w, mix.inputs["Factor"])
    mix.inputs["A"].default_value = hex_rgba(wall)
    mix.inputs["B"].default_value = hex_rgba(glass)
    L.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    rough = N.new("ShaderNodeMapRange")
    L.new(w, rough.inputs["Value"])
    rough.inputs["To Min"].default_value = 0.85
    rough.inputs["To Max"].default_value = 0.15
    L.new(rough.outputs["Result"], bsdf.inputs["Roughness"])
    _mat_cache[key] = m
    return m


def link(obj, coll):
    coll.objects.link(obj)
    return obj


def collection(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def geom_to_mesh(geom, z, name, material, coll):
    """Flat mesh at height z from any shapely (Multi)Polygon, holes included."""
    if geom.is_empty:
        return None
    tris = shapely.constrained_delaunay_triangles(geom)
    verts, faces, index = [], [], {}
    for t in tris.geoms:
        f = []
        for x, y in list(t.exterior.coords)[:3]:
            k = (round(x, 4), round(y, 4))
            if k not in index:
                index[k] = len(verts)
                verts.append((x, y, z))
            f.append(index[k])
        faces.append(f)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if f.normal.z < 0:
            f.normal_flip()
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material)
    return link(bpy.data.objects.new(name, me), coll)


def prism(poly, z0, z1, name, wall_m, roof_m, coll):
    """Extrude a polygon (with holes) from z0 to z1: walls + flat top."""
    verts, faces, mats = [], [], []
    rings = [poly.exterior] + list(poly.interiors)
    for ring in rings:
        pts = list(ring.coords)[:-1]
        n = len(pts)
        base = len(verts)
        for x, y in pts:
            verts.append((x, y, z0))
        for x, y in pts:
            verts.append((x, y, z1))
        for i in range(n):
            j = (i + 1) % n
            faces.append([base + i, base + j, base + n + j, base + n + i])
            mats.append(0)
    tris = shapely.constrained_delaunay_triangles(poly)
    for t in tris.geoms:
        base = len(verts)
        for x, y in list(t.exterior.coords)[:3]:
            verts.append((x, y, z1))
        faces.append([base, base + 1, base + 2])
        mats.append(1)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    for p, m in zip(me.polygons, mats):
        p.material_index = m
    me.materials.append(wall_m)
    me.materials.append(roof_m)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    return link(bpy.data.objects.new(name, me), coll)


def pitched_roof(poly, z, h, kind, name, m, coll):
    """Gable or hip roof over the footprint's minimum rotated rectangle."""
    rect = poly.minimum_rotated_rectangle
    c = list(rect.exterior.coords)[:4]
    e0 = Vector((c[1][0] - c[0][0], c[1][1] - c[0][1]))
    e1 = Vector((c[2][0] - c[1][0], c[2][1] - c[1][1]))
    if e0.length < e1.length:
        c = c[1:] + c[:1]
        e0, e1 = e1, e0
    p0 = Vector((*c[0], z))
    ax = Vector((e0.x, e0.y, 0))
    ay = Vector((e1.x, e1.y, 0))
    ov = 0.6  # overhang
    axn, ayn = ax.normalized(), ay.normalized()
    a = p0 - axn * ov - ayn * ov
    L, W = ax.length + 2 * ov, ay.length + 2 * ov
    A, B = a, a + axn * L
    C, D = B + ayn * W, a + ayn * W
    inset = W / 2 if kind == "hip" else 0
    up = Vector((0, 0, h))
    R1 = a + ayn * (W / 2) + axn * inset + up
    R2 = a + ayn * (W / 2) + axn * (L - inset) + up
    verts = [A, B, C, D, R1, R2]
    faces = [[0, 1, 5, 4], [2, 3, 4, 5], [3, 0, 4], [1, 2, 5]]
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    return link(bpy.data.objects.new(name, me), coll)


def stadium(center, angle, r, straight=84.39):
    ln = LineString([(-straight / 2, 0), (straight / 2, 0)]).buffer(r, quad_segs=24)
    return shapely.affinity.translate(shapely.affinity.rotate(ln, angle, origin=(0, 0)), *center)


def label(text, loc, size, cam, coll):
    cu = bpy.data.curves.new(f"label_{text}", "FONT")
    cu.body = text
    try:
        cu.font = bpy.data.fonts.load(FONT, check_existing=True)
    except Exception as e:
        print("font load failed", e)
    cu.size = size
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = 0.6
    ob = link(bpy.data.objects.new(f"label_{text}", cu), coll)
    ob.location = loc
    ob.data.materials.append(mat("label", "#16365c", rough=0.6))
    con = ob.constraints.new("TRACK_TO")
    con.target = cam
    con.track_axis = "TRACK_Z"
    con.up_axis = "UP_Y"
    return ob


# ---------------------------------------------------------------- trees
def tree_protos(coll):
    protos = []
    trunk_m = mat("trunk", "#6b4f3a")
    for i, (col, shape) in enumerate([("#3f7a3a", "round"), ("#2f6b3a", "cone"),
                                      ("#5a8f3e", "round"), ("#3d6e2f", "round")]):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=0.35, radius2=0.25, depth=3.0,
                              matrix=__import__("mathutils").Matrix.Translation((0, 0, 1.5)))
        nt = len(bm.faces)
        if shape == "cone":
            bmesh.ops.create_cone(bm, cap_ends=True, segments=7, radius1=2.6, radius2=0, depth=7,
                                  matrix=__import__("mathutils").Matrix.Translation((0, 0, 5.5)))
        else:
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=3.0,
                                       matrix=__import__("mathutils").Matrix.Translation((0, 0, 5.0)))
        for k, f in enumerate(bm.faces):
            f.material_index = 0 if k < nt else 1
        me = bpy.data.meshes.new(f"tree{i}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(trunk_m)
        me.materials.append(mat(f"leaf{i}", col, rough=0.9))
        protos.append(me)
    return protos


def place_trees(points, protos, coll, blocked):
    n = 0
    for x, y in points:
        if blocked is not None and blocked.contains(Point(x, y)):
            continue
        me = rng.choice(protos)
        ob = link(bpy.data.objects.new("tree", me), coll)
        s = rng.uniform(0.8, 1.25)
        ob.scale = (s, s, s * rng.uniform(0.9, 1.15))
        ob.rotation_euler.z = rng.uniform(0, 6.28)
        ob.location = (x, y, 0)
        n += 1
    return n


def row_points(pts, spacing, offset):
    line = LineString(pts)
    out = []
    for side in ([offset, -offset] if offset else [0]):
        l2 = line.offset_curve(side) if side else line
        d = spacing / 2
        while d < l2.length:
            p = l2.interpolate(d)
            out.append((p.x, p.y))
            d += spacing
    return out


def cluster_points(poly, count):
    minx, miny, maxx, maxy = poly.bounds
    out, tries = [], 0
    while len(out) < count and tries < count * 50:
        tries += 1
        x, y = rng.uniform(minx, maxx), rng.uniform(miny, maxy)
        if poly.contains(Point(x, y)) and all((x - a) ** 2 + (y - b) ** 2 > 20 for a, b in out):
            out.append((x, y))
    return out


# ---------------------------------------------------------------- scene
def build(layout, frames):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    C_ground, C_bld, C_tree, C_lab = (collection(n) for n in ("ground", "buildings", "trees", "labels"))

    # ground
    allpts = []
    for b in layout.get("buildings", []):
        allpts += b["footprint"]
    for r in layout.get("roads", []):
        allpts += r["pts"]
    xs = [p[0] for p in allpts] or [0]
    ys = [p[1] for p in allpts] or [0]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    span = max(max(xs) - min(xs), max(ys) - min(ys)) + 1600
    ground = Polygon([(cx - span, cy - span), (cx + span, cy - span), (cx + span, cy + span), (cx - span, cy + span)])
    geom_to_mesh(ground, -0.05, "ground", mat("ground", layout.get("ground_color", "#7d9160"), rough=1), C_ground)

    lawns = unary_union([Polygon(p) for p in layout.get("lawns", [])])
    geom_to_mesh(lawns, 0.02, "lawns", mat("lawn", "#6f9b4c", rough=1), C_ground)
    plazas = unary_union([Polygon(p) for p in layout.get("plazas", [])])
    geom_to_mesh(plazas, 0.075, "plazas", mat("plaza", "#b9b2a6", rough=0.9), C_ground)
    roads = unary_union([LineString(r["pts"]).buffer(r.get("width", 8) / 2, cap_style="flat", join_style="round")
                         for r in layout.get("roads", [])])
    geom_to_mesh(roads, 0.06, "roads", mat("road", "#55585c", rough=0.95), C_ground)
    courts = unary_union([Polygon(p) for p in layout.get("courts", [])])
    geom_to_mesh(courts, 0.08, "courts", mat("court", "#3f8f6b", rough=0.9), C_ground)
    water = unary_union([Polygon(p) for p in layout.get("water", [])])
    if not water.is_empty:
        geom_to_mesh(water.buffer(3), 0.03, "shore", mat("shore", "#b9ae92", rough=1), C_ground)
        geom_to_mesh(water, 0.07, "water", mat("water", "#3f6f8a", rough=0.05), C_ground)

    tracks_geom = []
    for t in layout.get("tracks", []):
        c, a = t["center"], t.get("angle", 0)
        if "size" in t:  # measured outer size of the apron [width, length]
            W, L = t["size"]
            r_ap = W / 2
            st = max(0.0, L - W)
            r_out, r_in = r_ap - 3.0, r_ap - 3.0 - 9.8
        else:
            st, r_ap, r_out, r_in = 84.39, 50, 46.3, 36.5
        inner, outer = stadium(c, a, r_in, st), stadium(c, a, r_out, st)
        apron = stadium(c, a, r_ap, st)
        geom_to_mesh(apron.difference(outer), 0.05, "track_apron", mat("apron_" + t.get("apron", "#9aa08f"), t.get("apron", "#9aa08f"), rough=1), C_ground)
        geom_to_mesh(outer.difference(inner), 0.08, "track", mat("track_" + t.get("color", "#b2473b"), t.get("color", "#b2473b"), rough=0.9), C_ground)
        geom_to_mesh(inner, 0.08, "field", mat("field", "#4f9a45", rough=1), C_ground)
        for k in range(1, 8):
            ring = stadium(c, a, r_in + (r_out - r_in) / 8 * k, st)
            line = ring.exterior.buffer(0.06)
            geom_to_mesh(line, 0.09, f"lane{k}", mat("lane", "#f2efe8", rough=0.9), C_ground)
        tracks_geom.append(apron)

    # buildings
    footprints = []
    for i, b in enumerate(layout.get("buildings", [])):
        poly = Polygon(b["footprint"]).buffer(0)
        footprints.append(poly)
        fh = b.get("floor_h", 3.6)
        h = b.get("height", b.get("floors", 4) * fh)
        z0 = b.get("base", 0)
        wall = b.get("wall", "#d8d2c4")
        wm = window_mat(wall, b.get("glass", "#3d5566"), fh) if b.get("windows", True) else mat("wall", wall)
        rm = mat("roof", b.get("roof_color", "#8a8a86"), rough=0.9)
        name = b.get("name", f"bld{i}")
        roof = b.get("roof", "flat")
        if roof == "flat":
            prism(poly, z0, z0 + h, name, wm, rm, C_bld)
            # parapet rim
            rim = poly.difference(poly.buffer(-0.5))
            if not rim.is_empty and rim.geom_type == "Polygon":
                prism(rim, z0 + h, z0 + h + 1.0, name + "_rim", mat("rim", wall), mat("rim", wall), C_bld)
        else:
            prism(poly, z0, z0 + h, name, wm, rm, C_bld)
            pitched_roof(poly, z0 + h, b.get("roof_h", 4.5), roof, name + "_roof", rm, C_bld)
        b["_top"] = z0 + h + (b.get("roof_h", 4.5) if roof != "flat" else 1)
        b["_c"] = poly.centroid

    for g in layout.get("gates", []):
        w, h = g.get("width", 30), g.get("height", 12)
        gm = mat("gate", g.get("color", "#e8e2d4"), rough=0.6)
        parts = [((-w / 2, 0), 3, 4, h), ((w / 2, 0), 3, 4, h)]
        for k, ((px, py), sx, sy, hh) in enumerate(parts):
            poly = shapely.affinity.rotate(Polygon([(px - sx / 2, py - sy / 2), (px + sx / 2, py - sy / 2),
                                                    (px + sx / 2, py + sy / 2), (px - sx / 2, py + sy / 2)]),
                                           g.get("angle", 0), origin=(0, 0))
            poly = shapely.affinity.translate(poly, *g["center"])
            prism(poly, 0, hh, f"gate_post{k}", gm, gm, C_bld)
        beam = shapely.affinity.translate(shapely.affinity.rotate(
            Polygon([(-w / 2 - 2, -2.5), (w / 2 + 2, -2.5), (w / 2 + 2, 2.5), (-w / 2 - 2, 2.5)]),
            g.get("angle", 0), origin=(0, 0)), *g["center"])
        prism(beam, h, h + 3, "gate_beam", gm, mat("gate_top", g.get("top_color", "#a33a2c")), C_bld)
        footprints.append(beam)

    # trees
    protos = tree_protos(C_tree)
    footprints += [Polygon(p) for p in layout.get("no_trees", [])]
    if not courts.is_empty:
        footprints.append(courts)
    blocked = unary_union(footprints + [roads.buffer(1.5), water.buffer(2) if not water.is_empty else Polygon(),
                                        plazas] + tracks_geom)
    tr = layout.get("trees", {})
    pts = []
    for r in tr.get("rows", []):
        pts += row_points(r["pts"], r.get("spacing", 9), r.get("offset", 7))
    for c in tr.get("clusters", []):
        pts += cluster_points(Polygon(c["poly"]), c.get("count", 30))
    pts += [tuple(p) for p in tr.get("points", [])]
    print("trees placed:", place_trees(pts, protos, C_tree, blocked))

    # camera rig
    cam_cfg = layout.get("camera", {})
    ccx, ccy = cam_cfg.get("center", [cx, cy])
    target = bpy.data.objects.new("target", None)
    sc.collection.objects.link(target)
    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = cam_cfg.get("lens", 32)
    cam_data.clip_end = 20000
    cam = bpy.data.objects.new("cam", cam_data)
    sc.collection.objects.link(cam)
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    sc.camera = cam
    sc.frame_start, sc.frame_end = 1, frames
    if cam_cfg.get("keys"):
        keys = cam_cfg["keys"]
        last = keys[-1]["f"]
        for k in keys:
            f = 1 + round((k["f"] - 1) * (frames - 1) / max(1, last - 1))
            cam.location = k["pos"]
            cam.keyframe_insert("location", frame=f)
            target.location = k["look"]
            target.keyframe_insert("location", frame=f)
    else:
        pivot = bpy.data.objects.new("pivot", None)
        sc.collection.objects.link(pivot)
        pivot.location = (ccx, ccy, 0)
        target.location = (ccx, ccy, cam_cfg.get("target_z", 0))
        cam.parent = pivot
        R, H = cam_cfg.get("radius", 700), cam_cfg.get("height", 380)
        z = cam_cfg.get("zoom", 0.8)
        start = math.radians(cam_cfg.get("start_deg", -90))
        pivot.rotation_euler.z = start
        pivot.keyframe_insert("rotation_euler", index=2, frame=1)
        pivot.rotation_euler.z = start + 2 * math.pi * cam_cfg.get("turn", 1.0)
        pivot.keyframe_insert("rotation_euler", index=2, frame=frames)
        cam.location = (R, 0, H)
        cam.keyframe_insert("location", frame=1)
        cam.location = (R * z, 0, H * z)
        cam.keyframe_insert("location", frame=frames)

    # labels
    for b in layout.get("buildings", []):
        if b.get("label"):
            label(b["name"], (b["_c"].x, b["_c"].y, b["_top"] + 14), b.get("label_size", 14), cam, C_lab)
    for g in layout.get("gates", []):
        if g.get("name"):
            label(g["name"], (g["center"][0], g["center"][1], g.get("height", 12) + 18), 14, cam, C_lab)
    for t in layout.get("tracks", []):
        if t.get("name"):
            label(t["name"], (t["center"][0], t["center"][1], 16), 13, cam, C_lab)

    for lb in layout.get("labels", []):
        label(lb["text"], tuple(lb["pos"]), lb.get("size", 18), cam, C_lab)

    lf = layout.get("labels_from")
    if lf:
        for ob in C_lab.objects:
            ob.hide_render = True
            ob.keyframe_insert("hide_render", frame=1)
            ob.hide_render = False
            ob.keyframe_insert("hide_render", frame=1 + round((lf - 1) * (frames - 1) / max(1, (layout.get("camera", {}).get("keys") or [{"f": frames}])[-1]["f"] - 1)))

    # light & world
    sun_d = bpy.data.lights.new("sun", "SUN")
    sun_d.energy = layout.get("sun_energy", 4.0)
    sun_d.angle = math.radians(2)
    sun_d.color = (1.0, 0.95, 0.88)
    sun = bpy.data.objects.new("sun", sun_d)
    sc.collection.objects.link(sun)
    sr = layout.get("sun_rot", [50, 0, 35])
    sun.rotation_euler = tuple(math.radians(v) for v in sr)

    world = bpy.data.worlds.new("world")
    sc.world = world
    try:
        world.use_nodes = True
    except Exception:
        pass
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    try:
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.sun_elevation = math.radians(40)
        sky.sun_rotation = math.radians(215)
        nt.links.new(sky.outputs[0], bg.inputs[0])
        bg.inputs[1].default_value = layout.get("sky_strength", 0.25)
    except Exception as e:
        print("sky failed, flat colour", e)
        bg.inputs[0].default_value = hex_rgba("#b8d3ea")
        bg.inputs[1].default_value = 1.0

    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.use_denoising = True
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = layout.get("look", "AgX - Punchy")
        sc.view_settings.exposure = layout.get("exposure", -0.9)
    except Exception:
        pass
    sc.render.fps = 24
    sc["_cam"] = cam.name
    return sc


def run(layout, outdir, frames=288, res="1280x720", samples=24, still=0, no_render=False, hook=None):
    os.makedirs(outdir, exist_ok=True)
    sc = build(layout, frames)
    if hook:
        hook(sc, bpy.data.objects[sc["_cam"]])
    w, h = map(int, res.split("x"))
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.cycles.samples = samples
    sc.cycles.max_bounces = 4
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(outdir, "campus.blend"))
    if no_render:
        return
    sc.render.image_settings.file_format = "PNG"
    stills = [still] if isinstance(still, int) else list(still)
    if stills and stills[0]:
        for st in stills:
            sc.frame_set(st)
            sc.render.filepath = os.path.join(outdir, f"still_{st:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        sc.render.filepath = os.path.join(outdir, "frames", "f_")
        bpy.ops.render.render(animation=True)


def cli_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("layout")
    ap.add_argument("outdir")
    ap.add_argument("--frames", type=int, default=288)
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--samples", type=int, default=24)
    ap.add_argument("--still", type=int, nargs="*", default=[0])
    ap.add_argument("--no-render", action="store_true")
    return ap.parse_args(argv)


def main():
    a = cli_args()
    layout = json.load(open(a.layout, encoding="utf-8"))
    run(layout, a.outdir, a.frames, a.res, a.samples, a.still, a.no_render)


if __name__ == "__main__":
    main()

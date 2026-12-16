"""Hand-built landmark buildings for the v2 model (local frames, placed by xihu_v2.py).

Every landmark is modelled in its own local frame (metres; the main front faces -Y unless noted)
and then moved onto its traced position with `place()`. Shapes and colours follow jim's photos
(folder names in brackets); sizes are estimates from the satellite image and floor counts.
"""
import math
import os

import bpy  # noqa: F401
from shapely.geometry import Point, Polygon

import realism as R
import build_campus as bc


# ------------------------------------------------------------------ frame helpers
class Frame:
    """Collects the objects of one landmark and moves them as a group."""

    def __init__(self, name, coll):
        self.name, self.C = name, coll
        self.before = set(o.name for o in coll.objects)

    def place(self, world_xy, rot_deg, local_xy=(0, 0), z=0.0):
        e = bpy.data.objects.new(self.name, None)
        bpy.context.scene.collection.objects.link(e)
        a = math.radians(rot_deg)
        lx, ly = local_xy
        e.location = (world_xy[0] - (lx * math.cos(a) - ly * math.sin(a)),
                      world_xy[1] - (lx * math.sin(a) + ly * math.cos(a)), z)
        e.rotation_euler.z = a
        for ob in self.C.objects:
            if ob.name not in self.before and ob.parent is None:
                ob.parent = e
        return e


def to_world(world_xy, rot_deg, local_xy, p):
    a = math.radians(rot_deg)
    x, y = p[0] - local_xy[0], p[1] - local_xy[1]
    return (world_xy[0] + x * math.cos(a) - y * math.sin(a), world_xy[1] + x * math.sin(a) + y * math.cos(a))


def B(C, name, x0, y0, z0, x1, y1, z1, m, top=None):
    return R.box(C, name, min(x0, x1), min(y0, y1), z0, max(x0, x1), max(y0, y1), z1, m, top)


def poly(C, name, pts, z0, z1, wall, roof=None):
    return bc.prism(Polygon(pts).buffer(0), z0, z1, name, wall, roof or wall, C)


def stairs(C, name, x0, x1, y_start, y_end, z_top, n, m):
    """Flight rising from y_start (ground) to y_end (z_top); x0..x1 wide."""
    d = (y_end - y_start) / n
    for k in range(n):
        ya = y_start + k * d
        B(C, name, x0, ya, 0, x1, y_end, z_top * (k + 1) / n, m)


def extrude_xz(C, name, prof, y0, y1, side_m, cap_m=None):
    """Closed x-z profile extruded along y."""
    n = len(prof)
    verts = [(x, y0, z) for x, z in prof] + [(x, y1, z) for x, z in prof]
    faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    faces += [list(range(n))[::-1], list(range(n, 2 * n))]
    ob = R.mesh_obj(name, verts, faces, [side_m, cap_m or side_m], C, [0] * n + [1, 1])
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    return ob


def fins(C, name, x0, x1, y, z0, z1, step, depth, width, m, axis="x"):
    """Row of vertical fins on a face at y (fins stick out toward -y)."""
    k = 0
    x = x0
    while x <= x1 + 1e-6:
        B(C, f"{name}{k}", x - width / 2, y - depth, z0, x + width / 2, y, z1, m)
        x += step
        k += 1


def railing(C, name, x0, x1, y, z, h, m, post=1.8):
    n = max(1, int(abs(x1 - x0) / post))
    for k in range(n + 1):
        x = x0 + (x1 - x0) * k / n
        B(C, name, x - 0.04, y - 0.04, z, x + 0.04, y + 0.04, z + h, m)
    for zz in (z + h, z + h * 0.55, z + h * 0.15):
        B(C, name, x0, y - 0.03, zz - 0.03, x1, y + 0.03, zz + 0.03, m)


# ------------------------------------------------------------------ materials used here
TEX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "textures")


def decal_mat(name, path, rough=0.5, alpha=False):
    """Image on a quad's UVs; with alpha=True the image alpha cuts the shape (ink-only lettering)."""
    def make():
        b = R.NB(name)
        tex = b.node("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(path, check_existing=True)
        tex.interpolation = "Cubic"
        tex.extension = "CLIP"
        b.link(tex.outputs["Color"], b.bsdf.inputs["Base Color"])
        if alpha:
            b.link(tex.outputs["Alpha"], b.bsdf.inputs["Alpha"])
        b.bsdf.inputs["Roughness"].default_value = rough
        return b.m
    return R.cached(("decal", name, path, alpha), make)


def decal(C, name, corners, mat):
    """Quad from 4 corners (bottom-left, bottom-right, top-right, top-left as seen from the front)."""
    ob = R.mesh_obj(name, corners, [[0, 1, 2, 3]], [mat], C)
    uv = ob.data.uv_layers.new(name="UVMap")
    for li, (u, v) in zip(range(4), ((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[li].uv = (u, v)
    return ob


def mats():
    return dict(
        granite=R.stone_panels("granite", "#a7a6a2", 1.5, 0.75, speck=0.5, rough=0.45),
        stone=R.stone_panels("stone_lt", "#c9c8c3", 1.2, 0.6, rough=0.6),
        stone_w=R.stone_panels("stone_w", "#dedcd6", 1.2, 0.6, rough=0.6),
        tile=R.stone_panels("tile_w", "#e3e4e2", 0.45, 0.3, joint=0.006, var=0.03, rough=0.5),
        white=R.plain("white_paint", "#ecebe6", 0.55),
        dark=R.plain("dark_metal", "#33373b", 0.45, 0.5),
        steel=R.metal("steel", "#9a9fa4", 0.3, 0.9),
        grey=R.plain("grey_cladding", "#8f9396", 0.5, 0.3),
        ink=R.plain("ink", "#141414", 0.5),
        red=R.plain("banner_red", "#b8202a", 0.65, noise=0.04),
        gold=R.metal("gold", "#d8a94a", 0.28, 1.0),
        glass=R.glass("glass_mull", "#2e4552", 0.05, mullion=0.07, cell=(1.5, 3.6)),
        glass_big=R.glass("glass_big", "#33505f", 0.04, mullion=0.09, cell=(2.0, 4.2)),
        plaza=R.paving("plaza_granite", "#a8a499", "#97928a", "#7c776f", 0.8, 0.8),
        orange=R.rubber("bridge_rubber", "#c55636"),
        cream=R.plain("canopy_cream", "#efe6cf", 0.35),
        water=R.water(),
        hedge=R.plain("hedge", "#355a25", 0.9, noise=0.25, scale=1.5, bump=0.6),
    )


def coffer_mat():
    """Canopy underside: cream square aluminium tiles (~1.6 m) with strips of amber light-box panels
    laid in a checker (宣传片 00:05:50, 03_083)."""
    def make():
        b = R.NB("coffer3")
        O = b.xyz(b.node("ShaderNodeTexCoord").outputs["Object"])
        u = b.math("DIVIDE", O[0], 1.6)
        v = b.math("DIVIDE", O[1], 1.6)
        fu = b.math("FRACT", u)
        fv = b.math("FRACT", v)
        iu = b.math("FLOOR", u)
        iv = b.math("FLOOR", v)
        joint = b.math("MAXIMUM", b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fu, 0.5)), 0.47),
                       0.0)
        joint = b.math("MULTIPLY", joint,
                       b.math("LESS_THAN", b.math("ABSOLUTE", b.math("SUBTRACT", fv, 0.5)), 0.47))
        checker = b.math("FLOORED_MODULO", b.math("ADD", iu, iv), 2.0)
        band = b.math("FLOORED_MODULO", iv, 6.0)
        in_band = b.math("MULTIPLY", b.math("GREATER_THAN", band, 0.5), b.math("LESS_THAN", band, 2.5))
        gold = b.math("MULTIPLY", b.math("MULTIPLY", checker, in_band), joint)
        base = b.mix(joint, R.rgba("#8f8e88"), R.rgba("#e4ddcb"))
        b.link(b.mix(gold, base, R.rgba("#b8964f")), b.bsdf.inputs["Base Color"])
        b.link(b.mix(gold, (0, 0, 0, 1), R.rgba("#ffcf86")), b.bsdf.inputs["Emission Color"])
        b.link(b.math("MULTIPLY", gold, 0.35), b.bsdf.inputs["Emission Strength"])
        b.link(b.mix(gold, (0.45, 0.45, 0.45, 1), (0.22, 0.22, 0.22, 1)), b.bsdf.inputs["Roughness"])
        b.link(b.bump(joint, 0.4, 0.03), b.bsdf.inputs["Normal"])
        return b.m
    return R.cached(("coffer3",), make)


# ------------------------------------------------------------------ 北门 (north gate)
def north_gate(C, world_xy, rot):
    """Square granite pillar with the vertical school name, a big canopy sweeping down onto the
    gatehouse on the east side, retractable gates and a guard house (03_083, 02_079, 03_121)."""
    M = mats()
    F = Frame("北门", C)
    # pillar: speckled grey granite in 1.2 m courses, a red-brown stripe up the middle of both faces,
    # the white sign with the real calligraphy (阜陽師范大学, from 03_083), one steel drum on top
    gran = R.stone_panels("granite_gate", "#a19f9a", 2.6, 1.2, joint=0.02, var=0.05, speck=0.6, rough=0.5)
    B(C, "门柱", -11, -2.6, 0, -5.8, 2.6, 18.8, gran)
    stripe = R.plain("gate_stripe", "#6b3a34", 0.45, noise=0.05)
    for y0, y1 in ((-2.68, -2.6), (2.6, 2.68)):
        B(C, "门柱红条", -8.95, y0, 0, -7.85, y1, 18.8, stripe)
    B(C, "门柱侧槽", -5.82, -1.4, 0, -5.75, 1.0, 6.5, R.plain("slot_shadow", "#3b3d40", 0.6))
    sign = decal_mat("north_sign", os.path.join(TEX, "北门校名牌.png"), 0.35)
    B(C, "校名牌框", -9.75, -2.86, 3.6, -7.05, -2.68, 16.0, R.plain("sign_edge", "#d9d9d4", 0.4))
    decal(C, "北门校名", [(-9.65, -2.87, 3.7), (-7.15, -2.87, 3.7), (-7.15, -2.87, 15.9), (-9.65, -2.87, 15.9)], sign)
    B(C, "校名牌框背", -9.75, 2.68, 3.6, -7.05, 2.86, 16.0, R.plain("sign_edge", "#d9d9d4", 0.4))
    decal(C, "北门校名背", [(-7.15, 2.87, 3.7), (-9.65, 2.87, 3.7), (-9.65, 2.87, 15.9), (-7.15, 2.87, 15.9)], sign)
    R.smooth(R.cyl(C, "顶棚钢柱", -8.4, 0, 18.8, 22.35, 1.45, M["steel"], seg=48))
    # canopy profile (x-z), sweeping down to the right onto the gatehouse
    top = [(-34, 24.2), (-4, 24.2)]
    for i in range(1, 21):
        t = i / 20
        top.append((-4 + 34 * t, 24.2 - 13.2 * (1 - math.cos(math.pi * t)) / 2))
    bot = [(x, z - 1.9) for x, z in reversed(top)]
    extrude_xz(C, "门顶棚", top + bot, -15, 15, R.metal("canopy_alu", "#a9adb0", 0.35, 0.6),
               R.plain("canopy_top", "#8a8e92", 0.45, 0.4))
    # coffered, lit underside just below the canopy
    verts, faces = [], []
    pts = [(x, z - 1.92) for x, z in top]
    for x, z in pts:
        verts += [(x, -14.6, z), (x, 14.6, z)]
    for i in range(len(pts) - 1):
        a = 2 * i
        faces.append([a, a + 2, a + 3, a + 1])
    ob = R.mesh_obj("顶棚灯格", verts, faces, [coffer_mat()], C)
    for p in ob.data.polygons:
        p.use_smooth = True
    # thin white fascia edge on the canopy
    for y in (-15.05, 15.0):
        vv, ff = [], []
        for x, z in top:
            vv += [(x, y, z + 0.05), (x, y, z - 0.5)]
        for i in range(len(top) - 1):
            a = 2 * i
            ff.append([a, a + 2, a + 3, a + 1])
        R.mesh_obj("顶棚边", vv, ff, [M["white"]], C)
    # gatehouse / police post the canopy lands on (east)
    gh = R.facade("fac_gatehouse", 4.2, 2.6, (0.12, 0.88), (0.2, 0.85), wall="#d7d5cf", glass_c="#2b3a44")
    B(C, "门房", 26, -16, 0, 52, 16, 9.2, gh, R.roof_mat())
    B(C, "门房蓝牌", 30, -16.15, 6.6, 48, -16.0, 8.0, R.plain("police_blue", "#1f4e9a", 0.4))
    # guard house (west) and retractable gates
    B(C, "值班室", -56, -6, 0, -40, 6, 4.2, R.facade("fac_guard", 4.2, 2.2, (0.15, 0.85), (0.25, 0.8), wall="#e2e0da"),
      M["white"])
    B(C, "值班室檐", -57, -7, 4.2, -39, 7, 4.7, M["white"])
    for x0, x1 in ((-40, -11), (-5.8, 26)):
        n = int((x1 - x0) / 0.5)
        for k in range(n):
            x = x0 + k * 0.5
            B(C, "伸缩门", x, -0.25, 0, x + 0.12, 0.25, 1.7, M["dark"])
        B(C, "伸缩门轨", x0, -0.3, 1.55, x1, 0.3, 1.75, M["steel"])
    # bollards on the approach
    for x in range(-30, 25, 4):
        R.cyl(C, "隔离桩", x, -24, 0, 0.9, 0.12, M["steel"], seg=8)
    B(C, "门区铺装", -60, -40, -0.02, 55, 25, 0.13, M["plaza"])
    return F.place(world_xy, rot)


# ------------------------------------------------------------------ 南门 (south gate)
def south_gate(C, world_xy, rot):
    """Wide grey stone gate: two portals split by a finned central pier, finned side pavilions,
    a top band with the school name in black, outer stairs up to the roof (02_003)."""
    M = mats()
    F = Frame("南门", C)
    st = M["stone"]
    D = 7.5
    # side pavilions
    for s in (-1, 1):
        B(C, "南门侧楼", s * 21.5, -D, 0, s * 36, D, 13.0, st, M["stone_w"])
        fins(C, "侧楼竖条", min(s * 22.4, s * 35.2), max(s * 22.4, s * 35.2), -D, 1.2, 11.6, 0.9, 0.55, 0.28, M["stone_w"])
        fins(C, "侧楼竖条背", min(s * 22.4, s * 35.2), max(s * 22.4, s * 35.2), D + 0.55, 1.2, 11.6, 0.9, 0.55, 0.28,
             M["stone_w"])
        B(C, "侧楼内腔", s * 22.3, -D + 0.02, 1.2, s * 35.2, -D + 0.6, 11.6, R.plain("shadow_glass", "#2a3136", 0.2))
    # central pier with fins
    B(C, "中央门墩", -4, -D, 0, 4, D, 8.8, st)
    fins(C, "门墩竖条", -3.4, 3.4, -D, 0.6, 8.6, 0.85, 0.5, 0.3, M["stone_w"])
    # top band over the portals, roof slab over everything
    B(C, "门楣", -21.5, -D, 8.8, 21.5, D, 13.0, st, M["stone_w"])
    B(C, "顶板", -36.6, -D - 0.6, 13.0, 36.6, D + 0.6, 13.8, M["stone_w"])
    B(C, "portal_ceiling", -21.5, -D, 8.6, 21.5, D, 8.8, M["stone_w"])
    ink = decal_mat("south_ink", os.path.join(TEX, "南门校名_墨迹.png"), 0.6, alpha=True)
    tw, th, zc = 27.0, 2.2, 10.9
    decal(C, "南门校名", [(-tw / 2, -D - 0.05, zc - th / 2), (tw / 2, -D - 0.05, zc - th / 2),
                          (tw / 2, -D - 0.05, zc + th / 2), (-tw / 2, -D - 0.05, zc + th / 2)], ink)
    decal(C, "南门校名背", [(tw / 2, D + 0.05, zc - th / 2), (-tw / 2, D + 0.05, zc - th / 2),
                            (-tw / 2, D + 0.05, zc + th / 2), (tw / 2, D + 0.05, zc + th / 2)], ink)
    # outer stairs up to the side pavilions (both ends), with low parapets
    for s in (-1, 1):
        n = 24
        for k in range(n):
            xa = s * (36 + 16 * (1 - (k + 1) / n))
            xb = s * (36 + 16 * (1 - k / n))
            B(C, "南门外台阶", min(xa, xb), -3.2, 0, max(xa, xb), 3.2, 13.0 * (k + 1) / n, M["stone_w"])
        B(C, "台阶挡墙", s * 36, -3.6, 0, s * 52, -3.2, 1.0, st)
        B(C, "台阶挡墙", s * 36, 3.2, 0, s * 52, 3.6, 1.0, st)
        B(C, "低翼墙", s * 36, -D, 0, s * 44, -3.6, 4.2, st, M["stone_w"])
    # forecourt: granite with parking bays and bollards
    B(C, "南门广场", -70, -60, -0.02, 70, 22, 0.13, M["plaza"])
    for x in range(-24, 25, 6):
        B(C, "车位线", x - 0.07, -44, 0.13, x + 0.07, -30, 0.14, M["white"])
    for x in range(-20, 21, 5):
        R.cyl(C, "隔离桩", x, -24, 0, 0.9, 0.13, M["steel"], seg=8)
    return F.place(world_xy, rot)


# ------------------------------------------------------------------ 景行楼
def jingxing(C, world_xy, rot):
    """Gate-shaped main teaching building: two 9-storey wings, two towers with open frame tops and
    red motto banners, a glass bridge between the towers (03_078, 03_080). Local front at y=-253."""
    M = mats()
    F = Frame("景行楼", C)
    # V3: windows read as grey vertical strips on a light grey tiled wall (03_078, 03_080)
    win = R.facade("fac_jingxing", 3.6, 1.9, (0.16, 0.84), (0.12, 0.93), wall="#d5d8d9", glass_c="#34454f",
                   frame="#7c8287", ground_floor=1.0)
    tile = M["tile"]
    for s in (-1, 1):
        def X(a, b):
            return (min(s * a, s * b), max(s * a, s * b))
        x0, x1 = X(22, 72)
        B(C, "景行楼翼", x0, -250, 0, x1, -232, 33, win, R.roof_mat())
        x0, x1 = X(54, 72)
        B(C, "景行楼后翼", x0, -232, 0, x1, -210, 33, win, R.roof_mat())
        x0, x1 = X(21.2, 72.8)
        B(C, "檐口", x0, -251.6, 33, x1, -230.4, 34.0, M["stone_w"])
        # roof pergola at the wing end
        x0, x1 = X(58, 72)
        for k in range(8):
            xx = x0 + (x1 - x0) * k / 7
            B(C, "屋顶构架", xx - 0.2, -250, 34, xx + 0.2, -232, 38.5, M["white"])
        B(C, "屋顶构架梁", x0, -250, 38.2, x1, -249.4, 38.6, M["white"])
        B(C, "屋顶构架梁", x0, -232.6, 38.2, x1, -232, 38.6, M["white"])
        # towers with open frame tops
        x0, x1 = X(13, 22)
        B(C, "立柱", x0, -253, 0, x1, -228, 39, tile, M["stone_w"])
        fr = M["stone_w"]
        for xa, xb in ((x0 - 0.8, x0 + 0.6), (x1 - 0.6, x1 + 0.8)):
            for ya, yb in ((-254, -252.6), (-228.4, -227)):
                B(C, "立柱顶框", xa, ya, 39, xb, yb, 45.6, fr)
        B(C, "立柱顶框", x0 - 0.8, -254, 45.6, x1 + 0.8, -252.6, 47, fr)
        B(C, "立柱顶框", x0 - 0.8, -228.4, 45.6, x1 + 0.8, -227, 47, fr)
        B(C, "立柱顶框", x0 - 0.8, -252.6, 45.6, x0 + 0.6, -228.4, 47, fr)
        B(C, "立柱顶框", x1 - 0.6, -252.6, 45.6, x1 + 0.8, -228.4, 47, fr)
        for zz in (41.5, 43.5):
            B(C, "立柱格栅", x0 - 0.5, -253.8, zz, x1 + 0.5, -252.8, zz + 0.35, fr)
        # red banner with the motto (front face of the tower)
        bx = s * 17.5
        B(C, "条幅", bx - 1.75, -253.45, 6.5, bx + 1.75, -253.05, 33.0, M["red"])
        body = "厚\n德\n博\n学\n自\n胜\n勤\n行" if s < 0 else "敦\n品\n励\n学\n明\n辨\n笃\n行"
        R.text_obj(C, body, (bx, -253.5, 19.8), 2.55, R.plain("banner_text", "#f6efe2", 0.5), name="校训",
                   extrude=0.02)
    # glass curtain bridge between the towers, open passage below
    B(C, "玻璃连廊", -13, -250, 16.5, 13, -232, 33, M["glass"], M["stone_w"])
    B(C, "连廊底梁", -13, -251, 14.6, 13, -231, 16.5, tile)
    B(C, "连廊顶梁", -13, -251, 33, 13, -231, 34.6, tile)
    B(C, "门洞入口", -13, -237, 0, 13, -229, 5.6, M["glass"], tile)
    for k in range(12):
        y = -262 + k * 1.55
        B(C, "台阶", -12, y, 0, 12, -237, 0.16 * (k + 1), M["stone_w"])
    return F.place(world_xy, rot, (0, -253))


# ------------------------------------------------------------------ 正行楼
def zhengxing(C, world_xy, rot):
    """Administrative tower: white slab with a vertical pier grid, stepped crown, 2-storey podium
    with the entrance on the north (03_111, 02_137). Local origin = footprint centre, front = +y."""
    M = mats()
    F = Frame("正行楼", C)
    W, D, H = 62, 23, 47.0
    fac = R.facade("fac_zhengxing", 3.6, 1.55, (0.16, 0.84), (0.14, 0.88), wall="#ecece8", glass_c="#25343e",
                   frame="#7a8085", ground_floor=7.2)
    B(C, "正行楼主楼", -W / 2, -D / 2, 0, W / 2, D / 2, H, fac, R.roof_mat())
    pier = M["white"]
    for s in (-1, 1):
        y = s * D / 2
        x = -W / 2
        while x <= W / 2 + 1e-6:
            B(C, "竖向壁柱", x - 0.5, y + s * 0.01, 7.2, x + 0.5, y + s * 0.9, H + 0.6, pier)
            x += 6.2
        z = 7.2
        while z < H:
            B(C, "层间挑板", -W / 2, y + s * 0.01, z - 0.25, W / 2, y + s * 0.75, z + 0.1, pier)
            z += 3.6
    for s in (-1, 1):
        B(C, "山墙", s * W / 2, -D / 2, 0, s * (W / 2 + 0.6), D / 2, H + 0.8, M["stone_w"])
    # stepped crown
    B(C, "顶部退台", -W / 2 + 3, -D / 2 + 2, H, W / 2 - 3, D / 2 - 2, H + 4.0, fac, R.roof_mat())
    B(C, "顶部中段", -12, -D / 2 + 3, H + 4.0, 12, D / 2 - 3, H + 7.5, M["stone_w"], R.roof_mat())
    B(C, "顶部框架", -13, -D / 2 + 2.5, H + 7.5, 13, D / 2 - 2.5, H + 8.3, M["white"])
    # podium and entrance canopy (north)
    pod = R.facade("fac_zx_pod", 3.6, 2.4, (0.08, 0.92), (0.1, 0.9), wall="#e6e5e0", glass_c="#2a3a44")
    B(C, "裙房", -W / 2 - 5, -D / 2 - 3, 0, W / 2 + 5, D / 2 + 4, 7.2, pod, M["stone_w"])
    B(C, "入口雨棚", -10, D / 2 + 4, 6.0, 10, D / 2 + 11, 6.8, M["white"])
    for x in (-8, 8):
        B(C, "雨棚柱", x - 0.35, D / 2 + 10, 0, x + 0.35, D / 2 + 10.7, 6.0, M["white"])
    # low wings east and west
    wing = R.facade("fac_zx_wing", 3.8, 1.9, (0.14, 0.86), (0.22, 0.86), wall="#e7e6e1")
    for s in (-1, 1):
        x0, x1 = sorted((s * (W / 2 + 5), s * (W / 2 + 44)))
        B(C, "正行楼侧翼", x0, -D / 2 + 1, 0, x1, D / 2 - 1, 15.2, wing, R.roof_mat())
    return F.place(world_xy, rot)


# ------------------------------------------------------------------ 逸夫图书馆
def library(C, world_xy, rot, fountain_xy=None, flag_xy=None):
    """Curved 4-storey library: straight north face, south face bowed out, horizontal window bands;
    a taller glass atrium in the middle with four tall columns, a cantilevered canopy with the
    gold name, wide stairs with planters (02_116, 03_117, 03_118). Local origin = middle of the
    north face, +x east along the building, front = -y (south)."""
    M = mats()
    F = Frame("逸夫图书馆", C)
    L, D, sag = 172, 15, 7.5
    band = R.facade("fac_library", 4.2, 1.5, (0.04, 0.96), (0.3, 0.82), wall="#e4e2dc", glass_c="#24323b",
                    frame="#7d8287", ground_floor=0.5, band=(0.0, 0.12, "#d3d1ca"))
    n = 40
    north = [(-L / 2 + L * i / n, 0.0) for i in range(n + 1)]
    south = [(-L / 2 + L * i / n, -D - sag * (1 - (2 * i / n - 1) ** 2)) for i in range(n + 1)]
    pts = north + south[::-1]
    poly(C, "图书馆主体", pts, 0, 17.6, band, R.roof_mat())
    # parapet
    shape = Polygon(pts)
    rim = shape.difference(shape.buffer(-0.5))
    bc.prism(rim, 17.6, 18.6, "图书馆女儿墙", M["stone_w"], M["stone_w"], C)
    # central taller block projecting south, glass front
    yb = -D - sag
    B(C, "中部体量", -22, yb + 3, 0, 22, -2, 22.5, band, R.roof_mat())
    B(C, "中部两侧实墙", -22, yb - 9, 0, -15, yb + 3, 22.5, M["stone_w"], R.roof_mat())
    B(C, "中部两侧实墙", 15, yb - 9, 0, 22, yb + 3, 22.5, M["stone_w"], R.roof_mat())
    B(C, "中庭玻璃", -15, yb - 7, 1.8, 15, yb + 3, 22.0, M["glass_big"], R.roof_mat())
    B(C, "中部顶檐", -23, yb - 9.5, 22.5, 23, -1.5, 23.6, M["stone_w"])
    # slender full-height columns in front of the glass, gold name on the top band (03_118)
    for k in range(6):
        x = -12.5 + 5 * k
        R.smooth(R.cyl(C, "门廊柱", x, yb - 9.0, 1.8, 22.5, 0.42, M["white"], seg=16))
    # V3: the name runs across a deeper frieze in large gold characters (03_117, 03_118)
    B(C, "柱顶横梁", -16, yb - 9.6, 19.6, 16, yb - 7, 22.5, M["stone_w"])
    R.text_obj(C, "逸夫图书馆", (0, yb - 9.66, 21.05), 2.1, M["gold"], name="图书馆名", extrude=0.06, spacing=1.35)
    # rooftop frame over the central block (03_117)
    B(C, "屋顶构架体", -13, yb + 6, 23.6, 13, yb + 16, 26.0, band, R.roof_mat())
    for k in range(9):
        x = -15 + 3.75 * k
        B(C, "屋顶格栅", x - 0.18, yb + 2, 23.6, x + 0.18, yb + 18, 28.4, M["white"])
    B(C, "屋顶格栅梁", -15.2, yb + 2, 28.0, 15.2, yb + 2.4, 28.4, M["white"])
    B(C, "屋顶格栅梁", -15.2, yb + 17.6, 28.0, 15.2, yb + 18, 28.4, M["white"])
    # raised entrance terrace, wide stairs, planters
    B(C, "入口平台", -26, yb - 16, 0, 26, yb - 7, 1.8, M["plaza"])
    stairs(C, "图书馆台阶", -18, 18, yb - 27, yb - 16, 1.8, 12, M["stone_w"])
    for s in (-1, 1):
        x0, x1 = sorted((s * 18, s * 26))
        B(C, "花池", x0, yb - 27, 0, x1, yb - 16, 1.2, M["stone"], M["hedge"])
    # rooftop skylight block
    B(C, "屋顶天窗", -34, -12, 17.6, 34, -5, 20.2, M["stone_w"], M["glass_big"])
    F.place(world_xy, rot)
    # 日晷 fountain and the flagpole in the plaza in front (world coordinates)
    if fountain_xy:
        x, y = fountain_xy
        pool = Point(x, y).buffer(9.5, quad_segs=8)            # octagonal dark granite pool (03_117)
        dark_g = R.stone_panels("granite_dark", "#4a4c4e", 1.0, 0.5, speck=0.4, rough=0.35)
        bc.prism(pool.difference(pool.buffer(-0.7, join_style="mitre")), 0, 1.3, "喷泉池沿", dark_g, dark_g, C)
        bc.geom_to_mesh(pool.buffer(-0.7, join_style="mitre"), 0.9, "喷泉水面", M["water"], C)
        B(C, "日晷座", x - 1.3, y - 1.0, 0, x + 1.3, y + 1.0, 2.6, M["stone"])
        dial = R.cyl(C, "日晷石盘", 0, 0, -0.35, 0.35, 2.3, M["stone_w"], seg=48)
        dial.location = (x, y, 4.9)
        dial.rotation_euler = (math.radians(90), 0, math.radians(rot))
        R.text_obj(C, "日晷", (x, y - 1.06, 1.6), 0.55, R.plain("carve", "#5a5a58", 0.6), rot=(90, 0, rot),
                   name="日晷字", extrude=0.02)
    if flag_xy:
        R.smooth(R.cyl(C, "旗杆", flag_xy[0], flag_xy[1], 0, 22, 0.14, M["steel"], seg=12, r_top=0.08))
        fl = R.box(C, "国旗", 0, -0.02, 0, 4.8, 0.02, 3.2, R.plain("flag_red", "#d0202a", 0.6))
        fl.location = (flag_xy[0] + 0.15, flag_xy[1], 18.4)
        fl.rotation_euler.z = math.radians(rot + 70)
        B(C, "旗台", flag_xy[0] - 2, flag_xy[1] - 2, 0, flag_xy[0] + 2, flag_xy[1] + 2, 0.6, M["granite"])


# ------------------------------------------------------------------ 笃行楼
def duxing(C, world_xy, rot, blocks):
    """New engineering building in the south-west corner: four 6-storey white blocks in two pairs,
    joined by a glass atrium; block ends carry a deep frame with balconies (05_021, 05_024, 03_010).
    `blocks` = local (cx, cy) of the four blocks, frame rotated by `rot`."""
    M = mats()
    F = Frame("笃行楼", C)
    Lb, Db, H = 78, 20, 24.0
    # V3: light grey panels with narrow full-height window slots (03_010)
    fac = R.facade("fac_duxing", 4.0, 1.6, (0.3, 0.7), (0.06, 0.95), wall="#cdd0d1", glass_c="#2f3e48",
                   frame="#8a8f93")
    roof = R.roof_mat("roof_lt", "#9a9993")
    green = R.plain("green_roof", "#5e7a3a", 0.95, noise=0.25, scale=0.6, bump=0.4)
    for i, (cx, cy) in enumerate(blocks):
        x0, x1, y0, y1 = cx - Lb / 2, cx + Lb / 2, cy - Db / 2, cy + Db / 2
        B(C, f"笃行楼{i}", x0, y0, 0, x1, y1, H, fac, roof)
        B(C, "女儿墙", x0, y0, H, x1, y0 + 0.4, H + 1.1, M["stone_w"])
        B(C, "女儿墙", x0, y1 - 0.4, H, x1, y1, H + 1.1, M["stone_w"])
        B(C, "屋顶绿化", x0 + 6, y0 + 3, H, x1 - 26, y1 - 3, H + 0.25, green)
        B(C, "屋顶机房", x1 - 20, y0 + 5, H, x1 - 12, y1 - 5, H + 3.6, M["stone_w"], roof)
        # deep framed end with balconies on the outer end
        outer_left = cx < sum(b[0] for b in blocks) / 4
        xe = x0 if outer_left else x1
        s = -1 if outer_left else 1
        B(C, "端部框", min(xe, xe + s * 1.2), y0 - 0.3, 0, max(xe, xe + s * 1.2), y1 + 0.3, H + 1.2, M["stone_w"])
        B(C, "端部内凹", min(xe + s * 1.21, xe + s * 1.25), y0 + 3, 4.0, max(xe + s * 1.21, xe + s * 1.25), y1 - 3,
          H - 2.5, R.plain("recess_dark", "#3b4045", 0.5))
        for k in range(1, 6):
            z = 4.0 * k
            B(C, "阳台板", min(xe, xe + s * 2.6), y0 + 3, z - 0.25, max(xe, xe + s * 2.6), y1 - 3, z, M["white"])
            B(C, "阳台玻璃栏", min(xe + s * 2.5, xe + s * 2.6), y0 + 3, z, max(xe + s * 2.5, xe + s * 2.6), y1 - 3,
              z + 1.1, R.glass("rail_glass", "#8fa3ad", 0.05))
        # dark vertical stripe on the long faces near the end, as in the render
        xs = xe - s * 12
        for yy, d in ((y0, -0.15), (y1, 0.15)):
            B(C, "深色竖带", xs - 2, min(yy, yy + d), 0, xs + 2, max(yy, yy + d), H, R.plain("stripe_dark", "#4a4f55", 0.4))
    # glass atrium joining the four blocks, finned entrance faces north and south
    ax = sum(b[0] for b in blocks) / 4
    ay = sum(b[1] for b in blocks) / 4
    ys = sorted(b[1] for b in blocks)
    y_lo, y_hi = ys[0] - Db / 2 + 4, ys[-1] + Db / 2 - 4
    B(C, "中庭", ax - 11, y_lo, 0, ax + 11, y_hi, H - 2, M["glass_big"], R.roof_mat())
    B(C, "中庭屋面", ax - 12, y_lo - 1, H - 2, ax + 12, y_hi + 1, H - 1.2, M["stone_w"])
    for yy, sgn in ((y_hi, 1), (y_lo, -1)):
        fins(C, "入口竖向格栅", ax - 9, ax + 9, yy + (0.7 if sgn > 0 else 0), 4.5, H - 2.5, 1.0, 0.7, 0.22, M["grey"])
        B(C, "入口雨棚", ax - 10, min(yy, yy + sgn * 4), 4.0, ax + 10, max(yy, yy + sgn * 4), 4.6, M["stone_w"])
        stairs(C, "笃行楼台阶", ax - 8, ax + 8, yy + sgn * 10, yy + sgn * 4, 1.0, 6, M["stone_w"])
    _ = ay
    return F.place(world_xy, rot)


# ------------------------------------------------------------------ 追梦桥
def bridge(C, p0, p1):
    """Footbridge over the avenue: orange-red deck, stainless railings, stairs at both ends under
    curved translucent canopies on grey steel columns (04_016, 04_017). Built along +x."""
    M = mats()
    F = Frame("追梦桥", C)
    Lx = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    z = 6.2
    W = 4.4
    B(C, "桥面", 0, -W / 2, z - 0.9, Lx, W / 2, z, M["grey"], M["orange"])
    for s in (-1, 1):
        railing(C, "桥栏", 0, Lx, s * (W / 2 - 0.08), z, 1.25, M["steel"], 1.6)
    for k in range(1, 4):
        x = Lx * k / 4
        B(C, "桥墩", x - 0.5, -1.0, 0, x + 0.5, 1.0, z - 0.9, M["grey"])
    run = 11.0
    for xa, sgn in ((0, -1), (Lx, 1)):
        n = 30
        for k in range(n):
            xs = xa + sgn * run * k / n
            xe = xa + sgn * run * (k + 1) / n
            B(C, "梯步", min(xs, xe), -W / 2 + 0.3, 0, max(xs, xe), W / 2 - 0.3, z * (1 - k / n), M["orange"])
        for s in (-1, 1):
            railing(C, "梯栏", xa, xa + sgn * run, s * (W / 2 - 0.3), 0.0, 1.1, M["steel"], 1.8)
        # curved canopy over the top landing
        cx0, cx1 = sorted((xa - sgn * 2.0, xa + sgn * 7.0))
        arc = []
        for i in range(17):
            t = math.pi * i / 16
            arc.append((math.cos(t) * (W / 2 + 0.6), z + 2.6 + math.sin(t) * 1.4))
        verts, faces = [], []
        for x in (cx0, cx1):
            for yy, zz in arc:
                verts.append((x, yy, zz))
        m = len(arc)
        for i in range(m - 1):
            faces.append([i, i + 1, m + i + 1, m + i])
        ob = R.mesh_obj("透光雨棚", verts, faces, [R.cached(("canopy_tr",), _canopy_mat)], C)
        for p in ob.data.polygons:
            p.use_smooth = True
        for x in (cx0, cx1):
            for s in (-1, 1):
                B(C, "雨棚钢柱", x - 0.12, s * (W / 2 + 0.6) - 0.12, z, x + 0.12, s * (W / 2 + 0.6) + 0.12, z + 2.7,
                  M["grey"])
    return F.place(p0, math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])))


def _canopy_mat():
    b = R.NB("canopy_translucent")
    b.principled("#f1e8d2", 0.35, 0.0)
    b.bsdf.inputs["Transmission Weight"].default_value = 0.45
    return b.m


# ------------------------------------------------------------------ grandstand & masts
def grandstand(C, x0, y0, x1, y1, face_east=True):
    """Stepped seating with a cantilever roof along the west side of the track (world coords)."""
    M = mats()
    seat_a = R.plain("seat_blue", "#2f5ea8", 0.5)
    seat_b = R.plain("seat_white", "#d9dde2", 0.5)
    rows = 14
    w = (x1 - x0)
    for k in range(rows):
        xa = x1 - w * (k + 1) / rows if face_east else x0 + w * k / rows
        xb = xa + w / rows
        B(C, "看台", xa, y0, 0, xb, y1, 0.9 + 0.55 * k, seat_a if (k // 3) % 2 == 0 else seat_b)
    xb = x0 if face_east else x1
    B(C, "看台后墙", xb - (2 if face_east else 0), y0, 0, xb + (0 if face_east else 2), y1, 16, M["stone_w"],
      R.roof_mat())
    roof_x0, roof_x1 = (x0 - 2, x1 + 6) if face_east else (x0 - 6, x1 + 2)
    B(C, "看台顶棚", roof_x0, y0, 16, roof_x1, y1, 16.8, M["white"])
    for y in range(int(y0) + 6, int(y1), 12):
        B(C, "顶棚斜撑", xb - 1, y - 0.3, 8, xb + 1, y + 0.3, 16, M["grey"])


def light_mast(C, x, y, h=28):
    M = mats()
    R.cyl(C, "灯塔", x, y, 0, h, 0.45, M["grey"], seg=10, r_top=0.3)
    B(C, "灯架", x - 2.5, y - 0.3, h, x + 2.5, y + 0.3, h + 2.8, M["dark"])

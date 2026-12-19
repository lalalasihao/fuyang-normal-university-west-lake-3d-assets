"""V4 立面窗户室内视差（interior mapping）：窗玻璃后面用着色器算出一间“假房间”，镜头移动时能看到
房间的后墙、侧墙、天花、地面随视角错动，窗洞也有 0.2 m 的窗台内侧（窗套）深度。

不加几何，只改 fac_* 立面材质（surfaces_v4 的 windows 步骤之后）：
  - 光线从窗面进入：先过 0.2 m 深的窗套（窗洞内侧，用墙色、按朝向明暗），再进入 宽 = 一个开间、高 = 一层、深 4.5 m 的房间；
  - 房间：后墙浅米色、侧墙稍暗、天花最亮、地面深；后墙和侧墙下部 0.9 m 一条深色（桌椅、柜子的剪影）；
  - 每扇窗的室内亮度随机（0.07–0.2 倍，白天从外面看室内偏暗），少数窗（约 10%）开着灯（天花微弱自发光，阴天和雪天看得到）；
  - 原有的窗帘、半拉窗帘、百叶仍盖在房间前面。
用法：import interior_v4; interior_v4.apply()（upgrade_v4 的 interior 步骤）。
"""
import bpy

import pbr_v4 as P
from surfaces_v4 import _n, _math, _mix

# 材质名 → (层高, 开间, 窗 u 范围, 窗 z 范围)，与 realism.facade 的调用参数一致（见 xihu_v2 / landmarks_v2 / city_v3）
FAC = {
    "fac_res_v3": (2.9, 3.3, (0.14, 0.86), (0.26, 0.86)),
    "fac_tower_v3": (2.95, 3.0, (0.12, 0.88), (0.22, 0.88)),
    "fac_shop_v3": (4.2, 4.5, (0.06, 0.94), (0.1, 0.72)),
    "fac_village_v3": (3.0, 3.5, (0.3, 0.6), (0.35, 0.75)),
    "fac_gatehouse": (4.2, 2.6, (0.12, 0.88), (0.2, 0.85)),
    "fac_guard": (4.2, 2.2, (0.15, 0.85), (0.25, 0.8)),
    "fac_jingxing": (3.6, 1.9, (0.16, 0.84), (0.12, 0.93)),
    "fac_zhengxing": (3.6, 1.55, (0.16, 0.84), (0.14, 0.88)),
    "fac_zx_pod": (3.6, 2.4, (0.08, 0.92), (0.1, 0.9)),
    "fac_zx_wing": (3.8, 1.9, (0.14, 0.86), (0.22, 0.86)),
    "fac_library": (4.2, 1.5, (0.04, 0.96), (0.3, 0.82)),
    "fac_duxing": (4.0, 1.6, (0.3, 0.7), (0.06, 0.95)),
    "fac_generic": (3.6, 3.3, (0.2, 0.8), (0.27, 0.84)),
    "fac_dorm": (3.2, 3.6, (0.12, 0.62), (0.22, 0.86)),
    "fac_gym": (6.3, 4.0, (0.06, 0.94), (0.55, 0.9)),
}
REVEAL = 0.2      # 窗套深度 m
DEPTH = 4.5       # 房间进深 m
FR = 0.06         # realism.facade 的窗框宽度（占开间 / 层高的比例）
EPS = 1e-4


def _hooks(nt):
    """找到 surfaces_v4._window 建的节点：fu、fz（窗格内 0–1 坐标）、每窗随机数 r1、室内颜色输出 inside。"""
    fr = [n for n in nt.nodes if n.bl_idname == "ShaderNodeMath" and n.operation == "FRACT"]
    fu = fz = None
    for f in fr:
        if not f.inputs[0].links:
            continue
        d = f.inputs[0].links[0].from_node
        if d.bl_idname != "ShaderNodeMath" or not d.inputs[0].links:
            continue
        src = d.inputs[0].links[0].from_socket
        if src.name == "Z" and fz is None:
            fz = f.outputs[0]
        elif fu is None:
            fu = f.outputs[0]
    mul = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeMix" and n.data_type == "RGBA"
                and n.blend_type == "MULTIPLY" and n.inputs[7].links
                and n.inputs[7].links[0].from_node.bl_idname == "ShaderNodeCombineColor"), None)
    if mul is None or not mul.inputs[6].links:
        return None
    dark = mul.inputs[6].links[0].from_node
    r1 = dark.inputs["Factor"].links[0].from_socket if dark.inputs["Factor"].links else None
    if None in (fu, fz, r1):
        return None
    return fu, fz, r1, mul


def _sel(nt, cond, a, b):
    """cond ? b : a（cond 为 0/1）。a、b 为浮点 socket 或数。"""
    return _math(nt, "ADD", _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", 1.0, cond), a), _math(nt, "MULTIPLY", cond, b))


def _safe(nt, x):
    """把接近 0 的分母推开，保留符号。"""
    s = _math(nt, "SIGN", x)
    s = _math(nt, "ADD", s, _math(nt, "COMPARE", s, 0.0))   # sign(0) → 1
    return _math(nt, "MULTIPLY", s, _math(nt, "MAXIMUM", _math(nt, "ABSOLUTE", x), EPS))


def _exit(nt, p, d, lo, hi):
    """一维：从 p 沿 d 走到 [lo, hi] 边界的距离（参数 t）。"""
    ds = _safe(nt, d)
    pos = _math(nt, "GREATER_THAN", d, 0.0)
    return _math(nt, "DIVIDE", _math(nt, "SUBTRACT", _sel(nt, pos, lo, hi), p), ds)


def _col(nt, c):
    return P.lin(c)


def build(mat):
    if mat.get("v4_interior") or mat.name not in FAC:
        return False
    nt = mat.node_tree
    h = _hooks(nt)
    if h is None:
        return False
    fu, fz, r1, mul = h
    fh, cell, win, winz = FAC[mat.name]
    geo = _n(nt, "ShaderNodeNewGeometry")
    sN = _n(nt, "ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sN.inputs[0])
    sI = _n(nt, "ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Incoming"], sI.inputs[0])
    Nx, Ny, Nz = sN.outputs
    Ix, Iy, Iz = sI.outputs
    # 光线方向 d = -I，分解到 切向 T=(-Ny,Nx,0)（与 realism.facade 的 u 同向）、竖向、向墙内
    du = _math(nt, "SUBTRACT", _math(nt, "MULTIPLY", Ny, Ix), _math(nt, "MULTIPLY", Nx, Iy))
    dz = _math(nt, "MULTIPLY", Iz, -1.0)
    dn = _math(nt, "MAXIMUM", _math(nt, "ADD", _math(nt, "ADD", _math(nt, "MULTIPLY", Nx, Ix),
                                                      _math(nt, "MULTIPLY", Ny, Iy)),
                                     _math(nt, "MULTIPLY", Nz, Iz)), 0.02)
    pu = _math(nt, "MULTIPLY", fu, cell)
    pz = _math(nt, "MULTIPLY", fz, fh)
    # 窗洞（玻璃）范围，单位 m
    u0, u1 = (win[0] + FR * 0.5) * cell, (win[1] - FR * 0.5) * cell
    z0, z1 = (winz[0] + FR) * fh, (winz[1] - FR) * fh
    # 1) 窗套：深 REVEAL 的窗洞内侧
    tg = _math(nt, "DIVIDE", REVEAL, dn)
    tru = _exit(nt, pu, du, u0, u1)
    trz = _exit(nt, pz, dz, z0, z1)
    tr = _math(nt, "MINIMUM", tru, trz)
    in_rev = _math(nt, "LESS_THAN", tr, tg)                       # 1 = 看到窗套
    rev_side = _math(nt, "LESS_THAN", tru, trz)                   # 1 = 左右侧面，0 = 上下
    rev_top = _math(nt, "GREATER_THAN", dz, 0.0)
    # 窗套明暗：上面（窗楣底面）最暗，左右中等，下面（窗台）最亮
    rev_v = _sel(nt, rev_top, 0.95, 0.45)
    rev_v = _sel(nt, rev_side, rev_v, 0.7)
    # 2) 房间：玻璃面在 REVEAL 处，房间宽 = 开间 [0, cell]、高 = 一层 [0, fh]、进深 DEPTH
    tb = _math(nt, "DIVIDE", REVEAL + DEPTH, dn)
    ts = _exit(nt, pu, du, 0.0, cell)
    tv = _exit(nt, pz, dz, 0.0, fh)
    t = _math(nt, "MINIMUM", tb, _math(nt, "MINIMUM", ts, tv))
    cmp = _n(nt, "ShaderNodeMath", operation="COMPARE")
    nt.links.new(t, cmp.inputs[0])
    nt.links.new(tb, cmp.inputs[1])
    cmp.inputs[2].default_value = 1e-4
    hit_b = cmp.outputs[0]
    hit_s = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", 1.0, hit_b), _math(nt, "LESS_THAN", ts, tv))
    hit_v = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", 1.0, hit_b), _math(nt, "SUBTRACT", 1.0, _math(nt, "LESS_THAN", ts, tv)))
    up = _math(nt, "GREATER_THAN", dz, 0.0)
    hit_ceil = _math(nt, "MULTIPLY", hit_v, up)
    # 命中点高度（m，从本层楼板算起）：判断家具剪影
    hz = _math(nt, "ADD", pz, _math(nt, "MULTIPLY", t, dz))
    low = _math(nt, "LESS_THAN", hz, 0.9)
    # 每窗随机：房间墙色、亮度、是否开灯
    wn = r1  # 0–1
    wall = _mix(nt, wn, _col(nt, "#c9c2b4"), _col(nt, "#b4bcc0"))
    c = _mix(nt, hit_s, wall, _mix(nt, 0.25, wall, (0, 0, 0, 1)))             # 侧墙稍暗
    c = _mix(nt, hit_v, c, _col(nt, "#5d564e"))                                 # 地面
    c = _mix(nt, hit_ceil, c, _col(nt, "#e4e3de"))                              # 天花
    furn = _math(nt, "MULTIPLY", low, _math(nt, "SUBTRACT", 1.0, hit_v))
    c = _mix(nt, _math(nt, "MULTIPLY", furn, 0.75), c, _col(nt, "#2a2724"))    # 桌椅柜子剪影
    # 室内比室外暗：0.07–0.2 倍，再按距离衰减
    k = _math(nt, "ADD", 0.07, _math(nt, "MULTIPLY", _math(nt, "FRACT", _math(nt, "MULTIPLY", wn, 7.31)), 0.13))
    fall = _math(nt, "EXPONENT", _math(nt, "MULTIPLY", t, _math(nt, "MULTIPLY", dn, -0.12)))
    kk = _math(nt, "MULTIPLY", k, fall)
    kc = _n(nt, "ShaderNodeCombineColor")
    for i in range(3):
        nt.links.new(kk, kc.inputs[i])
    dimm = _n(nt, "ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    dimm.inputs["Factor"].default_value = 1.0
    nt.links.new(c, dimm.inputs[6])
    nt.links.new(kc.outputs[0], dimm.inputs[7])
    room = dimm.outputs[2]
    # 窗套（墙色，按朝向明暗）
    revc = _n(nt, "ShaderNodeCombineColor")
    rv = _math(nt, "MULTIPLY", rev_v, 0.75)
    for i in range(3):
        nt.links.new(rv, revc.inputs[i])
    out = _mix(nt, in_rev, room, revc.outputs[0])
    # 替换原来的“窗内”颜色
    old = mul.outputs[2]
    for l in list(old.links):
        nt.links.new(out, l.to_socket)
    # 约 10% 的窗开灯：天花和后墙轻微自发光（只在玻璃区域、看到房间时）
    b = P.bsdf_of(mat)
    lit = _math(nt, "GREATER_THAN", _math(nt, "FRACT", _math(nt, "MULTIPLY", wn, 13.7)), 0.9)
    em = _math(nt, "MULTIPLY", lit, _math(nt, "SUBTRACT", 1.0, in_rev))
    em = _math(nt, "MULTIPLY", em, _math(nt, "ADD", hit_ceil, _math(nt, "MULTIPLY", hit_b, 0.35)))
    return dict(mat=mat, emit=em, bsdf=b)


def apply(mode=None):
    n = 0
    for m in bpy.data.materials:
        if m.node_tree and m.name in FAC:
            r = build(m)
            if not r:
                continue
            nt, b, em = m.node_tree, r["bsdf"], r["emit"]
            # 只在窗玻璃（inner）处发光：沿用 _window 的 inner = 粗糙度 Mix 的 Factor
            rmix = b.inputs["Roughness"].links[0].from_node if b.inputs["Roughness"].links else None
            if rmix is not None and rmix.inputs["Factor"].links and not b.inputs["Emission Strength"].links:
                inner = rmix.inputs["Factor"].links[0].from_socket
                s = _math(nt, "MULTIPLY", _math(nt, "MULTIPLY", em, inner), 1.6)
                nt.links.new(s, b.inputs["Emission Strength"])
                b.inputs["Emission Color"].default_value = P.lin("#ffe7c4")
            m["v4_interior"] = 1
            n += 1
    sc = bpy.context.scene
    sc["v4_interior"] = n
    print("interior_v4:", n, "materials")
    return n

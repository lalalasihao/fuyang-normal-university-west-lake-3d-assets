"""V4 第八轮（看第七轮预览和 Gemini 审片意见后的修改）。作为 upgrade_v4.py 的第 13 步 round8 应用。

  outskirts 雪后校外一片纯白、楼像摆在白纸上：卫星底图 sat / 远景地面 sat_far 的积雪原来是覆盖率 × 0.8，几乎全白。
            改为按底图明暗分配：田地、空地（亮）积雪多，道路、村庄、树林（暗）积雪少，整体上限约 0.6，
            雪后从高处看仍能读出路网和地块。周边城区立面（fac_village_v3 / fac_tower_v3 / fac_res_v3 / fac_shop_v3）
            不跟校内一起加强窗内灯光：阴天、雪天强度只加到 1.6 + 0.8（第七轮是 + 5.0），开灯比例不变，远处楼群不再像满屏亮点。
  water     水面（南秀园水轴、逸夫广场八角水池）：晴天原来是很深的饱和蓝，像一块蓝色镜面；阴天、雪天混到 #2a3134，
            在白雪中间黑得像个洞。改为晴天偏灰的深青色、细波纹加强；阴天混到冷灰蓝，积雪后表面略毛（粗糙度 0.03 → 0.16，
            读成冬季静水、薄冰），不画结冰白面（冬季水面状态未证实）。
  paving    景行楼北广场（铺装）积雪比书林广场（草地、树）慢得多，第 64 s 还是薄薄一层，下一镜就是厚雪。
            铺装类（不含跑道、球场、塑胶桥面）的覆盖率改为 max(铺装覆盖率, 0.8 × 草地覆盖率)：跟着草地一起变白，
            雪后终值从 0.64 升到 0.77；道路、跑道不变。
  flag      逸夫广场国旗（Wave 修改器）原来只向一侧鼓起约 0.1–0.3 m，侧面看是一块平板。振幅 0.22 m → 0.9 m、
            波更宽更密（宽 1.1 m、窄度 0.8）、波速 0.045 → 0.12 m/帧，读成风中飘动。
  recut     分镜精简：36 镜 → 28 镜（SHOTS 见下）。删去重复镜头（北门、体育馆、博雅西苑、西操场、汉风楼的第二次，校名门柱），
            景行楼、逸夫图书馆、南秀园、北门延长到 4–4.5 s，雪后段多数 5 s；南门转阴从 9 s 压到 6 s。
            正片延长到 3660 帧（122 s）：最后一镜按原 S26 末速度外推 2 s，片尾字幕后留出淡出余韵。
            天气时间线、配乐节点不变（第 3600 帧以后天气保持终值）。车辆关键帧改为线性外推，最后 2 s 车不停。
"""
import os

import bpy

import round7_v4 as R7

STEPS = ("outskirts", "water", "paving", "flag", "recut")
COLL = "V4_第八轮分镜相机"
END = 3660
NEW = dict

# ------------------------------------------------------------------------------------------------ 分镜表
SHOTS = [
    # —— 晴天（0–41.5 s）
    ("C01", 1, 165, ("src", "S01", 1)),                 # 高空开场（片名）
    ("C02", 166, 285, ("src", "S02", 181)),             # 北门（从更高处落下，接开场不跳）
    ("C03", 286, 405, ("src", "S05", 511)),             # 景行楼（太阳转 330°）
    ("C04", 406, 495, R7.SHOTS[4][3]),                  # 体育馆（第七轮新机位）
    ("C05", 496, 600, ("src", "S08", 871)),             # 西操场
    ("C06", 601, 720, ("src", "S06", 631)),             # 书林广场 → 正行楼
    ("C07", 721, 840, ("src", "S07", 751)),             # 逸夫图书馆
    ("C08", 841, 975, NEW(camera=[[-48, -322, 28], [-24, -320, 27]], target=[[-36, -190, 2], [-32, -186, 2]], lens=28,
                          subject="南秀园：在中轴南端上空横移，顺着水池看向北面的逸夫图书馆（雪后 C22 是同一位置的推进）")),
    ("C09", 976, 1065, ("src", "S09", 1006)),           # 追梦桥
    ("C10", 1066, 1155, R7.SHOTS[10][3]),               # 博雅西苑
    ("C11", 1156, 1245, ("src", "S10", 1126)),          # 笃行楼
    # —— 转阴、初雪（41.5–70 s）
    ("C12", 1246, 1425, ("src", "S11", 1246)),          # 南门，镜头内天气转阴（原 S11→S12 连续轨迹）
    ("C13", 1426, 1515, R7.SHOTS[16][3]),               # 谨园
    ("C14", 1516, 1620, ("src", "S13", 1531)),          # 汉风楼
    ("C15", 1621, 1740, ("src", "S14", 1681)),          # 逸夫广场开始落雪（国旗）
    ("C16", 1741, 1860, ("src", "S15", 1801)),          # 景行楼北广场地面渐白
    ("C17", 1861, 1980, R7.SHOTS[20][3]),               # 博雅东苑上空向西，校园中心整体变白
    ("C18", 1981, 2100, R7.SHOTS[19][3]),               # 书林广场积雪
    # —— 雪后（70–122 s）
    ("C19", 2101, 2250, ("src", "S17", 2101)),          # 高空雪后全景
    ("C20", 2251, 2400, ("src", "S19", 2401)),          # 景行楼（与 C03 晴雪对比）
    ("C21", 2401, 2550, R7.SHOTS[24][3]),               # 逸夫广场：八角水池、花坛
    ("C22", 2551, 2700, ("src", "S20", 2551)),          # 南秀园中轴
    ("C23", 2701, 2850, ("src", "S21", 2701)),          # 博雅东苑
    ("C24", 2851, 3000, R7.SHOTS[30][3]),               # 追梦桥雪景
    ("C25", 3001, 3150, ("src", "S23", 3001)),          # 躬行楼群
    ("C26", 3151, 3300, ("src", "S24", 3151)),          # 南操场
    ("C27", 3301, 3450, ("src", "S25", 3301)),          # 南门（与 C12 晴雪对比）
    ("C28", 3451, END, ("src", "S26", 3451)),           # 高空收尾（片尾署名，末 2 s 外推）
]
SUN = ("C03", 331, 421)     # 第七轮太阳关键帧在 C04 的 331 / 421 帧，移到新 C03


def _nodes(m, t):
    return [x for x in m.node_tree.nodes if x.bl_idname == t]


# ------------------------------------------------------------------------------------------------ outskirts
CITY_FAC = ("fac_village_v3", "fac_tower_v3", "fac_res_v3", "fac_shop_v3")


def outskirts():
    import weather_v4 as W
    n = 0
    for name in ("sat", "sat_far"):
        m = bpy.data.materials.get(name)
        if m is None or m.get("v4_outskirts8"):
            continue
        nt = m.node_tree
        mix = next(x for x in nt.nodes if x.bl_idname == "ShaderNodeMixShader" and x.inputs[0].links)
        fac = mix.inputs[0].links[0].from_socket
        img = next(x for x in _nodes(m, "ShaderNodeTexImage"))
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        nt.links.new(img.outputs["Color"], bw.inputs[0])
        # 底图亮处（田地、空地）积雪多，暗处（道路、村庄屋顶阴影、树林）少；整体上限约 0.6
        k = W.rng(nt, bw.outputs[0], 0.06, 0.30, 0.25, 0.75)
        nt.links.new(W.M(nt, "MULTIPLY", fac, k), mix.inputs[0])
        m["v4_outskirts8"] = 1
        n += 1
    nl = 0
    for name in CITY_FAC:
        m = bpy.data.materials.get(name)
        if m is None or not m.get("v4_lights7") or m.get("v4_citylights8"):
            continue
        hits = [x for x in m.node_tree.nodes if x.bl_idname == "ShaderNodeMath" and x.operation == "MULTIPLY"
                and abs(x.inputs[1].default_value - 5.0) < 1e-6]
        for x in hits:
            x.inputs[1].default_value = 0.8
        m["v4_citylights8"] = 1
        nl += len(hits)
    return dict(ground=n, city_light_nodes=nl)


# ------------------------------------------------------------------------------------------------ water
def water():
    import weather_v4 as W
    m = bpy.data.materials.get("water")
    if m is None or m.get("v4_water8"):
        return dict(water=0)
    nt = m.node_tree
    mx = nt.nodes["Mix"]
    mx.inputs[6].default_value = (0.030, 0.046, 0.052, 1)       # 晴：偏灰的深青（原 0.014/0.042/0.058 饱和蓝）
    mx.inputs[7].default_value = (0.105, 0.125, 0.140, 1)       # 阴、雪：冷灰蓝（原 #2a3134 近黑）
    b = next(x for x in nt.nodes if x.bl_idname == "ShaderNodeBsdfPrincipled")
    nt.links.new(W.M(nt, "ADD", 0.03, W.M(nt, "MULTIPLY", W.attr(nt, "w_paving"), 0.2)), b.inputs["Roughness"])
    nz = nt.nodes["Noise Texture"]
    nz.inputs["Scale"].default_value = 1.6
    nz.inputs["Detail"].default_value = 4.0
    nt.nodes["Bump"].inputs["Strength"].default_value = 0.22
    m["v4_water8"] = 1
    return dict(water=1)


# ------------------------------------------------------------------------------------------------ paving
def paving():
    import weather_v4 as W
    n = 0
    for m in bpy.data.materials:
        if not (m.node_tree and str(m.get("v4_snow", "")).startswith("paving:")) or m.get("v4_paving8"):
            continue
        if m.name.startswith(W.THIN_SNOW):
            continue
        nt = m.node_tree
        att = [x for x in nt.nodes if x.bl_idname == "ShaderNodeAttribute" and x.attribute_name == "w_paving"
               and x.attribute_type == "VIEW_LAYER" and x.outputs["Fac"].links]
        if not att:
            continue
        for a in att:
            targets = [l.to_socket for l in a.outputs["Fac"].links]
            boosted = W.M(nt, "MAXIMUM", a.outputs["Fac"], W.M(nt, "MULTIPLY", W.attr(nt, "w_grass"), 0.8))
            for s in targets:
                nt.links.new(boosted, s)
        m["v4_paving8"] = 1
        n += 1
    return dict(materials=n)


# ------------------------------------------------------------------------------------------------ flag
def flag():
    n = 0
    for o in bpy.data.objects:
        if not o.name.startswith("国旗"):
            continue
        for w in o.modifiers:
            if w.type == "WAVE":
                w.height, w.speed, w.width, w.narrowness = 0.9, 0.12, 1.1, 0.8
                o["v4_flag8"] = 1
                n += 1
    return dict(flags=n)


# ------------------------------------------------------------------------------------------------ recut
def recut():
    sc = bpy.context.scene
    st = R7.recut(shots=SHOTS, end=END, sun=SUN, coll_name=COLL, remove=("V4_26镜相机", R7.COLL, COLL),
                  note="第八轮精简：28 镜，正片 122 s（第 3601–3660 帧为片尾余韵）", extend_last=END - 3600)
    # 车辆：第 3600 帧以后按最后一段速度继续开（offset_factor 超过 1 时 Follow Path 停在终点，车道尽头在画面外）
    nc = 0
    for o in bpy.data.objects:
        if o.name.startswith(("行驶车辆", "校内行驶车辆")) and o.parent is None:
            for fc in R7._fcurves(o):
                if fc.data_path.endswith("offset_factor"):
                    fc.extrapolation = "LINEAR"
                    nc += 1
    st["cars_extrapolated"] = nc
    st["frame_end"] = sc.frame_end
    return st


def apply(mode=None, steps=None):
    steps = steps or [k for k in os.environ.get("V4_ROUND8_STEPS", ",".join(STEPS)).split(",") if k]
    st = {}
    for k in steps:
        st[k] = globals()[k]()
    print("round8_v4:", st)
    bpy.context.scene["v4_round8"] = str(st)
    return st

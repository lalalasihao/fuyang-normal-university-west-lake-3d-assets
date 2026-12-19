"""V4 第七轮（2026-12-19，看第六轮预览后的修改）。作为 upgrade_v4.py 的第 12 步 round7 应用。

  cars    车流：V3 留下的行驶车辆关键帧只到第 1620 帧（54 s），之后全部停住，雪天段（66 s 以后）路上的车都是静止的。
          每辆车按原速度一直开到第 3600 帧，开到车道尽头就回到车道起点（车道两端都在校外远处或画面外）；车轮驱动器读同一个值，跟着转。
  lights  窗内灯光：原来约 10% 的窗开灯、只有天花发光、强度 1.6，白天几乎看不出（像拉了米色窗帘）。
          改为：晴天保持原样（白天从外面本来就看不太到室内灯）；阴天和雪天按 w_overcast 加强到约 4 倍，开灯的窗增加到约 25%，
          整个房间（含地面、侧墙）都有一层灯光，俯拍也看得到；灯色更暖。
  recut   重排分镜：26 镜改为 36 镜，多数 3 s；总长 120 s、天气时间线、配乐节点不变（片头另渲，接在前面）。
          保留下来的老镜头直接截取原轨迹中最好的一段（逐帧照抄位置和朝向，速度不变）；新增 12 个机位，位置按官方平面图、
          卫星图和 720 云全景核对。景行楼当主体的时间从 23 s 降到 6 s，原 S04（挑檐底面闯进画面）不再使用。
          太阳转 330° 的区间跟着景行楼晴天镜头移到新帧号。相机轨迹重新导出到 公共资源/相机轨迹/。
"""
import csv
import json
import math
import os

import bpy
from mathutils import Vector

import camera_v4 as C

HERE = os.path.dirname(os.path.abspath(__file__))
TRACK_DIR = os.path.join(os.path.dirname(HERE), "相机轨迹")
STEPS = ("cars", "lights", "recut")
COLL = "V4_第七轮分镜相机"

# ------------------------------------------------------------------------------------------------ 分镜表
# (编号, 起始帧, 结束帧, 来源) 来源：("src", 老镜头, 老镜头里的起始帧) 逐帧照抄；或 dict(camera, target, lens) 新机位
NEW = dict
SHOTS = [
    # —— 晴天（0–41 s）
    ("C01", 1, 165, ("src", "S01", 1)),                 # 高空开场（片名）
    ("C02", 166, 255, ("src", "S02", 211)),             # 北门
    ("C03", 256, 330, ("src", "S03", 316)),             # 北门门柱校名
    ("C04", 331, 420, ("src", "S05", 531)),             # 景行楼（太阳转 330°）
    ("C05", 421, 510, NEW(camera=[[24, 254, 38], [6, 262, 36]], target=[[-72, 344, 13], [-80, 346, 13]], lens=28,
                          subject="体育馆：从东南角看东立面（红字“体育馆”）和南立面、大挑檐屋顶")),
    ("C06", 511, 600, ("src", "S08", 886)),             # 西操场
    ("C07", 601, 690, ("src", "S06", 646)),             # 书林广场 → 正行楼
    ("C08", 691, 780, ("src", "S07", 766)),             # 逸夫图书馆
    ("C09", 781, 870, NEW(camera=[[2, -262, 44], [2, -235, 44]], target=[[-34, -236, 0], [-34, -207, 0]], lens=28,
                          subject="南秀园：从东侧横移，中轴水池、两排树，背景躬行楼")),
    ("C10", 871, 960, ("src", "S09", 1006)),            # 追梦桥
    ("C11", 961, 1050, NEW(camera=[[-298, -152, 78], [-310, -128, 76]], target=[[-428, -44, 4], [-432, -32, 4]], lens=32,
                           subject="博雅西苑（第二生活区）宿舍楼群和中间的信园食堂，从东南俯视")),
    ("C12", 1051, 1140, ("src", "S10", 1126)),          # 笃行楼
    ("C13", 1141, 1230, NEW(camera=[[-62, -232, 38], [-84, -242, 36]], target=[[-190, -122, 8], [-197, -119, 8]], lens=30,
                            subject="躬行楼 A–F 教学实验楼群，从东南中低空横移")),
    # —— 转阴、初雪（41–70 s）
    ("C14", 1231, 1350, ("src", "S11", 1231)),          # 南门（与 C15 连续）
    ("C15", 1351, 1500, ("src", "S12", 1351)),          # 南门，镜头内天气转阴
    ("C16", 1501, 1590, ("src", "S13", 1531)),          # 汉风楼
    ("C17", 1591, 1680, NEW(camera=[[62, -104, 30], [80, -110, 29]], target=[[150, -52, 6], [154, -50, 6]], lens=30,
                            subject="谨园（食堂，扇形楼）和东侧附楼，阴天")),
    ("C18", 1681, 1800, ("src", "S14", 1681)),          # 逸夫广场开始落雪
    ("C19", 1801, 1920, ("src", "S15", 1801)),          # 景行楼北广场地面渐白
    ("C20", 1921, 2010, NEW(camera=[[72, 176, 46], [64, 164, 44]], target=[[32, 108, 0], [29, 98, 0]], lens=26,
                            subject="书林广场：园林绿地、主路和桂花开始积雪，尽头正行楼")),
    ("C21", 2011, 2100, NEW(camera=[[262, 118, 128], [256, 150, 134]], target=[[20, 70, 0], [20, 86, 0]], lens=28,
                            subject="从博雅东苑上空向西，校园中心整体变白")),
    # —— 雪天（70–120 s）
    ("C22", 2101, 2220, ("src", "S17", 2101)),          # 高空雪后全景
    ("C23", 2221, 2310, ("src", "S18", 2311)),          # 北门
    ("C24", 2311, 2400, ("src", "S19", 2431)),          # 景行楼（与 C04 晴雪对比）
    ("C25", 2401, 2490, NEW(camera=[[-6, -130, 15], [-6, -114, 13]], target=[[-5, -64, 6], [-5, -52, 8]], lens=30,
                            subject="逸夫广场：八角水池、紫红叶花坛和树丛积雪，推向图书馆")),
    ("C26", 2491, 2580, ("src", "S20", 2581)),          # 南秀园
    ("C27", 2581, 2670, ("src", "S21", 2731)),          # 博雅东苑
    ("C28", 2671, 2760, NEW(camera=[[322, 148, 42], [312, 166, 42]], target=[[230, 240, 10], [224, 246, 10]], lens=30,
                            subject="汉风楼雪景，从东南看 A 栋和北侧院落")),
    ("C29", 2761, 2850, ("src", "S22", 2881)),          # 体育馆
    ("C30", 2851, 2940, NEW(camera=[[-22, 158, 30], [-26, 184, 30]], target=[[-108, 208, 0], [-112, 214, 0]], lens=28,
                            subject="西操场雪景：跑道、球场和西侧看台")),
    ("C31", 2941, 3030, NEW(camera=[[-236, 62, 34], [-252, 50, 32]], target=[[-308, -18, 6], [-314, -20, 6]], lens=32,
                            subject="追梦桥雪景，从东北看向西南")),
    ("C32", 3031, 3120, NEW(camera=[[-402, 162, 72], [-422, 150, 70]], target=[[-430, -2, 4], [-433, -12, 4]], lens=30,
                            subject="博雅西苑雪景，从北向南俯视")),
    ("C33", 3121, 3210, ("src", "S23", 3031)),          # 躬行楼
    ("C34", 3211, 3300, ("src", "S24", 3181)),          # 南操场
    ("C35", 3301, 3450, ("src", "S25", 3301)),          # 南门（与 C14 晴雪对比）
    ("C36", 3451, 3600, ("src", "S26", 3451)),          # 高空收尾（片尾署名）
]
SUN_SHOT = "C04"           # 景行楼正面朝北：晴天镜头里太阳转到 330°


# ------------------------------------------------------------------------------------------------ cars
def _fcurves(id_data):
    ad = id_data.animation_data
    if not ad or not ad.action:
        return []
    out = []
    for l in ad.action.layers:
        for st in l.strips:
            for bag in st.channelbags:
                out += list(bag.fcurves)
    return out


def cars():
    sc = bpy.context.scene
    end = sc.frame_end
    n = 0
    for o in bpy.data.objects:
        if not (o.name.startswith(("行驶车辆", "校内行驶车辆")) and o.parent is None):
            continue
        fc = next((f for f in _fcurves(o) if f.data_path.endswith("offset_factor")), None)
        if fc is None or len(fc.keyframe_points) != 2:
            continue
        (f0, v0), (f1, v1) = fc.keyframe_points[0].co[:], fc.keyframe_points[1].co[:]
        if f1 >= end:
            continue
        v = (v1 - v0) / (f1 - f0)
        pts = [(f0, v0)]
        f, x = f0, v0
        while True:
            if v > 1e-9 and x + v * (end - f) >= 1.0:
                fw = f + (1.0 - x) / v                       # 到达车道尽头
                pts.append((fw, 1.0))
                pts.append((fw + 0.01, 0.0))                 # 回到起点
                f, x = fw + 0.01, 0.0
            else:
                pts.append((end, x + v * (end - f)))
                break
        fc.keyframe_points.clear()
        fc.keyframe_points.add(len(pts))
        for kp, (a, b) in zip(fc.keyframe_points, pts):
            kp.co = (a, b)
            kp.interpolation = "LINEAR"
        fc.extrapolation = "CONSTANT"
        fc.update()
        n += 1
    return dict(cars=n)


# ------------------------------------------------------------------------------------------------ lights
def lights():
    import weather_v4 as W
    n = 0
    for m in bpy.data.materials:
        if not (m.get("v4_interior") and m.node_tree) or m.get("v4_lights7"):
            continue
        nt = m.node_tree
        b = next((x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"), None)
        if b is None or not b.inputs["Emission Strength"].links:
            continue
        smul = b.inputs["Emission Strength"].links[0].from_node          # (em × inner) × 1.6
        lit = next((x for x in nt.nodes if x.type == "MATH" and x.operation == "GREATER_THAN"
                    and abs(x.inputs[1].default_value - 0.9) < 1e-6 and x.inputs[0].links
                    and x.inputs[0].links[0].from_node.type == "MATH"
                    and x.inputs[0].links[0].from_node.operation == "FRACT"), None)
        add = next((x for x in nt.nodes if x.type == "MATH" and x.operation == "ADD" and x.inputs[1].links
                    and x.inputs[1].links[0].from_node.type == "MATH"
                    and abs(x.inputs[1].links[0].from_node.inputs[1].default_value - 0.35) < 1e-6), None)
        if smul.type != "MATH" or lit is None or add is None:
            print("round7 lights: 跳过", m.name)
            continue
        ov = W.attr(nt, "w_overcast")
        # 开灯比例：晴 10% → 阴/雪 25%
        nt.links.new(W.M(nt, "SUBTRACT", 0.9, W.M(nt, "MULTIPLY", ov, 0.15)), lit.inputs[1])
        # 整个房间一层灯光（俯拍看到的是地面），天花仍最亮
        out = add.outputs[0]
        targets = [l.to_socket for l in out.links]
        glow = W.M(nt, "ADD", out, 0.4)
        for s in targets:
            nt.links.new(glow, s)
        # 强度：晴 1.6 → 阴/雪 1.6 + 5.0 = 6.6
        nt.links.new(W.M(nt, "ADD", 1.6, W.M(nt, "MULTIPLY", ov, 5.0)), smul.inputs[1])
        b.inputs["Emission Color"].default_value = (1.0, 0.72, 0.42, 1.0)   # 约 #ffdcab（线性）
        m["v4_lights7"] = 1
        n += 1
    return dict(materials=n)


# ------------------------------------------------------------------------------------------------ recut
def _old_tracks():
    """按 camera_v4 重算老 26 镜的逐帧轨迹：frame → (位置, 注视点)，以及各镜焦距。"""
    d, shots = C.load()
    tr, lens = {}, {}
    for g in C.groups(shots):
        ck, tk = C.group_keys(g, "camera_waypoints_m"), C.group_keys(g, "target_waypoints_m")
        at = C.arc_param(g, ck)
        for f in range(g[0]["start_frame"], g[-1]["end_frame"] + 1):
            tr[f] = (at(f), C.hermite(tk, f))
        for s in g:
            lens[s["id"]] = s["lens_mm"]
    span = {}
    for g in C.groups(shots):            # 连续相机组（S11→S12）可以跨镜头截取
        for s in g:
            span[s["id"]] = (g[0]["start_frame"], g[-1]["end_frame"])
    return tr, lens, span


def _new_track(spec, f0, f1):
    s = dict(id="x", start_frame=f0, end_frame=f1, camera_waypoints_m=spec["camera"],
             target_waypoints_m=spec["target"], lens_mm=spec["lens"])
    g = [s]
    ck, tk = C.group_keys(g, "camera_waypoints_m"), C.group_keys(g, "target_waypoints_m")
    at = C.arc_param(g, ck)
    return {f: (at(f), C.hermite(tk, f)) for f in range(f0, f1 + 1)}


def _move_sun_keys(a_new, b_new, a_old=391, b_old=631):
    n = 0
    sun = bpy.data.objects.get("sun")
    owners = ([sun] if sun is not None else []) + [bpy.context.scene.world.node_tree]
    for idd in owners:
        for fc in _fcurves(idd):
            fr = {round(kp.co[0]) for kp in fc.keyframe_points}
            if not ({a_old, b_old} <= fr <= {1, a_old, b_old}):
                continue
            for kp in fc.keyframe_points:
                f = round(kp.co[0])
                if f in (a_old, b_old):
                    x = a_new if f == a_old else b_new
                    kp.handle_left.x += x - kp.co.x
                    kp.handle_right.x += x - kp.co.x
                    kp.co.x = x
            fc.update()
            n += 1
    return n


def _extrap(tr, f):
    """老轨迹末尾之后的帧（第八轮片尾延长 2 s）：按最后两帧的速度线性外推。"""
    last = max(k for k in tr if k <= f)
    (p1, t1), (p0, t0) = tr[last], tr[last - 1]
    n = f - last
    return p1 + (p1 - p0) * n, t1 + (t1 - t0) * n


def recut(export=True, shots=None, end=3600, sun=(SUN_SHOT, 391, 631), coll_name=COLL,
          remove=("V4_26镜相机", COLL), note="第七轮重排：36 镜", extend_last=0):
    """shots 默认第七轮 SHOTS；end 为正片最后一帧；sun=(镜头, 太阳关键帧原起点, 原终点)；
    extend_last：最后一镜允许超出来源镜头的帧数（按末速度外推）。"""
    sc = bpy.context.scene
    shots = shots or SHOTS
    old, olens, ospan = _old_tracks()
    # 检查分镜表：首尾相接、覆盖 1–end、来源帧在老镜头范围内
    prev = 0
    for k, (sid, a, b, src) in enumerate(shots):
        assert a == prev + 1, (sid, a, prev)
        prev = b
        if isinstance(src, tuple):
            s0, s1 = ospan[src[1]]
            ext = extend_last if k == len(shots) - 1 else 0
            assert s0 <= src[2] and src[2] + (b - a) <= s1 + ext, (sid, src, ospan[src[1]])
    assert prev == end, prev
    sc.frame_end = end
    # 删除旧相机和时间轴标记
    for name in remove:
        c = bpy.data.collections.get(name)
        if c is not None:
            for o in list(c.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.collections.remove(c)
    for m in list(sc.timeline_markers):
        sc.timeline_markers.remove(m)
    coll = bpy.data.collections.new(coll_name)
    sc.collection.children.link(coll)
    rows, summary = [], []
    for sid, a, b, src in shots:
        if isinstance(src, tuple):
            off = src[2] - a
            s1 = ospan[src[1]][1]
            tr = {}
            for f in range(a, b + 1):
                tr[f] = old[f + off] if f + off <= s1 else _extrap({k: old[k] for k in (s1 - 1, s1)}, f + off)
            lens = olens[src[1]]
            note = f"截取原 {src[1]} 第 {src[2]}–{src[2] + b - a} 帧（逐帧照抄）"
            subj = ""
        else:
            tr = _new_track(src, a, b)
            lens = src["lens"]
            note = "新机位"
            subj = src.get("subject", "")
        cam = bpy.data.objects.new("V4_" + sid, bpy.data.cameras.new("V4_" + sid))
        coll.objects.link(cam)
        cam.data.sensor_width = 36
        cam.data.lens = lens
        cam.data.clip_start, cam.data.clip_end = 0.3, 6000
        cam.rotation_mode = "QUATERNION"
        q0 = None
        sp = []
        for f in range(a, b + 1):
            loc, tgt = tr[f]
            q = (tgt - loc).to_track_quat("-Z", "Y")
            if q0 is not None and q.dot(q0) < 0:
                q.negate()
            q0 = q
            cam.location, cam.rotation_quaternion = loc, q
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_quaternion", frame=f)
            v = 0.0 if f == a else (loc - tr[f - 1][0]).length * 30
            sp.append(v)
            rows.append(dict(frame=f, shot=sid, camera=cam.name, x=round(loc.x, 4), y=round(loc.y, 4), z=round(loc.z, 4),
                             tx=round(tgt.x, 4), ty=round(tgt.y, 4), tz=round(tgt.z, 4), lens=lens, speed_m_s=round(v, 3)))
        for fc in _fcurves(cam):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
        mk = sc.timeline_markers.new(sid, frame=a)
        mk.camera = cam
        if a == 1:
            sc.camera = cam
        zmin = min(tr[f][0].z for f in tr)
        summary.append(dict(id=sid, start_frame=a, end_frame=b, seconds=round((b - a + 1) / 30, 2), lens_mm=lens,
                            source=note, subject=subj, min_height_m=round(zmin, 1),
                            max_speed_m_s=round(max(sp[1:]), 2), mean_speed_m_s=round(sum(sp[1:]) / (len(sp) - 1), 2)))
    sid_sun = next(x for x in shots if x[0] == sun[0])
    nsun = _move_sun_keys(sid_sun[1], sid_sun[2] + 1, sun[1], sun[2])
    sc["v4_shots"] = json.dumps([dict(id=s["id"], start=s["start_frame"], end=s["end_frame"], adjust=s["source"])
                                 for s in summary], ensure_ascii=False)
    sc.frame_set(1)
    if export:
        os.makedirs(TRACK_DIR, exist_ok=True)
        with open(os.path.join(TRACK_DIR, "V4_实际相机轨迹_逐帧.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        json.dump(dict(fps=30, frames=end, seconds=round(end / 30, 2), note=note, shots=summary),
                  open(os.path.join(TRACK_DIR, "V4_实际相机轨迹_分镜汇总.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    fast = [s for s in summary if s["min_height_m"] < 50 and s["max_speed_m_s"] > 10.0]
    return dict(shots=len(summary), sun_fcurves=nsun, too_fast=[(s["id"], s["max_speed_m_s"]) for s in fast])


def apply(mode=None, steps=None):
    steps = steps or [k for k in os.environ.get("V4_ROUND7_STEPS", ",".join(STEPS)).split(",") if k]
    st = {}
    for k in steps:
        st[k] = globals()[k]()
    print("round7_v4:", st)
    bpy.context.scene["v4_round7"] = str(st)
    return st

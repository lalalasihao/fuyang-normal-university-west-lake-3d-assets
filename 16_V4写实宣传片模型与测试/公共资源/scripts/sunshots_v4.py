"""景行楼镜头单独打光（2026-12-17，你选的方案）：只在 S04、S05 两个镜头里把太阳方位从 150° 转到 330°。

景行楼正面朝北，全片太阳在南偏东（150°，阜阳初冬上午），晴天镜头里它的正面一直在阴影里、发灰。全片转到 330° 会让
南门、逸夫图书馆、笃行楼一带逆光（对比见 日志/Mac渲染/V4太阳方位对比_150度与330度_720p试渲.jpg），所以只在
S04（第 391–510 帧）、S05（第 511–630 帧）里转：太阳灯、照明 HDRI 的旋转、相机看到的程序天空的太阳位置三处一起，
用常量插值在切镜那一帧跳变（第 391 帧转过去，第 631 帧转回来），镜头内部光照不变。切镜时阴影方向会跳，一般观众
不易察觉；S04、S05 都是晴天段，不涉及天气过渡。作为 upgrade_v4.py 的第 7 步 sunshots 应用。
"""
import math

import bpy

SHOTS = ((391, 631),)            # [起始帧, 结束帧+1)：S04 + S05
DELTA = math.radians(180.0)      # 150° → 330°
MARKS = {1} | {f for ab in SHOTS for f in ab}


def _keys(owner, path, base, delta, index=-1):
    """在 base 值上按 SHOTS 打关键帧：镜头内 base+delta，其余 base。"""
    def put(frame, v):
        if index >= 0:
            getattr(owner, path)[index] = v
            owner.keyframe_insert(path, index=index, frame=frame)
        else:
            setattr(owner, path, v)
            owner.keyframe_insert(path, frame=frame)
    put(1, base)
    for a, b in SHOTS:
        put(a, base + delta)
        put(b, base)
    return path


def _constant(id_data):
    ad = id_data.animation_data
    if not ad or not ad.action:
        return
    for l in ad.action.layers:
        for st in l.strips:
            for bag in st.channelbags:
                for f in bag.fcurves:
                        # 只改本脚本打的关键帧（帧号都在 1 / 切镜帧上），不碰其他动画
                        if {round(kp.co[0]) for kp in f.keyframe_points} <= MARKS:
                            for kp in f.keyframe_points:
                                kp.interpolation = "CONSTANT"


def apply(mode, seed=0):
    sc = bpy.context.scene
    if sc.get("v4_sunshots"):
        return 0
    n = 0
    sun = bpy.data.objects.get("sun")
    if sun is not None and not (sun.animation_data and sun.animation_data.action):
        base = sun.rotation_euler.z
        # 方位角增加 → 物体 z 旋转减少（world_v4：rotation z = 180° − SUN_AZ）
        _keys(sun, "rotation_euler", base, -DELTA, index=2)
        _constant(sun)
        n += 1
    w = sc.world
    for x in w.node_tree.nodes:
        if x.bl_idname == "ShaderNodeMapping":
            sock = x.inputs["Rotation"]
            _keys(sock, "default_value", sock.default_value[2], DELTA, index=2)
            n += 1
        elif x.bl_idname == "ShaderNodeTexSky":
            _keys(x, "sun_rotation", x.sun_rotation, DELTA)
            n += 1
    _constant(w.node_tree)
    sc.frame_set(1)
    sc["v4_sunshots"] = n
    print("sunshots_v4:", n)
    return n

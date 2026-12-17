"""V4 世界光照：13 目录的两张真实 HDRI（晴天散云 / 雪天阴云）在同一个世界节点里按 w_overcast 混合，
太阳灯强度 = 基准 × w_sun，雾（合成里的空气透视）随 w_mist 变化。全片固定曝光，不做自动曝光。

· 晴天 HDRI 里太阳的位置（方位 125.9°、高度角 37.9°，脚本读取像素自动求得）旋转到方位 SUN_AZ；
  太阳圆盘和光晕被截断（MAX_SKY），直射光由太阳灯给出，阴影方向与天空一致，强度可以被天气曲线控制。
· 阴天 HDRI 不截断（没有直射太阳），整体亮度 OVERCAST_STRENGTH，与晴天在同一曝光下的观感由测试帧校准。
· 太阳方位 150°（东南偏南）、高度角 37.9°：阜阳（北纬 32.9°）初冬上午 10–11 点的太阳位置范围内。
"""
import math
import os

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
HDRI = os.path.join(REPO, "13_写实渲染素材_CC0", "05_HDRI天空")
SUNNY = os.path.join(HDRI, "01_晴天散云_kloofendal_38d_partly_cloudy_puresky_2k.hdr")
OVERCAST = os.path.join(HDRI, "02_雪天阴云_kloofendal_overcast_puresky_2k.hdr")

SUN_AZ = 150.0
SUN_ENERGY = 4.2          # 晴天太阳灯基准（× w_sun）
SKY_STRENGTH = 1.0        # 晴天 HDRI（去掉太阳）强度
OVERCAST_STRENGTH = 1.35  # 阴天 HDRI 强度
MAX_SKY = 8.0             # 晴天 HDRI 截断值（去掉太阳圆盘）
EXPOSURE = -0.35


def hdri_sun(img):
    W, H = img.size
    a = np.array(img.pixels[:], np.float32).reshape(H, W, 4)[..., :3]
    lum = a @ np.array([0.2126, 0.7152, 0.0722])
    y, x = np.unravel_index(np.argmax(lum), lum.shape)
    u, v = (x + 0.5) / W, (y + 0.5) / H
    ang, el = (0.5 - u) * 2 * math.pi, (v - 0.5) * math.pi
    az = math.degrees(math.atan2(math.cos(ang) * math.cos(el), math.sin(ang) * math.cos(el))) % 360
    return az, math.degrees(el)


def _drv(target, path, prop, expr="v", index=-1):
    d = target.driver_add(path, index) if index >= 0 else target.driver_add(path)
    dr = d.driver
    dr.type = "SCRIPTED"
    v = dr.variables.new()
    v.name = "v"
    v.type = "SINGLE_PROP"
    v.targets[0].id_type = "SCENE"
    v.targets[0].id = bpy.context.scene
    v.targets[0].data_path = f'["{prop}"]'
    dr.expression = expr
    return d


def build(sun_obj=None):
    sc = bpy.context.scene
    # 相机直接看到的天空：沿用 V3 的程序天空 + 程序云（分辨率无关，4K 下仍清晰）；
    # 照明：13 目录的两张 2K HDRI（晴天散云 / 阴天）按 w_overcast 混合。用 Light Path「Is Camera Ray」分开。
    v3 = sc.world if sc.world and sc.world.node_tree else None
    cam_sky, cam_strength, sky_tex = None, 1.0, None
    if v3 is not None:
        w = v3
        w.name = "V4_晴阴混合天空"
        nt = w.node_tree
        bg0 = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
        if bg0 is not None and bg0.inputs["Color"].links:
            cam_sky = bg0.inputs["Color"].links[0].from_socket
            cam_strength = bg0.inputs["Strength"].default_value
            nt.nodes.remove(bg0)
        sky_tex = next((n for n in nt.nodes if n.type == "TEX_SKY"), None)
        for n in list(nt.nodes):
            if n.type == "OUTPUT_WORLD":
                nt.nodes.remove(n)
    else:
        w = bpy.data.worlds.new("V4_晴阴混合天空")
        w.use_nodes = True
        nt = w.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
    sc.world = w
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputWorld")
    im_s = bpy.data.images.load(SUNNY, check_existing=True)
    im_o = bpy.data.images.load(OVERCAST, check_existing=True)
    az_h, el_h = hdri_sun(im_s)
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(SUN_AZ - az_h))
    L.new(tc.outputs["Generated"], mp.inputs["Vector"])
    es = N.new("ShaderNodeTexEnvironment")
    es.image = im_s
    eo = N.new("ShaderNodeTexEnvironment")
    eo.image = im_o
    L.new(mp.outputs[0], es.inputs["Vector"])
    L.new(mp.outputs[0], eo.inputs["Vector"])
    cap = N.new("ShaderNodeVectorMath")
    cap.operation = "MINIMUM"
    cap.inputs[1].default_value = (MAX_SKY, MAX_SKY, MAX_SKY)
    L.new(es.outputs["Color"], cap.inputs[0])
    ms = N.new("ShaderNodeVectorMath")
    ms.operation = "SCALE"
    L.new(cap.outputs[0], ms.inputs[0])
    ms.inputs["Scale"].default_value = SKY_STRENGTH
    mo = N.new("ShaderNodeVectorMath")
    mo.operation = "SCALE"
    L.new(eo.outputs["Color"], mo.inputs[0])
    mo.inputs["Scale"].default_value = OVERCAST_STRENGTH
    mx = N.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.label = "overcast_mix"
    L.new(ms.outputs[0], mx.inputs[6])
    L.new(mo.outputs[0], mx.inputs[7])
    _drv(mx.inputs["Factor"], "default_value", "w_overcast")
    bg = N.new("ShaderNodeBackground")
    if cam_sky is not None:
        # 相机看到：晴天 = 程序天空和云 × V3 强度；阴天 = 阴天 HDRI（无细节，2K 足够）
        cs = N.new("ShaderNodeVectorMath")
        cs.operation = "SCALE"
        L.new(cam_sky, cs.inputs[0])
        cs.inputs["Scale"].default_value = cam_strength
        cm = N.new("ShaderNodeMix")
        cm.data_type = "RGBA"
        L.new(cs.outputs[0], cm.inputs[6])
        L.new(mo.outputs[0], cm.inputs[7])
        _drv(cm.inputs["Factor"], "default_value", "w_overcast")
        lp = N.new("ShaderNodeLightPath")
        sel = N.new("ShaderNodeMix")
        sel.data_type = "RGBA"
        L.new(lp.outputs["Is Camera Ray"], sel.inputs["Factor"])
        L.new(mx.outputs[2], sel.inputs[6])
        L.new(cm.outputs[2], sel.inputs[7])
        L.new(sel.outputs[2], bg.inputs["Color"])
        if sky_tex is not None:
            sky_tex.sun_rotation = math.radians(SUN_AZ)
            sky_tex.sun_elevation = math.radians(el_h)
    else:
        L.new(mx.outputs[2], bg.inputs["Color"])
    L.new(bg.outputs[0], out.inputs["Surface"])
    # sun lamp: reuse V3's lamp object if present
    if sun_obj is None:
        sun_obj = bpy.data.objects.get("sun")
    if sun_obj is None:
        sd = bpy.data.lights.new("sun", "SUN")
        sun_obj = bpy.data.objects.new("sun", sd)
        sc.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(90 - el_h), 0, math.radians(180 - SUN_AZ))
    sd = sun_obj.data
    sd.color = (1.0, 0.95, 0.88)
    sd.angle = math.radians(0.6)
    _drv(sd, "energy", "w_sun", f"v*{SUN_ENERGY}")
    # 云层遮挡时阴影变软（太阳视角 0.6° → 6°）
    _drv(sd, "angle", "w_cloud", "0.0105+max(0,v-0.2)*0.12")
    sc.view_settings.exposure = EXPOSURE
    w["v4_hdri"] = dict(sunny=os.path.basename(SUNNY), overcast=os.path.basename(OVERCAST),
                        hdri_sun_az=round(az_h, 1), hdri_sun_el=round(el_h, 1), rotate_deg=round(SUN_AZ - az_h, 1))
    return sun_obj, az_h, el_h


def haze(color_clear="#a9bccd", color_snow="#dfe3e7"):
    """合成里的空气透视：Mist 通道 × (0.1 + w_mist×0.9)，颜色随阴天从蓝灰变成灰白。"""
    sc = bpy.context.scene
    sc.view_layers[0].use_pass_mist = True
    sc.world.mist_settings.start = 30
    sc.world.mist_settings.depth = 1400
    sc.world.mist_settings.falloff = "QUADRATIC"
    sc.render.compositor_device = "CPU"
    ng = bpy.data.node_groups.new("V4_haze", "CompositorNodeTree")
    sc.compositing_node_group = ng
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    out = ng.nodes.new("NodeGroupOutput")
    amt = ng.nodes.new("ShaderNodeMath")
    amt.operation = "MULTIPLY"
    ng.links.new(rl.outputs["Mist"], amt.inputs[0])
    _drv(amt.inputs[1], "default_value", "w_mist", "0.1+v*0.9")
    col = ng.nodes.new("ShaderNodeMix")
    col.data_type = "RGBA"
    _drv(col.inputs["Factor"], "default_value", "w_overcast")
    from pbr_v4 import lin
    col.inputs[6].default_value = lin(color_clear)
    col.inputs[7].default_value = lin(color_snow)
    mx = ng.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    ng.links.new(amt.outputs[0], mx.inputs["Factor"])
    ng.links.new(rl.outputs["Image"], mx.inputs[6])
    ng.links.new(col.outputs[2], mx.inputs[7])
    ng.links.new(mx.outputs[2], out.inputs[0])
    return ng

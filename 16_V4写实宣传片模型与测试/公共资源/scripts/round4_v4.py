"""V4 第四轮修正（全片 720p 预览检查后）：upgrade_v4 的第 9 步 round4。

  interior  立面窗户室内视差（interior_v4.py）：窗套深度 + 假房间，约 10% 窗户开灯。
  leafspec  晴天逆光镜头（S06 等）里树冠上一簇簇白点，像初冬开花：是叶片卡片对太阳的镜面高光
            （Specular 0.5、粗糙度 0.45）。九种树叶材质 v3_leaf_* 改为 Specular 0.2、粗糙度 0.65，只剩柔和的光泽。
  dustgate  顺带修的小问题：积雪遮罩里“初期零星薄雪”一项在覆盖率为 0 时仍有最多 0.18 的白（weather_v4.cover_mask
            的阈值偏移），晴天草地、铺装、树叶会被轻微提亮。乘一个闸门 min(覆盖率×20, 1)：覆盖率 ≥ 0.05 时与原来
            完全一样，覆盖率为 0 时为 0。
  grade     雪景发白发灰：合成里雾量上限 0.3+0.7×w_mist → 0.3+0.4×w_mist，雪天雾色 #dfe3e7 → #cfd6dc；
            末尾加亮度 / 对比度，按 w_overcast 加对比 ×14、亮度 −2（晴天为 0，不变）。
用法：upgrade_v4.py --only round4（或 import round4_v4; round4_v4.apply(mode)）。
"""
import bpy

import interior_v4
import pbr_v4 as P


def dustgate():
    n = 0
    for m in bpy.data.materials:
        if not m.node_tree or m.get("v4_dustgate"):
            continue
        nt = m.node_tree
        hit = 0
        for d in list(nt.nodes):
            # dust = MULTIPLY(MapRange(-0.3..0.3), 0.55)
            if not (d.bl_idname == "ShaderNodeMath" and d.operation == "MULTIPLY"
                    and abs(d.inputs[1].default_value - 0.55) < 1e-6 and not d.inputs[1].links and d.inputs[0].links):
                continue
            mr = d.inputs[0].links[0].from_node
            if mr.bl_idname != "ShaderNodeMapRange" or abs(mr.inputs["From Min"].default_value + 0.3) > 1e-6:
                continue
            # t2 = SUBTRACT(MINIMUM(MULTIPLY(cover, 2.5), 1), 0.1) → 找到 cover
            sub = mr.inputs["Value"].links[0].from_node            # t2 - n2
            t2 = sub.inputs[0].links[0].from_node                   # SUBTRACT(min, 0.1)
            mn = t2.inputs[0].links[0].from_node                    # MINIMUM
            mul = mn.inputs[0].links[0].from_node                   # MULTIPLY(cover, 2.5)
            if not (mul.bl_idname == "ShaderNodeMath" and mul.operation == "MULTIPLY"
                    and abs(mul.inputs[1].default_value - 2.5) < 1e-6 and mul.inputs[0].links):
                continue
            cover = mul.inputs[0].links[0].from_socket
            g1 = nt.nodes.new("ShaderNodeMath")
            g1.operation, g1.use_clamp = "MULTIPLY", True
            nt.links.new(cover, g1.inputs[0])
            g1.inputs[1].default_value = 20.0
            gate = nt.nodes.new("ShaderNodeMath")
            gate.operation = "MULTIPLY"
            nt.links.new(d.outputs[0], gate.inputs[0])
            nt.links.new(g1.outputs[0], gate.inputs[1])
            for l in list(d.outputs[0].links):
                if l.to_node != gate:
                    nt.links.new(gate.outputs[0], l.to_socket)
            hit += 1
        if hit:
            m["v4_dustgate"] = hit
            n += 1
    return n


def leafspec():
    n = 0
    for m in bpy.data.materials:
        if not (m.name.startswith("v3_leaf_") and m.node_tree) or m.get("v4_leafspec"):
            continue
        b = P.bsdf_of(m)
        if b is None:
            continue
        if not b.inputs["Specular IOR Level"].links:
            b.inputs["Specular IOR Level"].default_value = 0.2
        if not b.inputs["Roughness"].links:
            b.inputs["Roughness"].default_value = 0.65
        m["v4_leafspec"] = 1
        n += 1
    return n


def _drv(target, path, prop, expr):
    d = target.driver_add(path)
    dr = d.driver
    dr.type = "SCRIPTED"
    v = dr.variables.new()
    v.name, v.type = "v", "SINGLE_PROP"
    v.targets[0].id_type = "SCENE"
    v.targets[0].id = bpy.context.scene
    v.targets[0].data_path = f'["{prop}"]'
    dr.expression = expr


def grade():
    sc = bpy.context.scene
    ng = sc.compositing_node_group
    if ng is None or ng.get("v4_grade"):
        return 0
    for d in ng.animation_data.drivers:
        if d.driver.expression == "0.3+v*0.7":
            d.driver.expression = "0.3+v*0.4"
    col = ng.nodes.get("Mix")
    if col is not None:
        col.inputs[7].default_value = P.lin("#cfd6dc")
    out = next(n for n in ng.nodes if n.bl_idname == "NodeGroupOutput")
    src = out.inputs[0].links[0].from_socket
    bc = ng.nodes.new("CompositorNodeBrightContrast")
    ng.links.new(src, bc.inputs["Image"])
    _drv(bc.inputs["Contrast"], "default_value", "w_overcast", "v*14")
    _drv(bc.inputs["Brightness"], "default_value", "w_overcast", "-v*2")
    ng.links.new(bc.outputs[0], out.inputs[0])
    ng["v4_grade"] = 1
    return 1


def apply(mode=None):
    st = dict(interior=interior_v4.apply(mode), leafspec=leafspec(), dustgate=dustgate(), grade=grade())
    print("round4_v4:", st)
    bpy.context.scene["v4_round4"] = str(st)
    return st

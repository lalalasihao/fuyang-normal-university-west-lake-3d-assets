"""阜阳师范大学西湖校区 V4：写实化共用场景 + 三个版本（晴天 / 雪天 / 120 秒连续晴转雪）。

用法（Blender 5.x 自带 Python 或 bpy 模块）：
  blender -b -P xihu_v4.py -- <输出目录>            # 生成三个 .blend
  python xihu_v4.py <输出目录>                        # bpy 模块方式

流程：V3 场景（14_V3 脚本，同一份几何）→ 真实叶片贴图 → 13 目录 PBR 材质 → HDRI 晴阴混合天空与太阳
      → glTF 长椅 / 路灯 / 草丛 → 积雪、湿路面、雪泥车辙材质 → 26 镜相机（S11/S12 合为一条）
      → 天气关键帧（03_天气与积雪关键帧.csv）→ 三层世界坐标雪花 → 保存。
三个版本几何完全相同，只是天气状态不同：
  晴天版   = CSV 第 1 帧的天气（常量）
  雪天版   = CSV 第 2401 帧（80 秒，积雪已到最终值、小雪 0.11）的天气（常量）
  连续版   = CSV 全部关键帧（线性插值，逐帧变化）
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402

import xihu_v3 as V3  # noqa: E402
import xihu_v2 as V2  # noqa: E402
import realism as R  # noqa: E402
import leaves_v4  # noqa: E402
import pbr_v4  # noqa: E402
import world_v4  # noqa: E402
import assets_v4  # noqa: E402
import weather_v4  # noqa: E402
import camera_v4  # noqa: E402

V4DIR = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(V4DIR)
GEN = os.path.join(V4DIR, "公共资源", "textures", "generated")
SNOW_FRAME = 2401   # 80 s

NAMES = {
    "sun": ("晴天", "西湖校区3D模型_V4_晴天.blend"),
    "snow": ("雪天", "西湖校区3D模型_V4_雪天.blend"),
    "continuous": ("连续晴转雪", "西湖校区3D模型_V4_连续晴转雪_120秒.blend"),
}


def still_camera():
    cam = bpy.data.objects.get("drone")
    cam.name = "V4_静帧相机"
    return cam


def render_settings(samples=32, res=(1920, 1080)):
    R.render_settings(samples, res, exposure=world_v4.EXPOSURE)
    sc = bpy.context.scene
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = world_v4.EXPOSURE
    sc.render.use_motion_blur = False
    sc.cycles.use_animated_seed = False   # 固定种子，避免逐帧噪点闪烁（降噪后再做帧差检查）
    sc.cycles.seed = 7


def build():
    t0 = time.time()
    cam, tgt, sun, surf = V3.build(snow=False)       # 初冬同一套几何：落叶树仍带叶（银杏金黄、悬铃木黄褐、水杉锈红）
    leaf_paths = leaves_v4.build_all(GEN)
    info = dict(pbr=pbr_v4.apply(leaf_paths))
    world_v4.build(sun)
    world_v4.haze()
    key = [V2.NG[:2], V2.JX[:2], V2.ZX[:2], V2.LIB[:2], V2.SG[:2]]
    info["assets"] = assets_v4.apply(key)
    weather_v4.apply_materials()
    weather_v4.ground_overlays(surf)
    cams, track, shots = camera_v4.build()
    weather_v4.flakes(None)
    still_camera()
    # 静帧相机保留 V3 的“drone”相机（看向 tgt），用于 27 张预览
    sc = bpy.context.scene
    sc["v4_build_seconds"] = round(time.time() - t0)
    print("V4 built in %.0fs" % (time.time() - t0))
    return dict(cam=cam, tgt=tgt, sun=sun, surf=surf, cams=cams, track=track, shots=shots, info=info)


def set_weather(mode):
    sc = bpy.context.scene
    if sc.animation_data:
        sc.animation_data_clear()
    for k in list(sc.keys()):
        if k.startswith("w_"):
            del sc[k]
    if mode == "sun":
        weather_v4.keyframe(sc, weather_v4.row_at(1))
    elif mode == "snow":
        weather_v4.keyframe(sc, weather_v4.row_at(SNOW_FRAME))
    else:
        weather_v4.keyframe(sc)
    sc["v4_weather_mode"] = mode


def save(outdir, mode, pack=False):
    bpy.context.preferences.filepaths.save_version = 0
    folder, fname = NAMES[mode]
    d = os.path.join(outdir, folder)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, fname)
    set_weather(mode)
    bpy.context.scene.frame_set(1 if mode != "snow" else SNOW_FRAME)
    # 程序生成的贴图打包进 .blend；13 目录的 PBR / HDRI / glTF 贴图保持相对路径（仓库内），不重复提交
    for im in bpy.data.images:
        if im.filepath and (GEN in bpy.path.abspath(im.filepath) or "14_V3" in im.filepath) and not im.packed_file:
            try:
                im.pack()
            except RuntimeError:
                pass
    bpy.ops.wm.save_as_mainfile(filepath=p, compress=True, relative_remap=True)
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_mainfile(compress=True)
    print("saved", p, os.path.getsize(p) // (1 << 20), "MiB")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--modes", default="sun,snow,continuous")
    ap.add_argument("--track-dir", default="")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    B = build()
    render_settings()
    if a.track_dir:
        camera_v4.export(B["track"], B["shots"], a.track_dir)
    rep = dict(B["info"], material_usage=pbr_v4.USED)
    for m in a.modes.split(","):
        rep[m] = save(a.outdir, m)
    json.dump(rep, open(os.path.join(a.outdir, "build_report.json"), "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()

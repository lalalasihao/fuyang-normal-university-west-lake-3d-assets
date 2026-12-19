"""V4 渲染入口：打开某个 V4 .blend，渲染静帧 / 分镜帧 / 帧序列。

  python render_v4.py <blend> <outdir> --views panorama,close_library ...    # V3 的 7 个视角 + 7 个近景（同一相机参数）
  python render_v4.py <blend> <outdir> --shot-mid S03,S04 ...               # 分镜中间帧（用该镜头相机）
  python render_v4.py <blend> <outdir> --frames 1501-2100[:step]            # 连续帧（时间线相机按分镜标记切换）
  python render_v4.py <blend> <outdir> --frame-list 1,1350,1440 --camera V4_S20   # 指定相机的若干帧
通用参数：--res 1920x1080 --samples 32 --device CPU|OPTIX|CUDA|METAL --gpu 1 --exr --resume
"""
import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402


def device(kind, gpu_index):
    sc = bpy.context.scene
    if kind == "CPU":
        sc.cycles.device = "CPU"
        return "CPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = kind
    prefs.refresh_devices()
    devs = [d for d in prefs.devices if d.type == kind]
    if not devs:
        raise SystemExit(f"没有找到 {kind} 设备：{[(d.name, d.type) for d in prefs.devices]}")
    if kind == "METAL" or len(devs) == 1:
        gpu_index = -1   # Mac 只有一块 GPU：全部启用
    for i, d in enumerate(devs):
        d.use = (gpu_index < 0 or i == gpu_index)
    for d in prefs.devices:
        if d.type == "CPU":
            d.use = False
    sc.cycles.device = "GPU"
    return ", ".join(d.name for d in devs if d.use)


def views():
    """静帧视角（位置、目标、焦距）。优先读仓库里的 JSON，这样只用 Blender 自带 Python 即可，不需要 shapely/Pillow。"""
    jp = os.path.join(HERE, "..", "相机轨迹", "V4_静帧视角.json")
    if os.path.exists(jp):
        return {k: (tuple(v[0]), tuple(v[1]), v[2]) for k, v in json.load(open(jp, encoding="utf-8")).items()}
    import xihu_v2 as V2
    import xihu_v3 as V3
    V = V2.views()
    V.update(V3.close_views())
    return V


def set_still(name, v):
    sc = bpy.context.scene
    for m in sc.timeline_markers:
        m.camera = None
    cam = bpy.data.objects.get("V4_静帧相机") or bpy.data.objects["drone"]
    tgt = bpy.data.objects.get("drone_target") or next((c.target for c in cam.constraints if hasattr(c, "target")), None)
    cam.location = v[0]
    if tgt is not None:
        tgt.location = v[1]
    cam.data.lens = v[2]
    sc.camera = cam
    bpy.context.view_layer.update()


def render(path, exr=False):
    sc = bpy.context.scene
    sc.render.image_settings.file_format = "OPEN_EXR" if exr else "PNG"
    sc.render.image_settings.color_mode = "RGB"
    if exr:
        sc.render.image_settings.color_depth = "16"
        sc.render.image_settings.exr_codec = "DWAA"
    sc.render.filepath = path
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    return round(time.time() - t0, 1)


_MARKERS = []   # (帧, 相机)：打开工程时记下；静帧会清除标记上的相机，之后的分镜帧仍按这里切换


def camera_for_frame(f):
    if not _MARKERS:
        sc = bpy.context.scene
        _MARKERS.extend(sorted(((m.frame, m.camera) for m in sc.timeline_markers if m.camera), key=lambda x: x[0]))
    cam = None
    for fr, c in _MARKERS:
        if fr <= f:
            cam = c
    return cam


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("blend")
    ap.add_argument("outdir")
    ap.add_argument("--views", default="")
    ap.add_argument("--shot-mid", default="")
    ap.add_argument("--shot-fml", default="", help="镜头首/中/尾三帧")
    ap.add_argument("--frames", default="")
    ap.add_argument("--frame-list", default="")
    ap.add_argument("--camera", default="")
    ap.add_argument("--still-view", default="", help="用静帧相机的某个视角渲染 --frames/--frame-list（天气关键帧固定机位）")
    ap.add_argument("--res", default="1920x1080")
    ap.add_argument("--percent", type=int, default=100)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--device", default="CPU")
    ap.add_argument("--gpu", type=int, default=1, help="OptiX/CUDA 设备序号（默认 1 = 第二块卡）；-1 表示全部；METAL 时忽略")
    ap.add_argument("--exr", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--log-suffix", default="", help="渲染日志文件名后缀（同一目录多个进程并行时各写各的日志）")
    ap.add_argument("--no-flakes", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    bpy.ops.wm.open_mainfile(filepath=a.blend)
    sc = bpy.context.scene
    camera_for_frame(1)   # 先记下时间线标记上的相机
    w, h = map(int, a.res.split("x"))
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = a.percent
    sc.cycles.samples = a.samples
    sc.render.use_persistent_data = True
    if a.no_flakes:
        for o in bpy.data.objects:
            if o.name.startswith("V4_雪花_"):
                o.hide_render = True
    dev = device(a.device, a.gpu)
    os.makedirs(a.outdir, exist_ok=True)
    log = dict(blend=os.path.basename(a.blend), device=dev, samples=a.samples, res=[w, h, a.percent],
               blender=bpy.app.version_string, items=[])
    ext = ".exr" if a.exr else ".png"

    def done(p):
        return a.resume and os.path.exists(p) and os.path.getsize(p) > 0

    shots = {s["id"]: s for s in json.loads(sc["v4_shots"])}
    if a.views:
        V = views()
        for name in a.views.split(","):
            p = os.path.join(a.outdir, a.prefix + name + ext)
            if done(p):
                continue
            set_still(name, V[name])
            sec = render(p, a.exr)
            log["items"].append(dict(view=name, file=os.path.basename(p), seconds=sec))
            print("view", name, sec, flush=True)
    for key, which in (("shot_mid", ("mid",)), ("shot_fml", ("first", "mid", "last"))):
        ids = getattr(a, key)
        if not ids:
            continue
        for sid in ids.split(","):
            s = shots[sid]
            for wch in which:
                f = dict(first=s["start"], mid=(s["start"] + s["end"]) // 2, last=s["end"])[wch]
                p = os.path.join(a.outdir, f"{a.prefix}{sid}_{wch}_{f:04d}{ext}")
                if done(p):
                    continue
                sc.frame_set(f)
                sc.camera = camera_for_frame(f)
                sec = render(p, a.exr)
                log["items"].append(dict(shot=sid, which=wch, frame=f, file=os.path.basename(p), seconds=sec))
                print("shot", sid, wch, f, sec, flush=True)
    frames = []
    if a.frames:
        rng, _, step = a.frames.partition(":")
        f0, f1 = map(int, rng.split("-"))
        frames = list(range(f0, f1 + 1, int(step or 1)))
    if a.frame_list:
        frames += [int(x) for x in a.frame_list.split(",")]
    if a.still_view:
        set_still(a.still_view, views()[a.still_view])
        a.camera = bpy.context.scene.camera.name
    if a.camera:   # 指定相机时解除时间线标记的切镜（否则渲染时会按标记切回分镜相机）
        for m in sc.timeline_markers:
            m.camera = None
    for f in frames:
        p = os.path.join(a.outdir, f"{a.prefix}{f:04d}{ext}")
        if done(p):
            continue
        sc.frame_set(f)
        sc.camera = bpy.data.objects[a.camera] if a.camera else camera_for_frame(f)
        sec = render(p, a.exr)
        log["items"].append(dict(frame=f, camera=sc.camera.name, file=os.path.basename(p), seconds=sec))
        print("frame", f, sc.camera.name, sec, flush=True)
    lp = os.path.join(a.outdir, a.prefix + "render_log" + a.log_suffix + ".json")
    old = json.load(open(lp)) if os.path.exists(lp) else None
    if old and a.resume:
        log["items"] = old.get("items", []) + log["items"]
    json.dump(log, open(lp, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

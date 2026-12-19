"""在已保存的 V4 .blend 上做写实化修补，不重建几何（重建要 shapely，且会改变随机布局）。

用法：PYTHONPATH=<装了 shapely 的目录> blender -b <V4 .blend> --python-use-system-env -P upgrade_v4.py -- [--out 另存路径] [--only details,...]
（只有 details 步骤需要 shapely）
默认原地保存。天气版本从场景属性 v4_weather_mode（sun / snow / continuous）读取。
已修补过的部分（场景属性 v4_upgrade 里记录）不会重复执行。
"""
import argparse
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

STEPS = ["walkers", "people_cars", "surfaces", "geometry", "details", "polish", "sunshots", "round3", "round4", "newsites", "plazas", "round7", "round8", "round9"]   # walkers 必须在 people_cars 之前（后者会冻结剩下的平移行人）


def _prepare_pbr():
    """pbr_v4 在模块顶部 import PIL（只在新建 PBR 节点组时求贴图均值用）。Blender 自带的 Python 没有 PIL：
    给一个占位模块，并把 .blend 里已有的 PBR_<key>_<mode> 节点组登记进 pbr_v4 的缓存，修补时直接复用，不会用到 PIL。"""
    try:
        import PIL  # noqa: F401
    except ImportError:
        import types
        fake = types.ModuleType("PIL")
        fake.Image = None
        sys.modules["PIL"] = fake
    import pbr_v4 as P
    for g in bpy.data.node_groups:
        if g.name.startswith("PBR_"):
            key, mode = g.name[4:].rsplit("_", 1)
            P._GROUP.setdefault((key, mode), g)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default=",".join(STEPS))
    a = ap.parse_args(argv)
    sc = bpy.context.scene
    mode = sc.get("v4_weather_mode", "continuous")
    _prepare_pbr()
    done = set(filter(None, sc.get("v4_upgrade", "").split(",")))
    for step in a.only.split(","):
        if step in done:
            print("skip (already applied):", step)
            continue
        mod = __import__(step + "_v4")
        mod.apply(mode)
        done.add(step)
    sc["v4_upgrade"] = ",".join(s for s in STEPS if s in done)
    bpy.context.preferences.filepaths.save_version = 0
    out = os.path.abspath(a.out) if a.out else bpy.data.filepath
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True, relative_remap=True)
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_mainfile(compress=True)
    print("saved", out, os.path.getsize(out) // (1 << 20), "MiB")


main()

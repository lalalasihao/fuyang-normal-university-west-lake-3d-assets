"""把渲染输出整理进仓库（中文文件名、JPG），并生成联系表、拼图、对照图。

  python3 organize_v4.py <渲染输出根目录> [sun] [snow] [weather] [fml] [compare]
渲染输出根目录下的子目录由 render_mac_v4.sh / render_server_v4.sh 生成：sun、snow、weather、fml。
需要 Pillow 和 numpy（pip install pillow numpy）。
"""
import os
import subprocess
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(V4)
VIEW = [("north_gate", "同机位/01_北门"), ("south_gate", "同机位/02_南门"), ("jingxing", "同机位/03_景行楼"),
        ("library", "同机位/04_逸夫图书馆与正行楼"), ("gongxing", "同机位/05_躬行1-6号楼"), ("duxing", "同机位/06_笃行楼"),
        ("panorama", "同机位/07_校园全景"),
        ("close_north_gate", "关键建筑近景/近景01_北门门柱与顶棚"), ("close_jingxing", "关键建筑近景/近景02_景行楼中部"),
        ("close_zhengxing", "关键建筑近景/近景03_正行楼"), ("close_library", "关键建筑近景/近景04_逸夫图书馆"),
        ("close_south_gate", "关键建筑近景/近景05_南门"), ("close_duxing", "关键建筑近景/近景06_笃行楼"),
        ("close_gongxing", "关键建筑近景/近景07_躬行楼组团")]
SHOT = {"S03": "北门入口推进", "S04": "穿过北门看景行楼", "S05": "景行楼中央连廊", "S06": "正行楼", "S07": "逸夫图书馆",
        "S08": "蓝色田径场", "S09": "追梦桥", "S10": "躬行组团", "S13": "中轴与正行楼", "S14": "图书馆北广场",
        "S15": "景行楼广场", "S23": "躬行组团高位", "S24": "南操场"}
WEATHER = {1350: "45秒_晴天云开始增多", 1440: "48秒_云遮日", 1590: "53秒_阴天初雪", 1650: "55秒_降雪开始积雪",
           1800: "60秒_大雪积雪增加", 1950: "65秒_积雪接近完成", 2100: "70秒_雪后"}
PY = sys.executable


def jpg(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    Image.open(src).convert("RGB").save(dst, quality=90)
    print("  ", os.path.relpath(dst, V4))


def stills(out, which):
    lab = "晴天" if which == "sun" else "雪天"
    src = os.path.join(out, which)
    d = os.path.join(V4, lab, "预览图")
    n = 0
    for v, name in VIEW:
        p = os.path.join(src, v + ".png")
        if os.path.exists(p):
            jpg(p, os.path.join(d, name + ".jpg"))
            n += 1
    for fn in sorted(os.listdir(src)):
        sid = fn[:3]
        if sid in SHOT and fn[3:8] == "_mid_" and fn.endswith(".png"):
            fr = int(fn.split("_")[2].split(".")[0])
            jpg(os.path.join(src, fn), os.path.join(d, "分镜角度", f"{sid}_{SHOT[sid]}_第{fr}帧角度.jpg"))
            n += 1
    print(lab, "预览图", n, "张（应为 27）")


def weather(out):
    d = os.path.join(V4, "分镜预览", "天气关键帧")
    outs = []
    for f, name in WEATHER.items():
        p = os.path.join(out, "weather", f"{f:04d}.png")
        if os.path.exists(p):
            dst = os.path.join(d, f"{name}_第{f}帧.jpg")
            jpg(p, dst)
            outs.append(dst)
    if outs:
        subprocess.check_call([PY, os.path.join(HERE, "tools_v4.py"), "grid",
                               os.path.join(d, "V4_天气变化7帧拼图.jpg"), "4"] + outs)


def fml(out):
    src = os.path.join(out, "fml")
    d = os.path.join(V4, "分镜预览", "首中尾")
    for fn in sorted(os.listdir(src)):
        if fn.endswith(".png") and fn.startswith("S"):
            jpg(os.path.join(src, fn), os.path.join(d, fn[:-4] + ".jpg"))
    subprocess.check_call([PY, os.path.join(HERE, "tools_v4.py"), "sheet", src,
                           os.path.join(V4, "分镜预览", "V4_26镜首中尾联系表.jpg")])


def compare(out):
    c = os.path.join(HERE, "compare_v4.py")
    for which, lab in (("sun", "晴天"), ("snow", "雪天")):
        src = os.path.join(out, which)
        if not os.path.isdir(src):
            continue
        subprocess.check_call([PY, c, "v3", os.path.join(REPO, "14_V3写实增强版", lab + "版", "预览图"), src,
                               os.path.join(V4, "分镜预览", "V3对V4"), lab])
        subprocess.check_call([PY, c, "photo", os.path.join(V4, "公共资源", "实景对照", f"实景对照配对_{lab}.json"), src,
                               os.path.join(V4, "分镜预览", "实景对照")])


if __name__ == "__main__":
    out = os.path.abspath(sys.argv[1])
    todo = sys.argv[2:] or ["sun", "snow", "weather", "fml", "compare"]
    for t in todo:
        if t in ("sun", "snow") and os.path.isdir(os.path.join(out, t)):
            stills(out, t)
        elif t == "weather" and os.path.isdir(os.path.join(out, "weather")):
            weather(out)
        elif t == "fml" and os.path.isdir(os.path.join(out, "fml")):
            fml(out)
        elif t == "compare":
            compare(out)

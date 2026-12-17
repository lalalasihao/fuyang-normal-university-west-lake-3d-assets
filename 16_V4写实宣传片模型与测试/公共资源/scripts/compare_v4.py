"""V4 对照图。

  python compare_v4.py photo <pairs.json> <渲染目录> <输出目录>
      左：实景照片（来自分镜表 campus_reference_paths），右：V4 渲染；下方写照片出处和差异说明。
      pairs.json: [{"title": "...", "photo": "仓库内相对路径", "render": "渲染文件名", "note": "..."}]
  python compare_v4.py v3 <V3预览目录> <V4渲染目录> <输出目录> <晴天|雪天>
      左：V3 同机位，右：V4 同机位。
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(V4)
FONT = os.path.join(REPO, "14_V3写实增强版", "公共资源", "fonts", "wqy-zenhei.ttc")

V3_NAMES = {   # V3 预览图文件名 → V4 渲染视角名
    "同机位/无标注/01_北门.jpg": "north_gate", "同机位/无标注/02_南门.jpg": "south_gate",
    "同机位/无标注/03_景行楼.jpg": "jingxing", "同机位/无标注/04_逸夫图书馆与正行楼.jpg": "library",
    "同机位/无标注/05_躬行1-6号楼.jpg": "gongxing", "同机位/无标注/06_笃行楼.jpg": "duxing",
    "同机位/无标注/07_校园全景.jpg": "panorama",
    "关键建筑近景/近景01_北门门柱与顶棚.jpg": "close_north_gate", "关键建筑近景/近景02_景行楼中部.jpg": "close_jingxing",
    "关键建筑近景/近景03_正行楼.jpg": "close_zhengxing", "关键建筑近景/近景04_逸夫图书馆.jpg": "close_library",
    "关键建筑近景/近景05_南门.jpg": "close_south_gate", "关键建筑近景/近景06_笃行楼.jpg": "close_duxing",
    "关键建筑近景/近景07_躬行楼组团.jpg": "close_gongxing",
}


def wrap(d, text, font, width):
    lines, line = [], ""
    for ch in text:
        if d.textlength(line + ch, font=font) > width:
            lines.append(line)
            line = ""
        line += ch
    lines.append(line)
    return lines


def sheet(title, left, right, lab_l, lab_r, notes, out, H=720):
    font = ImageFont.truetype(FONT, 30)
    small = ImageFont.truetype(FONT, 22)
    a = Image.open(left).convert("RGB")
    b = Image.open(right).convert("RGB")
    a = a.resize((max(1, int(a.width * H / a.height)), H), Image.LANCZOS)
    b = b.resize((max(1, int(b.width * H / b.height)), H), Image.LANCZOS)
    W = a.width + b.width + 30
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    body = []
    for n in notes:
        body += wrap(probe, n, small, W - 20)
    S = Image.new("RGB", (W, H + 80 + 28 * len(body) + 20), "#f3f3f1")
    S.paste(a, (10, 60))
    S.paste(b, (a.width + 20, 60))
    d = ImageDraw.Draw(S)
    d.text((10, 14), f"{title}   左：{lab_l}   右：{lab_r}", fill="#222", font=font)
    y = H + 72
    for i, ln in enumerate(body):
        d.text((10, y), ln, fill="#555" if i == 0 else "#333", font=small)
        y += 28
    S.save(out, quality=88)


def main():
    mode = sys.argv[1]
    if mode == "photo":
        pairs = json.load(open(sys.argv[2], encoding="utf-8"))
        rdir, odir = sys.argv[3], sys.argv[4]
        os.makedirs(odir, exist_ok=True)
        for p in pairs:
            photo = os.path.join(REPO, p["photo"])
            sheet(p["title"], photo, os.path.join(rdir, p["render"]), "实景照片", p.get("label", "V4 渲染"),
                  ["照片：" + os.path.basename(photo) + "（版权归原发布方，仅用于核对，不得剪入成片）", p["note"]],
                  os.path.join(odir, "对照_" + p["title"] + ".jpg"))
            print("ok", p["title"])
    elif mode == "v3":
        v3dir, v4dir, odir, label = sys.argv[2:6]
        os.makedirs(odir, exist_ok=True)
        for rel, view in V3_NAMES.items():
            left = os.path.join(v3dir, rel)
            right = os.path.join(v4dir, view + ".png")
            if not (os.path.exists(left) and os.path.exists(right)):
                print("skip", rel)
                continue
            name = os.path.splitext(os.path.basename(rel))[0]
            sheet(name, left, right, f"V3 {label}", f"V4 {label}",
                  ["同一相机参数（V3 的视角表），V4 换用 13 目录 PBR 材质、真实叶片贴图、glTF 长椅/路灯/草丛和 HDRI 照明。"],
                  os.path.join(odir, f"V3对V4_{label}_{name}.jpg"), H=540)
            print("ok", name)


if __name__ == "__main__":
    main()

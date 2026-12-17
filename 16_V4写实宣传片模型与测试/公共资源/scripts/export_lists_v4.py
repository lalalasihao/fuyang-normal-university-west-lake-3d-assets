"""由 build_report.json 生成 V4 素材使用清单与材质映射表。

  python export_lists_v4.py <build_report.json> <输出目录>
输出：
  V4_材质贴图映射.csv   —— 每个 Blender 材质用了 13 目录哪套贴图、投影方式（planar 世界平面 / box 三向 / uv）、积雪类别
  V4_素材使用清单.csv   —— 13 / 15 目录中实际被 V4 使用的素材文件、许可、用途
"""
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))

SETS_DIR = {   # pbr_v4.SETS 的键 → 13 目录子目录
    "concrete": "01_建筑墙面/01_浅灰混凝土_concrete_wall_008", "tilefacade": "01_建筑墙面/02_浅灰石材拼缝_concrete_tile_facade",
    "plaster": "01_建筑墙面/03_白色抹灰_white_plaster_02", "facadetile": "01_建筑墙面/04_矩形外墙砖_rectangular_facade_tiles",
    "granite": "01_建筑墙面/05_花岗岩石材_granite_tile_03", "pavement": "02_道路广场/01_灰色步道铺装_pavement_01",
    "sandstone": "02_道路广场/02_红褐色砂岩铺装_red_sandstone_pavement", "asphalt": "02_道路广场/03_清洁沥青_clean_asphalt",
    "asphalt_old": "02_道路广场/04_旧沥青_asphalt_02", "track": "02_道路广场/05_塑胶跑道_rubberized_track",
    "grass": "03_绿化与树皮/01_草地地表_grass_ground", "leafygrass": "03_绿化与树皮/02_落叶草地_leafy_grass",
    "withered": "03_绿化与树皮/03_冬季枯草_withered_grass", "bark_camphor": "03_绿化与树皮/04_香樟树皮_japanese_camphor_bark",
    "bark_maple": "03_绿化与树皮/05_三角枫树皮_trident_maple_bark", "snow_fresh": "04_雪景/01_新雪与足迹_snow_01",
    "snow_soft": "04_雪景/02_松软积雪_snow_02", "snow_rut": "04_雪景/03_车辙泥雪_snow_05", "snow_asphalt": "04_雪景/04_积雪沥青_asphalt_snow",
}


def main():
    rep = json.load(open(sys.argv[1], encoding="utf-8"))
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    used_sets = {}
    with open(os.path.join(out, "V4_材质贴图映射.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Blender材质", "贴图集", "13目录路径", "用法/投影", "说明"])
        for mat, uses in sorted(rep["material_usage"].items()):
            for key, mode in uses:
                note = ""
                k = key
                if key.startswith("snow:"):
                    k = key[5:]
                    note = f"积雪层（类别 {mode}，覆盖率由天气关键帧驱动）"
                elif key.startswith("leaf_cards:"):
                    w.writerow([mat, key[11:], "16_V4写实宣传片模型与测试/公共资源/textures/generated/" + key[11:], "uv",
                                "由 13 目录 tree_small_02 / pine_tree_01 的真实叶片拼成的叶簇贴图"])
                    used_sets["leaf"] = 1
                    continue
                d = SETS_DIR.get(k, "")
                used_sets[k] = used_sets.get(k, 0) + 1
                w.writerow([mat, k, "13_写实渲染素材_CC0/" + d if d else "", mode, note])
    rows = []
    for k, n in sorted(used_sets.items()):
        if k == "leaf":
            for d in ("03_绿化与树皮/06_阔叶枝叶素材_tree_small_02", "03_绿化与树皮/07_松树针叶素材_pine_tree_01"):
                rows.append(["13_写实渲染素材_CC0/" + d, "枝叶贴图", "CC0（Poly Haven）", "提取真实叶片拼成 9 种树的叶簇贴图"])
            continue
        if k in SETS_DIR:
            rows.append(["13_写实渲染素材_CC0/" + SETS_DIR[k], "PBR材质", "CC0（Poly Haven / ambientCG，见 13 目录来源表）",
                          f"{n} 处材质使用"])
    for p in sorted(glob.glob(os.path.join(REPO, "13_写实渲染素材_CC0", "05_HDRI天空", "*.hdr"))):
        rows.append([os.path.relpath(p, REPO), "HDRI", "CC0（Poly Haven）", "照明（晴天 / 阴天按天气混合）"])
    for d, u in (("01_木质长椅_painted_wooden_bench", f"长椅 {rep['assets'].get('benches')} 张（实例）"),
                 ("02_路灯_street_lamp_01", f"路灯 {rep['assets'].get('lamps')} 盏（实例）"),
                 ("03_草丛_grass_medium_01", f"草丛 {rep['assets'].get('grass_clumps')} 簇（几何节点实例）")):
        rows.append(["13_写实渲染素材_CC0/06_可导入3D资产/" + d, "glTF模型", "CC0（Poly Haven）", u])
    rows.append(["15_V4宣传片制作执行包/02_相机分镜参数.json", "分镜参数", "项目资料", "26 镜相机（见 相机轨迹 目录的实际轨迹）"])
    rows.append(["15_V4宣传片制作执行包/03_天气与积雪关键帧.csv", "天气关键帧", "项目资料", "全局天气状态（线性插值）"])
    rows.append(["15_V4宣传片制作执行包/06_音乐与环境声/A01_备用配乐_Wholesome.ogg", "配乐",
                 "CC BY 4.0（Kevin MacLeod，需署名）", "试听音轨"])
    rows.append(["15_V4宣传片制作执行包/06_音乐与环境声/A02_备用氛围声_风声.ogg", "环境声", "CC0", "试听音轨，53 s 起"])
    rows.append(["14_V3写实增强版/公共资源/scripts/*.py", "V3 建模脚本", "本仓库", "V4 共用几何（复制到 16/公共资源/scripts）"])
    rows.append(["14_V3写实增强版/公共资源/fonts/wqy-zenhei.ttc", "字体", "GPL + 字体例外（文泉驿）", "校名牌、标注"])
    with open(os.path.join(out, "V4_素材使用清单.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["路径", "类型", "许可", "V4 用途"])
        w.writerows(rows)
    print(len(rep["material_usage"]), "materials;", len(rows), "assets")


if __name__ == "__main__":
    main()

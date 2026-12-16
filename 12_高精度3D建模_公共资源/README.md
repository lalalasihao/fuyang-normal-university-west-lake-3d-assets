# 高精度 3D 模型公共资源

晴天版（[`10_高精度3D建模_晴天版`](../10_高精度3D建模_晴天版/)）和雪天版（[`11_高精度3D建模_雪天版`](../11_高精度3D建模_雪天版/)）共用的建模脚本、贴图和字体。两版 `.blend` 已把这里的贴图和字体打包进文件，只打开或渲染工程时不需要本目录；用脚本重新生成工程时才需要。

| 路径 | 内容 |
| --- | --- |
| `scripts/xihu_v2.py` | 总入口：生成校园、材质、灯光、镜头，保存 `.blend`（`--snow` 生成雪天版，`--animate` 加 54 秒镜头动画） |
| `scripts/xihu_px.py` | 依据卫星影像描摹的建筑、道路轮廓（像素坐标，0.662 米/像素，正北朝上） |
| `scripts/build_campus.py` | 基础建模：建筑体块、道路、地面、文字 |
| `scripts/landmarks_v2.py` | 北门、南门等标志建筑的精细模型 |
| `scripts/realism.py` | 程序化 PBR 材质、天空、树木、雾效、渲染设置 |
| `scripts/snow.py` | 雪景：积雪材质、冬季树叶、阴天灯光、飘雪动画 |
| `scripts/animation.py` | 无人机镜头关键帧，导出 camera_path.json / .csv |
| `textures/sat_full.jpg` | 卫星影像底图（Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community） |
| `textures/北门校名牌.png`、`textures/南门校名_墨迹.png` | 两座校门的校名贴图 |
| `textures/generated/` | 脚本生成的树叶贴图（重建时会重新生成） |
| `fonts/wqy-zenhei.ttc` | 文泉驿正黑字体，许可见 `fonts/wqy-zenhei_LICENSE.txt` |

脚本之间用相对路径互相引用，贴图和字体按脚本所在位置查找，整个仓库放在任何目录下都能运行。运行方法、软件版本和依赖见两个版本目录里的 README 第 2 节和第 7 节。

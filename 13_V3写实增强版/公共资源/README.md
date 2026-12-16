# V3 写实增强版 · 公共资源

V3 晴天版（[`../晴天版`](../晴天版/)）和雪天版（[`../雪天版`](../雪天版/)）共用的建模脚本、贴图和字体。两版 `.blend` 已把贴图和字体打包进文件，只打开或渲染工程时不需要本目录；用脚本重新生成工程时才需要。V2 的脚本在 `../../12_高精度3D建模_公共资源/`，没有改动；这里是复制后再修改的 V3 版本，两套互不影响。

| 路径 | 内容 |
| --- | --- |
| `scripts/xihu_v3.py` | V3 总入口：组装校园、植被、城市、车辆行人、材质升级、天空和镜头，保存 `.blend` 或渲染静态图（`--snow` 雪天版，`--animate` 加 66 秒分镜头动画） |
| `scripts/animation_v3.py` | 9 个镜头的相机和注视点控制点，按弧长匀速插值后逐帧烘焙，导出 camera_path.json / .csv |
| `scripts/trees_v3.py` | 9 种程序生成树木（每种 4 个形态 + 远景简化版），冬季落叶版本 |
| `scripts/sky_v3.py` | 晴天物理天空 + 积云、雪天阴天 |
| `scripts/city_v3.py` | 校园外围的小区、底商、远景楼群；卫星影像范围内的屋顶贴卫星图 |
| `scripts/mats_v3.py` | 给建筑和地面材质加倒角、积灰、污渍、色差、磨损 |
| `scripts/props_v3.py` | 广场铺装、车辆（行驶 / 停放）、行人、自行车、长椅 |
| `scripts/snow_v3.py` | 雪天版：分材质积雪覆盖、湿路面、融雪泥带、车辙、踩出的小路、常绿树积雪、水面 |
| `scripts/xihu_v2.py`、`landmarks_v2.py`、`realism.py`、`build_campus.py`、`xihu_px.py` | 从 V2 复制：基础布局（卫星图描摹的轮廓）、标志建筑、PBR 材质库。V3 在这几份副本里改了笃行楼 / 景行楼立面、图书馆校名大小、屋顶材质和屋顶设备数量 |
| `scripts/snow.py`、`animation.py` | 从 V2 复制：雪花生成（V3 沿用）、V2 镜头（V3 不再使用，保留供对照） |
| `textures/sat_full.jpg` | 卫星影像底图（Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community） |
| `textures/北门校名牌.png`、`textures/南门校名_墨迹.png` | 两座校门的校名贴图 |
| `textures/generated/` | 脚本生成的 9 种树叶贴图和细枝贴图（重建时会重新生成） |
| `fonts/wqy-zenhei.ttc` | 文泉驿正黑字体，许可见 `fonts/wqy-zenhei_LICENSE.txt` |

运行方法、软件版本和依赖见两个版本目录 README 的第 2 节和第 5 节。

## 替换为扫描资产（可选）

本次制作环境无法访问 Poly Haven、ambientCG 等资产网站，所以树、车、人都是脚本生成的。如果在服务器上有更好的资产：

- **车辆**：场景里同一车型共用一个网格（名称以 `车_` 开头，例如 `车_sedan`）。在 Blender 里把这个网格的数据换成扫描车模（车头朝 +X，底面在 z=0，长度约 4.7 米），所有同型车辆会一起替换；车漆颜色来自物体的自定义属性 `paint`。
- **行人**：网格名以 `行人_` 开头，同样可整体替换。
- **树木**：每个树种的网格名以 `树_` 开头（例如 `树_ginkgo_0`），远景简化版名称带 `_LOD_`（例如 `树_ginkgo_LOD_0`）。

替换后重新保存 `.blend` 即可，`render.sh` 不需要改。

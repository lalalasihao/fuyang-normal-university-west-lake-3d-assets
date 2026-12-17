# 西湖校区写实渲染素材（CC0）

来源：[Poly Haven](https://polyhaven.com/)，其素材采用 [CC0 1.0](https://polyhaven.com/license)，允许使用、修改和公开再分发。这里是通用材质和附属设施，并非校区现场测绘成果。

**已完整上传：100 个素材文件，总大小 68,137,204 字节（约 65.0 MiB）。** GitHub Actions 已通过下载和校验，见 [导入结果.json](导入结果.json)、[素材来源和用途.csv](素材来源和用途.csv) 与 [SHA256SUMS](SHA256SUMS)。所有实际素材文件均在本目录，Duet 无需访问外部网站即可加载。原有 20 张建筑贴图保持不变（可能经过 JPEG 重新编码）；其余素材保留官方下载文件。

## 素材分类

- `01_建筑墙面/`：5 套混凝土、石材、抹灰、外墙砖 PBR。
- `02_道路广场/`：5 套铺装、沥青、塑胶跑道 PBR。
- `03_绿化与树皮/`：5 套草地、树皮 PBR，以及 2 组真实枝叶/松针贴图（非完整树模型）。
- `04_雪景/`：4 套新雪、足迹、车辙、积雪沥青 PBR。
- `05_HDRI天空/`：2K 晴天散云、阴天纯天空 HDR。
- `06_可导入3D资产/`：木长椅、路灯、草丛的完整 glTF + 网格和贴图。

## Blender 使用

BaseColor 使用 sRGB；NormalGL、Roughness、Height 使用 Non-Color，分别接 Normal Map、Principled BSDF Roughness、Bump/Displacement。根据实景校对 UV 比例、颜色、纹理方向和边缘几何。HDR 连接 World Environment Texture。glTF 须保留同级 bin 文件与 textures 子目录，一并导入。树叶与针叶仅为材质图像，用 Alpha 裁切叶片平面或配合现有树木生成器。请勿用通用资产编造地标细节。

- 不覆盖已有晴天、雪天及 V3 工程；新建版本，保留相机轨迹、脚本和说明。
- 先按实景改善几何，再改善材质和照明。
- 用 `sha256sum -c SHA256SUMS` 验证素材；来源表记录原始下载网址和处理情况。

杜绝使用未授权贴图。源码：`tools/import_polyhaven.py`，只用于从官方 CC0 来源补传，不是 Duet 运行场景的依赖。

## 给 Duet 的工作入口

[复制建模优化提示词](Duet_Claude_建模优化提示词.md)。现存 14_V3写实增强版须保留，新增版本时请明确实际接入的素材。

# 动态人物资源（含实际骨架、蒙皮和行走动画）

实际入库的 GLB 已解析二进制并检查真实骨骼、权重、逆绑定矩阵、行走关键帧和非静态骨骼变化。不是占位符。

| 文件 | 骨骼 | 三角面 | 内嵌图片 | 动作 | 大小 |
|---|---:|---:|---:|---|---:|
| [A01_Asian_Male_Student_Casual.glb](01_MakeHuman写实人物/A01_Asian_Male_Student_Casual.glb) | 66 | 147176 | 9 | Walk 等 4 个 | 8.86 MiB |
| [A02_Asian_Female_Student_Casual.glb](01_MakeHuman写实人物/A02_Asian_Female_Student_Casual.glb) | 66 | 119300 | 8 | Walk 等 4 个 | 6.94 MiB |
| [A03_Asian_Male_Student_Jacket.glb](01_MakeHuman写实人物/A03_Asian_Male_Student_Jacket.glb) | 66 | 104486 | 8 | Walk 等 4 个 | 6.65 MiB |
| [A04_Asian_Female_Student_Sport.glb](01_MakeHuman写实人物/A04_Asian_Female_Student_Sport.glb) | 66 | 110688 | 8 | Walk 等 4 个 | 6.14 MiB |
| [A05_Asian_Male_Teacher.glb](01_MakeHuman写实人物/A05_Asian_Male_Teacher.glb) | 66 | 136674 | 7 | Walk 等 4 个 | 8.00 MiB |
| [A06_Asian_Female_Teacher.glb](01_MakeHuman写实人物/A06_Asian_Female_Teacher.glb) | 66 | 101256 | 8 | Walk 等 4 个 | 5.92 MiB |
| [B01_Male_Casual.glb](02_低面数远景人物/B01_Male_Casual.glb) | 31 | 1854 | 0 | Man_Walk 等 12 个 | 0.52 MiB |
| [B02_Female_Casual.glb](02_低面数远景人物/B02_Female_Casual.glb) | 31 | 2776 | 0 | Female_Walk 等 12 个 | 0.60 MiB |
| [B03_Female_Alternative_Smooth.glb](02_低面数远景人物/B03_Female_Alternative_Smooth.glb) | 31 | 7040 | 0 | Female_Walk 等 12 个 | 0.99 MiB |
| [B04_Female_Dress_Smooth.glb](02_低面数远景人物/B04_Female_Dress_Smooth.glb) | 31 | 7660 | 0 | Female_Walk 等 12 个 | 1.03 MiB |

## 来源、许可与适用范围
- A 系列：基于 MakeHuman 的 CC0 身体、皮肤、服装、骨架资产，Ara 3D Gen (MIT) 生成的虚构成人校园人群。非真人扫描；为写实比例，不保证摄影级近景。动作是程序生成的循环，不是实拍动捕。
- A 系列行走为原地循环，可结合位移路径实现走路。
- [MakeHuman CC0 来源说明](https://github.com/TuriaArt/3d-gen-TU/blob/3d78dcad462feeeb64db7fe667a7c34105a10a45/scripts/ASSETS_LICENSE.txt) · [生成器 MIT 许可证](https://github.com/TuriaArt/3d-gen-TU/blob/3d78dcad462feeeb64db7fe667a7c34105a10a45/LICENSE)
- B 系列：Quaternius CC0 低面数动画人物，适合超远景/人群；不建议近景。来源：[Animated Men Pack](https://quaternius.com/packs/animatedmen.html)、[Animated Women Pack](https://quaternius.com/packs/animatedwomen.html)、[CodePawl GLB dataset](https://huggingface.co/datasets/codepawl/quaternius-glb)。
- [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)
- 校验仅证明 GLB 结构与行走动画数据有效；未做 Blender 全帧视觉验收。

详细动作与 SHA256 见 [模型验证报告.json](模型验证报告.json) 和 [SHA256SUMS](SHA256SUMS)。

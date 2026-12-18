# 在 Mac 上渲染 V4（Cycles + Metal）

V4 的三个 Blender 工程和全部渲染脚本都在本目录。云端没有 GPU，只能用 CPU 慢速出图，所以预览图、测试视频和 4K 正式片改在你的 Mac 上渲染。

## 1. 需要准备

| 项目 | 要求 | 检查方法 |
|---|---|---|
| 电脑 | Apple 芯片（M1 及以后）最合适。Intel Mac 只有带 AMD 显卡时才能用 Metal，否则用 `DEVICE=CPU`，会很慢 | `bash render_mac_v4.sh check` |
| Blender | **5.3 或更新**，装在 `/Applications/Blender.app`。工程用 Blender 5.3.1 保存，旧版本可能打不开或丢材质 | 同上 |
| ffmpeg | 编码 MP4 用，`brew install ffmpeg` | 同上 |
| Python | 系统 `python3`，加 Pillow 和 numpy（整理图片、对照图、闪烁检查用；渲染本身只用 Blender 自带的 Python） | 同上 |
| 硬盘 | 预览和测试约 5 GB；4K 正式片 3600 张 PNG 约 40–50 GB | `df -h ~` |

渲染帧默认写到仓库外的 `~/xihu_v4_render`（可用 `OUT=` 改），整理后的 JPG、MP4 才放进仓库，所以仓库不会变大。

## 2. 命令（都在仓库根目录运行）

```bash
S=16_V4写实宣传片模型与测试/公共资源/scripts/render_mac_v4.sh
bash $S check            # 机器、Blender、Metal、ffmpeg、Pillow
bash $S bench 128        # 6 个代表性 4K 帧，算出每帧秒数和全片小时数
bash $S previews         # 依次：54 张预览、7 张天气关键帧、26 镜首中尾、S11/S12 衔接、20 秒测试、低清全片，最后整理
# 也可以分步：stills / weather / fml / seam / test20 / animatic，然后 post
bash $S post             # 整理进仓库 + 生成 SHA256SUMS
# 样片审核通过后才运行：
bash $S all 128          # 4K 26 镜 3600 帧，可中断，重跑会跳过已完成的帧
bash $S encode           # 4K 和 1080p MP4
```

每一步都可以中断后重跑，已经渲染好的帧会跳过。各步默认参数：

| 步骤 | 内容 | 分辨率 | 默认采样 |
|---|---|---|---|
| stills | 晴天 27 + 雪天 27（V3 的 7 个同机位 + 7 个近景 + 13 个分镜角度） | 1920×1080 | 128 |
| weather | 45/48/53/55/60/65/70 秒，图书馆固定机位 | 1920×1080 | 128 |
| fml | 26 镜 × 首/中/尾 = 78 帧 | 960×540 | 32 |
| seam | S11→S12 衔接，第 1321–1380 帧 | 1920×1080 | 64 |
| test20 | 晴转雪 20 秒，第 1501–2100 帧（50–70 秒） | 1920×1080 | 64 |
| animatic | 全片 3600 帧（`animatic 16 2` 表示隔帧渲染、时长不变） | 854×480 | 16 |
| all | 正式片 | 3840×2160 | 128 |

采样数是命令后的第一个数字，例如 `bash $S stills 64`。每个工程都开了降噪（Mac 上由 Blender 自动选 OpenImageDenoise），bench 结果出来后再决定正式片用多少采样。

## 3. post 会放进仓库的文件

- `晴天/预览图/`、`雪天/预览图/`：同机位 7 张、关键建筑近景 7 张、分镜角度 13 张
- `分镜预览/天气关键帧/`（7 张 + 拼图）、`分镜预览/首中尾/`（78 张）、`分镜预览/V4_26镜首中尾联系表.jpg`
- `分镜预览/V3对V4/`（晴天、雪天各 14 组）、`分镜预览/实景对照/`（照片在左，渲染在右，下面写对照重点；照片版权归原发布方，只用于核对）
- `测试视频/`：S11-S12 衔接测试、晴转雪 20 秒测试（带配乐）、全片低清分镜动画（带配乐、片名、楼名和片尾字幕；Mac 版 ffmpeg 没有 libass，post 用 `captions_v4.py burn` 以 overlay 方式叠字幕）
- `日志/闪烁检查/`、`日志/渲染耗时/`、`日志/Mac渲染/`、`SHA256SUMS`

单个文件超过 95 MB 时 post 会提示，那个文件不能直接提交（仓库不用 LFS）。

## 4. 给 Mac 上 Claude Code 的提示词

把下面整段复制给 Mac 上的 Claude Code（在仓库所在的文件夹里开会话）：

```text
在这台 Mac 上渲染阜阳师范大学西湖校区 V4 宣传片的预览图和测试视频，并提交到 GitHub。

仓库：https://github.com/lalalasihao/fuyang-normal-university-west-lake-3d-assets ，分支 main。
本地没有就 git clone，有就先 git pull。下面所有命令都在仓库根目录运行。

第 1 步：完整阅读 16_V4写实宣传片模型与测试/README.md 和 16_V4写实宣传片模型与测试/Mac渲染说明.md，按说明执行，不要自己改渲染流程。

第 2 步：运行 bash 16_V4写实宣传片模型与测试/公共资源/scripts/render_mac_v4.sh check ，把输出给我看。
- 要求 Blender 5.3 或更新版本在 /Applications/Blender.app，cycles METAL 一行要列出本机 GPU。
- 缺 Blender、ffmpeg、Pillow 或 numpy 时，先告诉我缺什么、打算怎么装，等我同意再装。
- 如果 Blender 不在默认位置，用 BLENDER=实际路径 运行后面所有命令。

第 3 步：运行 bench 128，告诉我平均每帧秒数、最慢一帧、全片 3600 帧估算小时数和 Metal 设备名。
如果每帧超过 10 分钟，先停下来问我是否降低采样（例如 64）。

第 4 步：依次运行 stills、weather、fml、seam、test20、animatic（采样用默认值，除非我在第 3 步后另有指示），然后运行 post。
- 每一步结束后告诉我用时；某一步报错就停下，把报错原文给我，不要跳过或用其他图片代替。
- 不得生成假渲染结果，不得用旧版（V1–V3）图片冒充 V4。

第 5 步：检查结果并如实报告：
- 打开 分镜预览/V4_26镜首中尾联系表.jpg、分镜预览/天气关键帧/V4_天气变化7帧拼图.jpg、晴天和雪天各 27 张预览、分镜预览/实景对照/ 和 V3对V4/。
- 看三段测试视频：相机路径是否穿模、建筑有没有穿插、材质是否发黑或拉伸、雪花运动是否自然、画面是否闪烁。
- 读 日志/闪烁检查/ 下的两个 JSON，报告 max_abs_mean_luma_step 和最差的几帧。
- 把发现的问题追加到 16_V4写实宣传片模型与测试/README.md 第 4 节“尚未解决”列表，写明是在 Mac 渲染中发现的。

第 6 步：提交。
- 只提交 16_V4写实宣传片模型与测试/ 下的文件；不要提交 ~/xihu_v4_render 里的 PNG 帧，不要提交 .blend1、.DS_Store、__pycache__。
- 不要修改 01–15 目录，不要修改 .blend 工程（除非我要求）。
- 每个文件必须小于 100 MB；提交前运行 render_mac_v4.sh sums 更新 SHA256SUMS。
- 更新仓库根目录 README.md 的 V4 部分：放几张晴天、雪天预览和天气拼图，加上三段测试视频的链接。
- 中文提交信息，直接推送到 main；推送前先 git pull，有冲突就停下问我。
- 报告提交 SHA 和 GitHub 链接。

第 7 步：停下来等我审核样片。在我明确说可以之前，不要运行 all（4K 正式渲染）。
```

## 5. 4K 正式片（样片审核通过后）

```bash
bash $S all 128     # 或 bench 后决定的采样数；可随时中断，重跑会接着渲染
AUDIO=16_V4写实宣传片模型与测试/测试视频/V4_试听音轨_A01配乐_A02风声.wav bash $S encode
```

成片在 `~/xihu_v4_render/4K/`。4K MP4 通常超过 100 MB，不能直接放进这个仓库，可以放 GitHub Release 或网盘，再在 README 里放链接。配乐 A01 是 Kevin MacLeod 的 Wholesome（CC BY 4.0），片尾和说明里需要署名。

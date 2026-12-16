# 西湖校区 3D 模型 · V3 写实增强版 · 雪天版

阜阳师范大学西湖校区写实 3D 模型，雪后阴天、空中飘雪。建筑、道路、车辆行人位置和相机路线与晴天版相同（雪天版另有积雪、车辙和雪花）。改动内容、验收材料说明、已核实 / 未核实清单见上一级的 [`README.md`](../README.md)。

![校园全景](预览图/同机位/07_校园全景.jpg)

## 1. 目录

```
雪天版/
├── 西湖校区3D模型_V3_雪天版.blend   完整工程（贴图、字体已打包进文件，单独拷走也能打开渲染）
├── render.sh                    Linux 服务器渲染脚本（Cycles + OptiX，默认只用 GPU 1）
├── 动画轨迹/
│   ├── camera_path.json         9 个镜头的帧范围、焦距、相机和注视点控制点
│   └── camera_path.csv          逐帧相机位置、注视点、焦距（1980 行）
├── 预览图/
│   ├── 同机位/                  7 个固定机位，带楼名标注；无标注/ 子目录为不带标注版本
│   ├── 关键建筑近景/            7 张近景
│   ├── 实景对照/                实景照片与模型渲染并排对照
│   ├── 动画测试_10秒.mp4        第 151–450 帧，854×480
│   └── 动画分镜抽帧.jpg         9 个镜头各取首、中、尾三帧
├── SHA256SUMS
└── .gitignore                   忽略 render_output/ 和 *.blend1
```

`.blend` 内的图片和字体都已打包，记录的是相对路径（`//../公共资源/...`），没有绝对路径。

## 2. 软件版本

| 软件 | 版本 | 用途 |
| --- | --- | --- |
| **Blender** | **5.3.1**（必须 5.3.1 或更新） | 打开工程、渲染。工程用 Blender 5.3.1 保存（文件版本 5.3.31），旧版 Blender 打不开 |
| Python | 3.13（Blender 5.3.1 自带，无需另装） | 运行建模脚本。生成本工程时用的是 bpy 5.3.1 模块 + Python 3.13.18 |
| NVIDIA 驱动 | 支持 RTX 4090 和 OptiX 的版本（建议 550 或更新） | GPU 渲染 |
| FFmpeg | 4.x 或更新（本工程测试用 6.1.1） | 把 PNG 帧合成为 MP4 |

**插件：不需要任何 Blender 插件。** 材质、天空、树木、雪花全部用 Blender 自带节点生成。

只有在用脚本**重新生成** `.blend` 时才需要以下 Python 库（仅打开或渲染工程不需要）：

| 库 | 测试版本 | 用途 |
| --- | --- | --- |
| numpy | 2.5.5 | 网格和雪花批量生成（Blender 自带） |
| shapely | 2.2.0 | 建筑、道路的二维轮廓运算 |
| pillow | 13.0.0 | 生成树叶贴图、校名贴图 |

安装方法见第 5 节。


## 3. 渲染参数与动画

| 项目 | 设置 |
| --- | --- |
| 渲染引擎 | Cycles（服务器上用 OptiX，默认 GPU 1） |
| 分辨率 | 3840 × 2160（`render.sh` 默认） |
| 采样 | 256，自适应采样阈值 0.03，降噪（GPU 上用 OptiX），固定噪点种子 |
| 光线反弹 | 最大 4 次，透明 48 次（树叶贴片需要） |
| 帧率 / 时长 | 30 fps，第 1–1980 帧，66 秒 |
| 输出 | 逐帧 PNG，再用 FFmpeg 合成 H.264（或 H.265）MP4 |

- **天空**：灰白阴天（均匀天光 + 很弱的太阳），不使用外部 HDRI。
- **积雪**：按表面朝向和材质分别设定覆盖率（草坪、屋顶、操场近乎全白；广场约 80%，图案仍可见；城市道路湿黑已清扫、有融雪泥带；校内道路压实雪面和车辙；人行道踩出小路）。落叶树无叶，常绿树顶部积雪；停放车辆车顶积雪。
- **雪花**：约 2 万片雪花挂在相机前方，动画里循环下落。
- **空气透视**：合成器叠加灰白色雾（#dfe3e7，强度 0.3）。
- **色彩**：AgX，Look 为 Medium High Contrast，曝光 −0.9。

动画为 9 个镜头硬切（时间线上有镜头标记）。相机和注视点逐帧烘焙，镜头最后一帧为常值插值：

| 镜头 | 帧 | 内容 |
| --- | --- | --- |
| 01 | 1–240 | 北门外推近 |
| 02 | 241–450 | 从北门顶棚下穿过，看景行楼 |
| 03 | 451–660 | 景行楼前侧移升高 |
| 04 | 661–900 | 沿中轴线推向正行楼 |
| 05 | 901–1110 | 逸夫图书馆 |
| 06 | 1111–1320 | 南门 |
| 07 | 1321–1530 | 笃行楼环绕 |
| 08 | 1531–1740 | 躬行楼组团 |
| 09 | 1741–1980 | 校园全景拉远 |

本机只有 CPU：1920×1080、48 采样的静态图每张约 2.5 分钟。没有在 RTX 4090 上实测，请先运行 `./render.sh --test 300` 看单帧耗时，再决定单卡还是双卡。

## 4. 在 Linux 服务器上渲染

以下针对双 RTX 4090 服务器。`render.sh` **默认只用 GPU 1**，不会占用正在跑科研任务的 GPU 0。

### 4.1 准备环境（只需做一次）

```bash
# 1) 确认驱动和显卡（应看到两张 RTX 4090）
nvidia-smi

# 2) 安装 FFmpeg 和 Blender 运行所需的系统库（Ubuntu / Debian）
sudo apt update
sudo apt install -y ffmpeg git git-lfs wget xz-utils \
    libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libgl1 libegl1

# 3) 安装 Blender 5.3.1（官方 Linux 版，解压即用，不需要 root）
mkdir -p ~/apps && cd ~/apps
wget https://download.blender.org/release/Blender5.3/blender-5.3.1-linux-x64.tar.xz
tar -xf blender-5.3.1-linux-x64.tar.xz
~/apps/blender-5.3.1-linux-x64/blender --version     # 应显示 Blender 5.3.1

# 4) 下载仓库
git clone https://github.com/lalalasihao/fuyang-normal-university-west-lake-3d-assets.git
cd fuyang-normal-university-west-lake-3d-assets/13_V3写实增强版/雪天版
sha256sum -c SHA256SUMS                               # 校验文件完整
```

如果下载地址里的版本号或文件名有变化，到 https://www.blender.org/download/ 选择 Blender 5.3 系列的 Linux 版本。也可以用 `BLENDER=/路径/blender` 环境变量或 `--blender` 参数指定 Blender 位置。

### 4.2 渲染命令

```bash
cd 13_V3写实增强版/雪天版
export BLENDER=~/apps/blender-5.3.1-linux-x64/blender

# 先渲一帧测试（GPU 1，第 300 帧，输出到 render_output/test/）
./render.sh --test 300

# 完整动画，只用 GPU 1（默认），第 1–1980 帧，渲完自动合成 MP4
./render.sh

# 两张卡一起渲（GPU 0 空闲时）：两张卡交替分帧
./render.sh --gpus 0,1

# 只渲 10 秒验收片段，或只渲一个镜头
./render.sh --clip
./render.sh --shot 02

# 分段渲染：例如今天渲 1–600，明天渲 601–1980
./render.sh --start 1 --end 600 --no-encode
./render.sh --start 601 --end 1980 --no-encode
./render.sh --encode-only          # 全部帧齐了以后合成整片

# 断点续渲：中断后直接重新运行同一条命令，已渲好的帧会跳过
./render.sh

# 后台运行，退出 SSH 也不中断
nohup ./render.sh > render.log 2>&1 &
tail -f render.log
```

### 4.3 参数一览

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--test N` | 不启用 | 只渲第 N 帧，用来确认显卡、画面和单帧耗时 |
| `--start` / `--end` | 1 / 1980 | 渲染的帧范围（分段渲染） |
| `--shot 01`–`09` | | 只渲一个镜头，帧范围见第 3 节 |
| `--clip` | | 只渲第 151–450 帧（10 秒验收片段） |
| `--gpus` | `1` | `1` 只用 GPU 1；`0,1` 双卡；`0` 只用 GPU 0 |
| `--device` | `OPTIX` | `OPTIX`、`CUDA` 或 `CPU` |
| `--samples` | 256 | 采样数；树叶多的镜头低于 128 容易闪烁 |
| `--res` | `3840x2160` | 分辨率，例如 `1920x1080` |
| `--out` | `./render_output` | 输出目录 |
| `--codec` / `--crf` | `h264` / 16 | 视频编码 `h264` 或 `h265`，CRF 越小画质越高 |
| `--no-encode` | | 只渲帧，不合成视频 |
| `--encode-only` | | 不渲染，只把已有帧合成视频 |
| `--blender` | `$BLENDER` 或 `blender` | Blender 可执行文件路径 |

### 4.4 输出位置

```
render_output/
├── frames/00001.png … 01980.png         逐帧 PNG
├── test/                                 --test 的单帧
├── logs/                                 每张卡的渲染日志、渲染设置脚本
├── 西湖校区3D模型_V3_雪天版_3840x2160_30fps_1-1980.mp4
└── 西湖校区3D模型_V3_雪天版_3840x2160_30fps_1-1980.mp4.sha256
```

### 4.5 脚本做了什么

- 用 `CUDA_VISIBLE_DEVICES` 把每个 Blender 进程限定在指定的那张卡上，所以默认情况下 GPU 0 完全不受影响。
- 渲染前自动设置 Cycles、OptiX 设备和 OptiX 降噪；找不到 OptiX 设备会直接报错退出，不会悄悄改用 CPU。
- 帧文件「不覆盖已存在的帧 + 先写占位文件」：中断后重跑会跳过已完成的帧；启动时会清掉中断留下的 0 字节占位文件。
- 双卡时两个进程按奇偶帧交替渲染，渲完检查是否缺帧，缺帧时不合成视频，并提示重新运行同一命令续渲。
- 合成视频时自动保证宽高为偶数，生成 yuv420p、带 faststart 的 MP4，并写出 SHA256 校验文件。

### 4.6 常见问题

- **报错「没有找到 OPTIX 设备」**：检查 `nvidia-smi` 和驱动版本；也可以先用 `--device CUDA` 试。
- **显存不足**：本场景 4K 渲染预计在 24 GB 以内；如果 GPU 1 上同时有别的任务，可以降 `--samples` 或改 `--res 1920x1080`。
- **想在 Blender 界面里改镜头或材质**：用 Blender 5.3.1 打开 `.blend`，改完保存，再运行 `render.sh` 即可，脚本不会改动工程文件。

## 5. 用脚本重新生成工程（可选）

```bash
BL=~/apps/blender-5.3.1-linux-x64/blender
"$BL" -b --python-expr "import subprocess,sys; subprocess.check_call([sys.executable,'-m','ensurepip']); subprocess.check_call([sys.executable,'-m','pip','install','shapely','pillow'])"

cd 13_V3写实增强版/公共资源/scripts
"$BL" -b --python xihu_v3.py -- ../../雪天版 --snow --animate --blend-only \
    --blend-name 西湖校区3D模型_V3_雪天版.blend --track-dir ../../雪天版/动画轨迹
```

也可以用 pip 安装的 `bpy==5.3.1`（Python 3.13）：`python xihu_v3.py -- <同样的参数>`。去掉 `--blend-only` 并加 `--stills north_gate jingxing ...` 会直接渲染静态图。

## 6. 文件大小与校验

最大的文件是 `.blend`（约 34 MB），低于 GitHub 单文件 100 MB 限制，不需要 Git LFS。下载后在本目录运行 `sha256sum -c SHA256SUMS` 校验。

## 7. 版权与来源

- 卫星底图：Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community（Esri World Imagery）。公开展示或再分发前请确认其使用条款。
- 字体：文泉驿正黑（WenQuanYi Zen Hei），许可见 `../公共资源/fonts/wqy-zenhei_LICENSE.txt`。
- 「实景对照」中的参考照片保留原始来源版权，仅供核对使用。
- 模型依据公开资料制作，未经过现场测绘。

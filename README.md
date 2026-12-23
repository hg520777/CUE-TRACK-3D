<div align="center">

# CUE-TRACK-3D

**确定性顶视台球追踪引擎 · 3D 交互战术复盘工作台 · 多机位数学精测探针库**

由 **[Nirvana 台球](#关于-nirvana-台球)** 开源（**MIT License**）—— 面向台球爱好者、教练与计算机视觉开发者，免费开放使用。

[English README](README_EN.md) · [系统架构详解](docs/ARCHITECTURE.md) · [AI Agent 精测手册](docs/AGENT_FORENSIC_PLAYBOOK.md) · [MIT License](LICENSE)

</div>

---

## 为什么做这个项目？

很多球友在看比赛和复盘时，想知道「这一杆到底下了什么塞？」「吃库后的真实分离线怎么走？」「为什么职业选手敢走这条两库路线？」。

`CUE-TRACK-3D` 把我们日常做 3D 战术拆解的**核心底层引擎完全开源**：
- **零深度学习权重、零云端大模型 API、零付费门槛**：固定顶视机位下，纯靠 OpenCV + NumPy + SciPy + FFmpeg + Three.js 在本地 CPU 即可开箱跑通。
- **内置 3D 交互演示**：克隆仓库后无需准备比赛视频，启动就能在浏览器里旋转 3D 球台、切第一视角标打点、对比物理推演轨迹，并同步观看左侧 **CV 顶视追踪调试视图**。
- **坦诚的「两层架构」**：
  - **第一层（开箱即用）**：确定性顶视追踪引擎 + 本地 Web 2D/3D 交互工作台。
  - **第二层（复杂转播局精测）**：从真实职业赛复盘中提炼出的 `cue_track/forensic/` 数学探针（库鼻高度 3D PnP、侧机位复原、亚像素径向梯度拟合、IRLS 轨迹平滑、四道物理硬门禁），配合你的 AI 编程助手（Codex / Claude Code / Antigravity / Cursor）按 [AI Agent 精测手册](docs/AGENT_FORENSIC_PLAYBOOK.md) 闭环求解。

---

## 核心架构

```mermaid
flowchart LR
    A["本地 MP4 视频<br/>或内置 4 杆演示"] --> B["自动台呢分割与<br/>Huber 库缝拟合"]
    B --> C["音频冲击波 +<br/>帧间运动分杆"]
    C --> D["多球检测与<br/>匈牙利轨迹关联"]
    D --> E["零假斯诺克防穿模<br/>enforce_clear_line"]
    E --> F["几何分离角 / 吃库偏角<br/>反推高低杆与左右塞"]
    F --> G["Three.js WebGL 3D<br/>交互球台 & 打点工作台"]
    H["cue_track/forensic/<br/>3D PnP · 亚像素 · QA 门禁"] -.->|"多机位 / 遮挡精测"| D
```

更多算法细节与数学公式（可直接作为技术学习与视频科普参考），请见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 快速开始（3 步启动）

### 环境要求
- Python `3.10+`
- [FFmpeg](https://ffmpeg.org/)（仅导入本地 `.mp4` 视频时需要；只体验内置 3D 演示可不装）
- 支持 WebGL 2 的现代浏览器（Chrome / Edge / Safari / Firefox）

### 安装与运行

```bash
git clone https://github.com/hg520777/CUE-TRACK-3D.git
cd CUE-TRACK-3D
pip install -r requirements.txt
python run.py
```

启动后浏览器会自动打开 `http://127.0.0.1:8765/`，默认进入 **3D 全局交互演示模式**（含 4 杆纯运动学生成的 9 球示例：开球破阵、薄切左塞两库、薄切右塞吃库、中高杆清台）：
- **空格键**：播放 / 暂停（左屏同步显示 CV 顶视模拟追踪视图、检测框、速度矢量与 `H_top` 标定框）
- **← / →**：逐帧检查轨迹与碰撞
- **3D 第一视角**：直接点击白球或拖动打点盘，切换「物理推演对比」测试不同高低杆与塞力
- **L**：单杆循环播放

### 3 步快速上手（支持直接拖拽 + 三种球类模式）

#### 1) 一键体验内置三模式 3D 演示（无需准备视频）
启动后浏览器自动打开 `http://127.0.0.1:8765/`，顶部下拉框可直接切换 **三套纯刚体物理 720 Hz 演示局**：
- **中式九球 / 普尔 9 球**（4 杆战术示例，`2540 × 1270 mm`）
- **中式八球 / 美式 8 球**（3 杆花色清台 + 黑八决胜，`2540 × 1270 mm`）
- **斯诺克 12 尺台**（3 杆红球 + 蓝球衔接，`3569 × 1778 mm`、`R = 26.25 mm`）

操作快捷键：**空格键** 播放 / 暂停，**← / →** 逐帧回看，**F** 在 3D 视角下按打点触发击打，**L** 单杆循环。

#### 2) 导入你自己的视频（支持直接拖拽到网页）
1. 点击右上角 **「导入 / 剪辑本地视频」**，或**直接将视频文件拖入网页窗口**；
   - 支持格式：`MP4` / `MOV` / `MKV` / `WebM` / `AVI` / `M4V` / `TS` / `FLV`（最大 `8 GB`，流式写入本机 `input/` 目录，**绝不上传到云端**）；
   - `.mkv/.avi/.ts/.flv` 等非浏览器直播封装无需等待预览画面，直接设好起止时间即可截取，后台 FFmpeg 会自动转码为 30fps MP4；
   - 也可直接粘贴本地完整路径点击「读取路径」。
2. 在工作台选择 **球类模式**（`9 球` / `中八` / `斯诺克`）与 **台呢颜色**（`自动` / `绿` / `蓝` / `灰`），点击 **「截取并自动检测出杆」**；
3. 拖动绿色四角圆点精准对准 **库边内沿**，核对出杆分段后点击 **「保存剪辑并一键识别生成 3D」**；静音或强 BGM 视频会自动切换为纯视觉运动分杆。

> 提示：可通过 `python run.py --port 9000 --no-browser` 自定义端口或禁用自动打开浏览器。

### 识别不了？常见原因与排查表

| 现象 | 常见原因 | 解决办法 |
| :--- | :--- | :--- |
| 视频拖不进去 / 提示格式不支持 | 早期版本只认 `input/` 目录或 `.mp4` 路径 | 更新到本版本后**直接拖拽或点击选择**即可，已支持 `MP4/MOV/MKV/WebM/AVI/M4V/TS/FLV` |
| 上传或截取报错「未找到 ffprobe/FFmpeg」 | 本机未安装 FFmpeg 或未加入系统 `PATH` | Windows 可运行 `winget install Gyan.FFmpeg`；macOS `brew install ffmpeg`；Linux `sudo apt install ffmpeg`，重启终端后再试 |
| 自动四角框没套准球台 | 昏暗球房、竖屏裁边、暖光偏色或灰色台呢 | 在工作台手动选择对应 **台呢颜色（绿/蓝/灰）**，再拖动四角绿色圆点对准**库边内沿** |
| 中八花色球 / 黑八认混或没追踪到 | 选成了默认的 `9 球` 模式 | 务必把「球类模式」切换为 **中式八球 / 美式 8 球**（剪辑页右上角也可随时修改再重跑） |
| 斯诺克红球只剩 1 颗 / 尺寸比例不对 | 选成了 9 尺台模式或球径未切换 | 务必切换为 **斯诺克 (12 尺台)**，引擎会自动启用 `3569×1778 mm` 与 `101..115` 多红球追踪 |
| 静音视频 / 配了 BGM 分不出杆 | 音频里没有明显击球冲击波 | 本版本已支持**纯视觉运动自动分杆**；如个别杆漏检，可在剪辑页点「＋ 从当前画面新增一杆」 |
| 转播低机位/斜拍/频繁切镜头追踪失败 | 固定顶视确定性引擎需要稳定俯视视角 | 复杂多机位转播局请配合 AI 编程助手参考 [docs/AGENT_FORENSIC_PLAYBOOK.md](docs/AGENT_FORENSIC_PLAYBOOK.md) 使用 `cue_track/forensic/` 精测探针 |

---

## 仓库目录

```text
CUE-TRACK-3D/
├── cue_track/
│   ├── auto_pipeline.py        # 确定性顶视追踪引擎（台呢/分杆/跟踪/防穿模）
│   ├── infer_english.py        # 几何分离角 & 首库偏角反推打点
│   ├── demo_generator.py       # 纯运动学 4 杆 9 球演示数据生成器
│   ├── serve.py                # 跨平台本地 Web 与 REST API 服务
│   └── forensic/               # 可复用精测数学探针（零单场硬编码）
│       ├── camera_pnp.py       # 库鼻高度 3D PnP 与侧机位 SQPnP 标定
│       ├── subpixel_ball.py    # 96 射线亚像素球心拟合 & 重复帧检测
│       ├── trajectory_refine.py# 软 L1 碰库/碰撞子帧拟合 & IRLS 平滑
│       └── qa_gates.py         # 零穿模/防阻挡/衔接/重投影硬门禁
├── web/                        # 离线 Three.js 3D 交互工作台与程序化 PBR 资产
├── docs/
│   ├── ARCHITECTURE.md         # 六阶段架构与数学原理详解
│   └── AGENT_FORENSIC_PLAYBOOK.md # AI Agent 复杂赛事精测手册
├── examples/
│   └── match_config_template.json # 单场精测配置模板
├── tests/                      # Python + Node.js 自动化校验套件
├── run.py                      # 启动入口
├── requirements.txt
├── pyproject.toml
└── LICENSE                     # MIT License
```

---

## 开源边界说明（Open-Core）

本项目以 **MIT 协议**完整开源：
- 全部确定性顶视追踪引擎、几何反推算法、本地 Web 2D/3D 交互工作台与 `cue_track/forensic/` 数学探针；
- 3D 工作台所需的 **9 个程序化生成的球台 / 球杆 / 呢面 / 环境贴图运行时资产**（无第三方版权赛事原片、无商业字体、无版权音乐）。

**暂未开源部分**：
- 我们内部用于制作 9:16 电影级抖音成片的 Blender Cycles OptiX 光追剪辑渲染、配音混音与宣发合成流水线（`video_prod_*`）目前作为 **Nirvana 台球** 内部制作工作流保留闭源。

---

## 关于 Nirvana 台球

**Nirvana（涅槃）台球** 专注于高端手工台球杆自主研发、精密镶嵌工艺与 3D 台球战术视觉拆解。

- 我们希望通过开源 `CUE-TRACK-3D`，让更多球友低门槛地看懂走位、杆法、吃库与几何角度，在学习台球的路上少走弯路。
- 如果这个项目帮到了你，欢迎点一个 **Star ⭐**、提交 **Issue / PR**，或者分享你用它复盘的精彩球局！

---

## 运行自检测试

```bash
python -m unittest discover -s tests -v
node tests/test_physics.mjs
```

## 许可协议

本项目源码与程序化演示资产采用 [MIT License](LICENSE) 许可。内置 `web/vendor/three/` 遵循 [Three.js MIT License](web/vendor/three/LICENSE-THREE.txt)。

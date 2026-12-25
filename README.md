# StudyInbox Workbench · AI 学习收件夹（Gemini + Obsidian + Anki）

> 一站式 Windows 桌面学习工作台：把课件、图片、音视频或 B站 / YouTube 课程链接拖进窗口，自动由 **Antigravity (Gemini)** 生成 **Obsidian 中文微课讲义**、**可编辑 Canvas 思维导图**、**双语 Anki 闪卡**与**本机英文 MP3 发音**，自动同步 **AnkiWeb**，并根据复习中的「重来」记录自动生成**错题强化变式题**。

---

## 核心特性

### 1. 现代化原生桌面工作台（`pywebview` + WebView2）
- **浅色 / 深色模式一键切换**：内置低眩光暗夜青绿配色，自动联动 **Windows 10/11 原生深色标题栏**并持久化记忆。
- **原生大文件拖拽投喂**：直接从资源管理器/微信/桌面拖入 PDF、PPTX、DOCX、图片、本地 MP4/MKV/MP3、SRT/VTT 字幕，按原盘直拷进 `AI收件夹`，大视频零内存占用，自动按 SHA-256 去重。
- **B站 / YouTube 课程链接一键解析 & B站多分 P 批量展开**：支持直接粘贴带文字的分享文案或单集/分 P 链接，实时预览识别出的平台与去重状态；粘贴 B站链接时自动弹出「分 P 批量展开」条，可一键查询总集数并按范围（如 `P1 ~ P5`，单次上限 30 集）展开投放。
- **可读课程名自动命名**：在线课程自动获取视频真实标题（兜底 AI 中文主题）作为 Obsidian 笔记目录和 Anki 子牌组名（多批次自动归入同一目录/子牌组），告别难以辨认的 `BV` 编号。
- **实时分阶段进度条 + 动态剩余时间预估（ETA）**：跨页面展示四阶段进度（`提取/转写 → AI 初稿 → AI 复核 → MP3/导图/AnkiWeb 同步`），每秒平滑倒计时并根据本机实际速度自适应校准后续批次耗时。
- **一键单删 & 多选批量同步删除**：支持单条或全选/多选批量删除学习项目与错题强化记录——按安全顺序同步清理 `AI收件夹` 源文件/链接、Obsidian 讲义与导图、Anki 子牌组与卡片，并**合并触发一次 AnkiWeb 云端同步**（严格限制在 `AI学习::*` / `AI错题强化::*`，绝不触碰原有牌组和笔记）。
- **可视化设置与实时日志**：无需手改 JSON，界面内直接切换 Gemini 模型、调整每日限额、开关各功能模块、启停后台服务、一键同步 AnkiWeb 与查询 Antigravity 剩余额度。

### 2. 全自动 AI 学习流水线（Antigravity Gemini 驱动）
- **双轮生成 + 严格复核**：通过 Antigravity CLI（`agy --print --json-schema`）强校验结构化输出，先生成草稿再逐项核对公式、上下标、单位与原文摘录，降低幻觉。
- **多格式资料支持**：
  - 文档与图片：PDF、PNG、JPEG、WebP 原生处理；PPTX、DOCX 通过本机 **LibreOffice** 无头转 PDF。
  - 在线与本地课程：通过 `yt-dlp` + **Deno** 获取公开课程中英文字幕，无字幕时自动下载音频并使用本机 CPU 版 **faster-whisper** 转写（直接传入 FFmpeg 解码的 16kHz numpy PCM，彻底规避 PyAV 19+ 兼容问题）。
- **英文 MP3 发音（Edge 神经语音 + 本地离线 SAPI 双引擎）**：支持免 API Key 的微软 **Edge Neural TTS**（5 种美式/英式真人自然音色，断网时自动降级到本地 Windows `System.Speech` + FFmpeg），支持「仅对英文卡片配音」过滤与设置页一键窗内试听；正反面分别配音并缓存复用，写入 Anki 媒体库支持手机端播放。
- **原生 Obsidian Canvas 思维导图**：每批（最多 8 页或 8 个视频片段）自动生成同名 `.md` 讲义与 `.canvas` 白板导图并建立双向链接，工作台内支持一键直达 Obsidian 打开。
- **错题自动强化**：空闲时约每 10 分钟查询最近 7 天在 Anki 点过「重来（Again）」的 StudyInbox 卡片，每张生成 1–2 道全新英文迁移/情境变式题（附中文易错点与正反面 MP3），入库 `AI错题强化` 牌组并在 Obsidian `AI学习笔记/错题强化` 生成默认折叠答案的专项讲义，内置 7 天防重复冷却。

---

## 环境要求

- **操作系统**：Windows 10 / 11（64 位，系统已自带 WebView2 与英文 SAPI 语音包）
- **Python**：64 位 Python 3.11 或 3.12（含 Tk）
- **AI 引擎**：已安装并登录 **Antigravity CLI（`agy`）**（可通过 `agy usage` 验证登录与剩余额度）
- **笔记与记忆软件**：
  - [Obsidian](https://obsidian.md/)（启用内置 `Canvas` 核心插件）
  - [Anki 桌面端](https://apps.ankiweb.net/) + 官方插件 [AnkiConnect（2055492159）](https://ankiweb.net/shared/info/2055492159)
- **可选增强**：
  - [Deno](https://deno.com/)（用于 YouTube 视频 JS 解析，`Setup.cmd` 可自动引导安装）
  - [LibreOffice](https://www.libreoffice.org/)（用于直接处理 `.pptx` / `.docx` 课件）

---

## 快速开始

### 1. 克隆项目
```bash
git clone https://github.com/QIANwinner/StudyInbox-Workbench.git
cd StudyInbox-Workbench
```

### 2. 初始化环境与配置
1. 确保桌面 **Anki** 已打开，且已安装并启用 **AnkiConnect（2055492159）**（默认端口 `127.0.0.1:8765`）。
2. 双击运行 **`Setup.cmd`**：
   - 自动创建独立 `.venv` 并安装 `requirements.txt` 中的全部依赖；
   - 选择你现有的 Obsidian 仓库根目录（自动创建 `AI收件夹` 与 `AI学习笔记`，不改动任何原有笔记）；
   - 确认 Anki 用户、双字段问答笔记类型（如 `Basic` / `问答题`）、AnkiWeb 自动同步与每日 AI 请求上限；
   - 自动测试 Windows 英文语音与 FFmpeg MP3 合成，并生成本机 `settings.json`。

### 3. 启动桌面工作台
- 双击 **`App.cmd`** 或无黑框脚本 **`StudyInbox工作台.vbs`** 启动桌面工作台；
- 在窗口顶部确认 **后台自动处理服务** 与 **AnkiConnect** 亮绿灯后，直接拖入课件或粘贴 B站 / YouTube 链接即可开始自动制卡与记笔记！
- 如需纯命令行后台运行，也可直接双击 **`Start.cmd`**。

---

## 项目结构

```text
StudyInbox-Workbench/
├── app.py                  # pywebview 桌面工作台后端（状态、拖拽、批量同步删除、主题联动）
├── ui/
│   └── index.html          # 工作台现代前端界面（深/浅色模式、实时进度条与 ETA、多选批量管理）
├── study.py                # 核心后台守护进程（Antigravity Gemini 调用、复核、去重、入库、进度上报）
├── courses.py              # B站 / YouTube 链接规范化、yt-dlp 拉取、字幕解析与 Whisper 本机转写
├── enrich.py               # Windows System.Speech + FFmpeg 英文 MP3 合成与 JSON Canvas 导图生成
├── drills.py               # Anki 错题（Again）扫描、7 天冷却与英文变式强化题生成
├── link_input.py           # 轻量 Tkinter 链接录入小窗（备用）
├── Setup.cmd               # 一键创建 .venv、安装依赖与交互式初始化向导
├── Start.cmd               # 命令行后台守护进程启动脚本
├── App.cmd                 # 桌面工作台启动脚本
├── StudyInbox工作台.vbs     # 无黑框静默启动桌面工作台脚本
├── requirements.txt        # Python 依赖清单
├── settings.example.json   # 配置文件示例（实际 settings.json 已加入 .gitignore）
├── test_local.py           # 离线单元测试（PDF/图片、断点、限额、去重、离线队列）
└── test_features.py        # 离线功能测试（音视频抽帧、字幕、Canvas 拓扑、MP3 合成与错题过滤）
```

---

## 配置文件说明（`settings.json`）

可直接在工作台「设置」页可视化修改，参考 `settings.example.json`：

| 字段 | 说明 | 默认值 |
|---|---|---|
| `root` | Obsidian 仓库根目录路径 | 初始化选择 |
| `profile` | 目标 Anki 用户名（防误写其他用户） | 初始化检测 |
| `model` / `fields` | 双字段单向问答笔记类型及正反面字段名 | `Basic` / `问答题` |
| `ai_model` | Antigravity Gemini 模型名称 | `gemini-4-neon-medium` |
| `daily` | 每日本地 AI 请求上限（`0` 表示不限制） | `12` |
| `speech` | 是否自动合成正反面英文 MP3 发音 | `true` |
| `tts_engine` | 语音引擎（`edge` 神经语音 / `sapi` 本地离线） | `edge` |
| `tts_voice` | Edge 神经语音音色（美音/英音多选） | `en-US-JennyNeural` |
| `speech_english_only` | 仅对英文卡片配音（自动跳过纯中文卡） | `true` |
| `practice` | 是否开启错题自动强化 | `true` |
| `video` | 是否开启 B站 / YouTube 与本地音视频处理 | `true` |
| `cloud` | 入库后是否自动触发 AnkiWeb 同步 | `true` |
| `theme` | 工作台外观主题（`dark` / `light`） | `dark` |

---

## 运行离线测试

离线测试完全在临时目录运行，不消耗 AI 额度，也不会改动真实 Obsidian 仓库或 Anki 牌组：

```powershell
.venv\Scripts\python.exe -X utf8 test_local.py
.venv\Scripts\python.exe -X utf8 test_features.py
```

---

## 隐私与数据安全

- `settings.json` 与 `local-state/`（含学习缓存、转写文本、音频、日志）均已在 `.gitignore` 中排除，不会随代码提交。
- 程序永不移动或改写你原有的 Obsidian 笔记与 Anki 牌组；工作台的一键/批量删除功能强制校验路径与 `AI学习::*` / `AI错题强化::*` 牌组前缀。

---

## 致谢与许可

基于 StudyInbox 2.0 架构深度重构与桌面化增强，适配 Antigravity Gemini CLI 后端与 `pywebview` 原生工作台。以 [MIT License](LICENSE) 开源发布。

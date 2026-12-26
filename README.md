# StudyInbox Workbench · AI 学习收件夹（多 AI 引擎 + Obsidian + Anki）

<p align="center">
  <strong>简体中文</strong> · <a href="README_EN.md">English</a> · <a href="CHANGELOG.md">更新日志</a> · <a href="https://github.com/QIANwinner/StudyInbox-Workbench/releases/latest">下载便携版</a>
</p>

[![Offline Tests](https://github.com/QIANwinner/StudyInbox-Workbench/actions/workflows/test.yml/badge.svg)](https://github.com/QIANwinner/StudyInbox-Workbench/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/QIANwinner/StudyInbox-Workbench?color=18a999)](https://github.com/QIANwinner/StudyInbox-Workbench/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> 一站式 Windows 原生桌面学习工作台：把课件、图片、音视频、B站 / YouTube 课程、**arXiv 论文**或**技术博客网页**拖进窗口，自动由 **Antigravity Gemini / OpenAI 兼容 API / 本地 Ollama** 生成 **Obsidian 中文微课讲义**、**可编辑 Canvas 思维导图**、**问答或 Cloze 填空 Anki 闪卡**与**神经语音英文 MP3 发音**，自动按分类归档并同步 **AnkiWeb**，同时统计**近 30 天薄弱知识点**并生成**错题强化变式题**。

---

## 界面预览

| 深色模式 · 投喂与实时进度条（arXiv / B站 / 网页） | 浅色模式 · 学习成果筛选与卡片预览 |
| :---: | :---: |
| ![Workbench Dark](docs/screenshots/workbench-dark.png) | ![Workbench Light](docs/screenshots/workbench-light.png) |

| 近 30 天薄弱点统计看板（公式美化） | 卡片预览 · 公式排版与翻卡自测模式 |
| :---: | :---: |
| ![Drills Analytics](docs/screenshots/drills-analytics.png) | ![Flip Card Quiz](docs/screenshots/flip-quiz.png) |

---

## 核心特性

### 1. 现代化原生桌面工作台（`pywebview` + WebView2）
- **浅色 / 深色模式 + 可折叠侧边栏（分屏友好）**：低眩光暗夜青绿配色，自动联动 **Windows 10/11 原生深色标题栏**；支持手动一键折叠侧边栏，且窗口缩窄时自动收起为 68px 图标栏，和 Obsidian / Anki 左右分屏视野更宽敞。
- **单实例防双开 + 系统托盘 + Windows 完成通知**：重复双击自动唤醒已有窗口；支持最小化到右下角系统托盘常驻（右键快速打开窗口 / 扫描错题 / 打开收件夹 / 退出）；资料处理完成或错题强化生成后弹出 Windows Toast 通知。
- **多来源资料一键投喂（含 `Ctrl+V` 贴图 & 快速纯文本笔记）**：
  - **本地文件原生拖拽**：PDF、PPTX、DOCX、MD、PNG/JPG/WebP、本地 MP4/MKV/MP3/WAV、SRT/VTT 字幕，按原盘直拷进 `AI收件夹`（大视频零内存占用），自动按 SHA-256 去重；支持在投喂页直接 **`Ctrl+V` 粘贴微信/屏幕截图**自动保存入库。
  - **课程 / 论文 / 网页 & 快速文本笔记双切页**：支持 B站（含分 P 批量展开）、YouTube、arXiv 论文与公开网页文章，也可直接切换「📝 快速文本笔记」粘贴课堂文字或公式推导立即生成微课与闪卡。
- **分类子目录与多级牌组路由**：自动读取你 Obsidian 仓库已有分类目录，投喂区顶部内联一键选归类，自动写入 `AI学习笔记/<分类>/<可读标题>` 与嵌套 Anki 牌组 `AI学习::<分类>::<可读标题>`，首屏完整呈现收件夹队列。
- **学习成果搜索筛选 + 数学公式美化、翻卡自测与在线编辑**：点击「卡片」可在弹窗内预览已自动排版美化 `$...$` 数学公式（分式、根号、上下标、希腊字母）的闪卡，支持切换 **🃏 翻卡自测模式**（窗内速刷 + 掌握统计）、**✏️ 在线编辑同步 Anki & AnkiWeb**、窗内试听发音与单卡同步删除。
- **四分栏设置中心 + 未保存浮动提醒 + 本地缓存清理**：设置页拆分为「AI 引擎与画像 / 制卡与语音 / 同步与桌面 / 存储与维护」4 个清爽分栏，修改任意项自动浮出底部保存条；支持一键查看与清理 `voice-cache` 语音及临时缓存。
- **日志按级别语法高亮 + 关键字过滤**：`watcher.log` 按成功（绿）/ 暂缓重试（黄）/ 报错（红）自动着色，支持实时关键字过滤与一键清空。
- **进度条一键「跳过本任务」**：处理大视频或错误链接时无需停止整个后台服务，点击进度条右侧「跳过本任务」即可安全中止当前任务并继续处理后续队列。
- **工作台内置 3 步可视化首次引导页**：首次启动自动在工作台内通过 3 步向导完成「选择 Obsidian 仓库 → 检测 AnkiConnect → 选择 AI 引擎并实测连通性」，告别老式命令行/Tkinter 弹窗。
- **一键生成「考前 1 页纸速查表 / 10 题模拟自测卷」**：在「学习成果」页勾选课程或在「错题强化」页点击按钮，AI 自动汇总重难点公式与高频错题，生成带折叠答案的考前冲刺讲义存入 Obsidian `AI学习笔记/考前冲刺/` 并一键打开。
- **一键单删 & 多选批量同步删除**：按安全顺序同步清理 `AI收件夹` 源文件/链接、Obsidian 讲义与导图、Anki 子牌组与卡片，并合并触发一次 AnkiWeb 同步（严格限制在 `AI学习::*` / `AI错题强化::*`，绝不触碰原有笔记和牌组）。
- **实时分阶段进度条 + 动态 ETA**：跨页面展示四阶段进度（`提取/转写 → AI 初稿 → AI 复核 → 语音/导图/AnkiWeb 同步`），每秒平滑倒计时并自适应校准耗时。
- **干净日志管理**：`watcher.log` 对 Anki 离线状态去重不再每 10 分钟刷屏，超过 800 行自动滚动保留最新 500 行；AI 调用恢复后自动清理过期 `last_ai_error.log`；日志页支持「清空日志」。

### 2. 多 AI 引擎与个性化制卡流水线
- **课程总览 MOC + 一键导出分享 & 重新生成**：每门课自动生成 `00_课程总览.md` 索引页汇总全章微课、Canvas 导图与自测题；支持一键导出 **Anki 共享牌组（`.apkg`，不含个人复习记录）**或**完整合并讲义（`.md`）**发给同学；支持点击「🔄 重做」保留原始素材并用新模型/密度/模板一键重新制卡。
- **三大可插拔 AI 后端 + 限流自动备用切换（Fallback）**：
  - 支持 **Antigravity CLI (`agy`)**、**OpenAI 兼容 API**（DeepSeek / OpenRouter / 硅基流动等）与 **Ollama 本地大模型**，设置页可一键「测试连接」并配置**备用兜底模型**（主模型限流或超时自动无缝降级重试，挂机批处理不中断）。
- **可自定义学习画像、制卡密度与补充指令**：内置 4 套快捷预设，可自由填写学科画像、切换 `全英文考试 / 中英双语 / 全中文` 制卡语言、选择 **基础问答卡** 或 **Cloze 填空卡**，并自由调节 **制卡密度（精简 3–5 / 均衡 5–8 / 详尽 8–12 张/批）** 与 **自定义补充提示词**。
- **双轮严谨复核 / 单轮极速模式可选**：重要考试开启双轮复核逐项核对公式、上下标、单位与原文摘录降低幻觉；普通博客/速览关闭复核切换单轮极速模式，**提速 1 倍、省一半 AI 额度**。课件截图自动以高清晰度 JPEG（`quality=85`）压缩发送，体积减少 **70–85%**。
- **Anki 卡片背面直达 Obsidian 讲义（反向深链）**：每张入库卡片背面底部自动附带 `obsidian://open?...` 深链，在 Anki 刷卡遗忘推导时点击即可直达对应 Obsidian 微课与 Canvas 导图。
- **Edge 神经语音 + 本地离线 SAPI 双引擎**：支持免 API Key 的微软 **Edge Neural TTS**（5 种美式/英式自然音色，断网自动回退本机 SAPI + FFmpeg），支持「仅对英文卡片配音」与设置页一键窗内试听。
- **原生 Obsidian Canvas 思维导图**：每批自动生成同名 `.md` 讲义与 `.canvas` 白板导图并建立双向链接，工作台一键直达 Obsidian。
- **近 30 天薄弱点统计 + 错题即时强化**：统计 Anki 近 30 天「重来（Again）」高频失分课程排行与 Top 6 遗忘卡片；点击「🔍 立即扫描错题」无需等待定时轮询即可立刻生成全新变式强化题与专项讲义。
- **Anki 自动路径检测**：自动探测 `Program Files`、`Program Files (x86)`、`%LOCALAPPDATA%\Programs\Anki` 与 `PATH` 中的 Anki 可执行文件，无需写死安装路径。

---

## 环境要求

- **操作系统**：Windows 10 / 11（64 位，系统自带 WebView2 与英文 SAPI 语音包）
- **Python**：64 位 Python 3.11 或 3.12（含 Tk）
- **AI 引擎（三选一）**：
  - **Antigravity CLI (`agy`)**（已登录，可通过 `agy usage` 验证）
  - 任意 **OpenAI 兼容 API**（填写 Base URL + API Key + 模型名）
  - 本地 **Ollama**（默认 `http://127.0.0.1:11434`）
- **笔记与记忆软件**：
  - [Obsidian](https://obsidian.md/)（启用内置 `Canvas` 核心插件）
  - [Anki 桌面端](https://apps.ankiweb.net/) + 官方插件 [AnkiConnect（2055492159）](https://ankiweb.net/shared/info/2055492159)
- **可选增强**：
  - [Deno](https://deno.com/)（用于 YouTube 视频 JS 解析）
  - [LibreOffice](https://www.libreoffice.org/)（用于直接处理 `.pptx` / `.docx` 课件）

---

## 快速开始

### 方式 A：免 Python 绿色便携版（推荐普通用户）
前往 [GitHub Releases](https://github.com/QIANwinner/StudyInbox-Workbench/releases) 下载 `StudyInbox-Workbench-Portable-vX.Y.Z-Windows.zip`，解压后直接双击 **`StudyInbox-Workbench.exe`**，按内置 3 步引导页完成连接即可使用（无需安装 Python）。

### 方式 B：源码部署（推荐开发者 / 自定义扩展）
```bash
git clone https://github.com/QIANwinner/StudyInbox-Workbench.git
cd StudyInbox-Workbench
```

1. 确保桌面 **Anki** 已打开，且已安装并启用 **AnkiConnect（2055492159）**（默认端口 `127.0.0.1:8765`）。
2. 双击运行 **`Setup.cmd`**（支持轻量安装，最高省下 ~370 MB 磁盘空间）：
   - 自动创建独立 `.venv` 并安装轻量核心依赖 [`requirements-core.txt`](requirements-core.txt)（约 140 MB）；
   - 自动检测系统 `PATH` 是否已有 `ffmpeg`，已有则跳过 100 MB 的 `imageio-ffmpeg`；
   - 可按需选择是否安装本机无字幕语音转写扩展 [`requirements-asr.txt`](requirements-asr.txt)（`faster-whisper`，约 270 MB）；
   - 依赖安装完成后自动启动桌面工作台内置 3 步可视化引导页完成首次配置。

### 3. 启动桌面工作台
- 双击 **`App.cmd`** 或无黑框脚本 **`StudyInbox工作台.vbs`** 启动桌面工作台；
- 在「设置」页可按需切换 AI 后端、学习画像、制卡语言、Cloze 填空模式、语音音色与系统托盘选项；
- 确认顶部 **后台自动处理服务** 与 **AnkiConnect** 亮绿灯后，拖入课件或粘贴 B站 / YouTube / arXiv / 网页链接即可全自动处理！

---

## 项目结构

```text
StudyInbox-Workbench/
├── app.py                  # pywebview 桌面工作台后端（状态、拖拽、批量/单卡删除、薄弱点统计、托盘）
├── ui/
│   ├── index.html          # 工作台结构（投喂、学习成果、错题看板、日志、设置、卡片预览弹窗）
│   ├── style.css           # 深/浅色主题变量、响应式布局、进度条与看板样式
│   └── app.js              # 前端状态管理、链接解析、分P展开、搜索筛选与交互逻辑
├── study.py                # 核心后台守护进程（双轮生成复核、分类/牌组路由、去重入库、日志滚动）
├── providers.py            # 可插拔多 AI 引擎适配层（Antigravity CLI / OpenAI 兼容 API / Ollama）
├── web_ingest.py           # arXiv 论文 PDF/标题拉取与公开网页正文清洗提取（含 SSRF 校验）
├── notify.py               # Windows 单实例互斥锁、系统托盘（pystray）与 Toast 完成通知
├── courses.py              # B站 / YouTube 链接规范化、yt-dlp 拉取、字幕解析与 Whisper 本机转写
├── enrich.py               # Edge Neural TTS / Windows SAPI 英文 MP3 合成与 JSON Canvas 导图生成
├── drills.py               # Anki 错题（Again）扫描、7 天冷却与个性化变式强化题生成
├── link_input.py           # 轻量 Tkinter 链接录入小窗（备用）
├── docs/screenshots/       # 工作台深/浅色与错题看板预览图
├── .github/workflows/      # GitHub Actions 自动化离线测试工作流
├── Setup.cmd               # 一键创建 .venv、安装依赖与交互式初始化向导
├── Start.cmd               # 命令行后台守护进程启动脚本
├── App.cmd                 # 桌面工作台启动脚本
├── StudyInbox工作台.vbs     # 无黑框静默启动桌面工作台脚本
├── requirements.txt        # 完整 Python 依赖清单（含本机 Whisper）
├── requirements-core.txt   # 轻量核心依赖（约 140 MB，跳过 Whisper 与冗余 FFmpeg）
├── requirements-asr.txt    # 可选本机无字幕视频转写依赖（faster-whisper）
├── .gitattributes          # 发行包自动排除预览大图，Release Zip < 100 KB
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
| `model` / `fields` | 双字段问答笔记类型及正反面字段名 | `Basic` / `问答题` |
| `ai_provider` | AI 后端引擎（`agy` / `openai` / `ollama`） | `agy` |
| `ai_model` | 所用 AI 模型名称 | `gemini-4-neon-medium` |
| `api_base` / `api_key` | OpenAI 兼容 API 地址与密钥（仅 `openai` 生效） | `https://api.openai.com/v1` / `""` |
| `ollama_url` | 本地 Ollama 服务地址（仅 `ollama` 生效） | `http://127.0.0.1:11434` |
| `persona` | 自定义学习者画像与学科背景 | 可自由配置 |
| `card_lang` | 制卡语言（`en_exam` / `bilingual` / `zh`） | `en_exam` |
| `card_type` | 卡片题型（`basic` 基础问答 / `cloze` 填空挖空） | `basic` |
| `active_category` | 投喂默认归类子目录（空或「默认」不分组） | `""` |
| `daily` | 每日本地 AI 请求上限（`0` 表示不限制） | `12` |
| `speech` / `tts_engine` / `tts_voice` | 英文 MP3 开关、引擎（`edge`/`sapi`）与音色 | `true` / `edge` / `en-US-JennyNeural` |
| `speech_english_only` | 仅对英文卡片配音（自动跳过纯中文卡） | `true` |
| `practice` / `video` / `cloud` | 错题强化、音视频处理、AnkiWeb 自动同步开关 | `true` |
| `toast` / `minimize_to_tray` | Windows 完成通知与关闭窗口最小化到托盘 | `true` / `false` |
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

- `settings.json`（含个人路径与 API Key）与 `local-state/`（含学习缓存、转写文本、音频、日志）均已在 `.gitignore` 中排除，不会随代码提交。
- 程序永不移动或改写你原有的 Obsidian 笔记与 Anki 牌组；工作台的一键/批量删除功能强制校验路径与 `AI学习::*` / `AI错题强化::*` 牌组前缀。
- 网页文章抓取模块内置主机校验，自动拒绝 `localhost` / 内网私有 IP（防 SSRF）。

---

## 致谢与许可

基于 StudyInbox 2.0 架构深度重构与桌面化增强，适配多 AI 后端与 `pywebview` 原生工作台。以 [MIT License](LICENSE) 开源发布。

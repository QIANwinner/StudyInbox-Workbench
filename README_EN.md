# StudyInbox Workbench · AI Learning Inbox (Multi-AI + Obsidian + Anki)

<p align="center">
  <strong>English</strong> · <a href="README.md">简体中文</a> · <a href="CHANGELOG.md">Changelog</a> · <a href="https://github.com/QIANwinner/StudyInbox-Workbench/releases/latest">Download Portable</a>
</p>

[![Offline Tests](https://github.com/QIANwinner/StudyInbox-Workbench/actions/workflows/test.yml/badge.svg)](https://github.com/QIANwinner/StudyInbox-Workbench/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/QIANwinner/StudyInbox-Workbench?color=18a999)](https://github.com/QIANwinner/StudyInbox-Workbench/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> All-in-one Windows native desktop learning workbench: drop PDFs, slides, screenshots (`Ctrl+V`), quick notes, local videos, **Bilibili / YouTube** courses, **arXiv papers**, or **web articles** into the window — **Antigravity Gemini / OpenAI-compatible API / Local Ollama** automatically produces **Obsidian micro-lessons**, **Course MOC overviews**, **editable Canvas mind maps**, **Q&A or Cloze Anki flashcards** with **Edge Neural TTS**, **30-day weak-point analytics**, **adaptive mistake drills**, and **1-page exam cheat sheets**.

---

## Screenshots

| Dark Mode · Compact Feed & Real-Time Progress | Light Mode · Learning Results & Export |
| :---: | :---: |
| ![Workbench Dark](docs/screenshots/workbench-dark.png) | ![Workbench Light](docs/screenshots/workbench-light.png) |

| 30-Day Weak-Point Analytics (Beautified Math) | Flashcard Preview · Math Rendering & Flip Quiz |
| :---: | :---: |
| ![Drills Analytics](docs/screenshots/drills-analytics.png) | ![Flip Card Quiz](docs/screenshots/flip-quiz.png) |

---

## Key Features

### 1. Native Desktop Workbench (`pywebview` + WebView2)
- **Light / Dark Theme + Collapsible Sidebar**: Native Windows 10/11 dark titlebar integration; collapsible 68px icon rail (manual toggle or auto-collapse below 960px) designed for split-screen study alongside Obsidian and Anki.
- **Built-in 3-Step Visual Onboarding**: Zero-CLI first-run setup inside the app (`Pick Obsidian Vault → Detect AnkiConnect → Pick & Test AI Engine`).
- **Multi-Source Ingestion**:
  - **Drag-and-Drop + `Ctrl+V` Screenshots + Quick Text Notes**: Supports PDF, PPTX, DOCX, MD, PNG/JPG/WebP, MP4/MKV/MP3/WAV, SRT/VTT; press `Ctrl+V` to paste screenshots directly or switch to the Quick Note tab for instant Markdown ingestion.
  - **Online Courses, arXiv Papers & Web Articles**: Supports Bilibili (with multi-part P1–PN batch expansion), YouTube, arXiv (auto-fetches Atom title + official PDF), and public web articles (with SSRF private-IP protection).
- **Category Subfolder & Nested Deck Routing**: Auto-discovers your Obsidian vault categories and routes generated notes to `AI学习笔记/<Category>/<Readable Title>` and Anki cards to `AI学习::<Category>::<Readable Title>`.
- **Automatic Course MOC + One-Click `.apkg` / Merged `.md` Export**: Automatically builds a `00_课程总览.md` Map of Content per course linking every section & Canvas mind map; export any course as a shareable `.apkg` deck (without personal scheduling history) or a single merged Markdown guide.
- **Interactive Flashcard Modal**: Offline math beautification (`\frac`, `\sqrt`, Greek letters, super/subscripts), **Flip-Card Quick Quiz Mode**, inline editing synced to Anki & AnkiWeb (`updateNoteFields`), audio playback, and single-card synced deletion.
- **Regenerate & Task Control**: Click **Skip Current Task** on the live progress bar without stopping the background daemon, or click **Regenerate** on any finished item to rebuild it with a new AI model, card language, density, or custom prompt while preserving the source file.
- **4-Tab Settings Center + Storage Maintenance**: Organized tabs (`AI & Persona`, `Cards & Voice`, `Sync & Desktop`, `Storage & Maintenance`) with floating unsaved-changes bar, cache size inspector, and one-click cache cleaner.

### 2. Multi-AI Pipeline, Resilience & Performance
- **Pluggable AI Backends + Automatic Fallback Failover**:
  - **Antigravity CLI (`agy` · Gemini)**, **OpenAI-compatible APIs** (DeepSeek / OpenRouter / SiliconFlow / Gemini API, with live `/models` connectivity test), and **Local Ollama** (100% offline).
  - Configure an optional **Fallback Provider / Model** so rate limits or timeouts automatically fail over mid-batch without halting overnight queues.
- **Customizable Study Controls**: Learner persona presets, card language (`English Exam` / `Bilingual` / `Chinese`), card mode (`Basic Q&A` / `Cloze`), **Card Density** (`Concise 3–5` / `Balanced 5–8` / `Detailed 8–12`), **Custom Prompt Instructions**, and **2-Round Strict Audit vs 1-Round Fast Mode**.
- **Obsidian Backlinks & Exam Pack Generator**: Every Anki card footer links straight back to its Obsidian lesson via `obsidian://open?...`; generate a **1-Page Exam Cheat Sheet + 10-Question Mock Quiz** from selected courses or recent weak cards in one click.
- **Fast & Lean Runtime**: PEP 562 lazy imports (`study.py` idles at **~2.3 MB RAM**), automatic Whisper model unloading after transcription (frees 400–650 MB), MuPDF cache shrinking, 5-way concurrent Edge Neural TTS, SHA-256 poll caching, and instant wake-up signaling.

---

## Quick Start

### Option A: Python-Free Windows Portable (Recommended)
1. Download `StudyInbox-Workbench-Portable-vX.Y.Z-Windows.zip` from [GitHub Releases](https://github.com/QIANwinner/StudyInbox-Workbench/releases/latest).
2. Extract and double-click **`StudyInbox-Workbench.exe`**.
3. Follow the built-in 3-step visual onboarding wizard (ensure desktop [Anki](https://apps.ankiweb.net/) is open with [AnkiConnect `2055492159`](https://ankiweb.net/shared/info/2055492159) installed).

### Option B: Source Setup (Developers / Full Local Whisper ASR)
```bash
git clone https://github.com/QIANwinner/StudyInbox-Workbench.git
cd StudyInbox-Workbench
```
Double-click **`Setup.cmd`** — it creates `.venv`, installs lightweight core packages (`requirements-core.txt`, ~140 MB), reuses system `ffmpeg` when available, optionally installs local `faster-whisper` (`requirements-asr.txt`), and launches the visual Workbench wizard.

---

## Running Offline Tests

All offline tests run in isolated temp directories without consuming AI quota or touching your Obsidian vault / Anki decks:

```powershell
.venv\Scripts\python.exe -X utf8 test_local.py
.venv\Scripts\python.exe -X utf8 test_features.py
```

---

## Privacy & License

- `settings.json` (vault paths & API keys) and `local-state/` (caches, transcripts, audio, logs) are git-ignored and never leave your machine except to your configured AI endpoint.
- Your existing Obsidian notes and Anki decks are never altered or moved; all synced deletes strictly verify `AI学习::*` / `AI错题强化::*` prefixes.
- Released under the [MIT License](LICENSE).

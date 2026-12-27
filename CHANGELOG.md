# Changelog

All notable changes to **StudyInbox Workbench** are documented in this file.

## [v1.1.3] - 2026-12-27
### Added
- **Prominent Independent Output Toggles (`Obsidian 笔记 & 导图` / `Anki 卡片 & 同步`)**: Added a high-visibility toggle bar at the top of the Feed page (mirrored in Settings) to independently enable/disable Obsidian note generation and Anki card generation with guardrails preventing both from being disabled simultaneously.
- **Zero-Anki & Quota-Saving Modes**: Turning off Anki cards instructs the AI to skip flashcard generation (`cards: []`), skips TTS synthesis and AnkiConnect calls (works even when desktop Anki is closed), omits empty self-test sections, and allows deleting note-only items offline. Turning off Obsidian notes focuses the AI purely on high-value flashcards without writing `.md` / `.canvas` files.
- **Hot-Reloading Config in Background Watcher**: `study.py` automatically reloads `settings.json` before processing each item, so toggling output modes takes effect immediately without restarting the background service.
- **Antigravity CLI `--effort` Pass-Through**: Configured `reasoning_effort` now forwards `--effort` natively to `agy`.

### Fixed
- **Antigravity (`agy`) Long-Video Stream Interruption Resilience**: Upgraded `agy` retry logic to 3-step backoff (`6s → 12s`) with automatic `--json-schema`-free raw JSON fallback (plus strict schema validation) when long Chinese batches trigger upstream `finished_reason: "interrupted"`, and replaced misleading login/network errors with accurate diagnostics.

## [v1.1.2] - 2026-12-26
### Added
- **Auto Model Discovery for OpenAI-Compatible APIs & Ollama**: Entering API Base URL and API Key automatically fetches available models (with auto `/v1` normalization, reasoning-model `🧠` badge sorting, and live keyword filtering for large relays).
- **Reasoning Effort Control (`reasoning_effort`)**: Select `Auto / None / Low / Medium / High` reasoning effort for thinking models (`o1/o3/o4`, `GPT-5`, `DeepSeek-R1`, `Gemini 2.5+/3`, `Claude 3.7/4`, `Qwen3`) with automatic graceful HTTP 400 fallback for non-reasoning models.
- **One-Click Windows Autostart Toggle**: Manage silent boot autostart directly in Settings (`☁️ 同步与桌面`), supporting both source (`pythonw.exe`) and Python-free Portable (`--worker`) builds.

## [v1.1.1] - 2026-12-26
### Added
- **Automatic Course MOC (`00_课程总览.md`)**: Every processed course automatically maintains a Map of Content linking all section notes, Canvas mind maps, and aggregated self-test questions.
- **One-Click Course Export (`.apkg` / Merged `.md`)**: Export any finished course as a shareable Anki `.apkg` deck (scheduling history stripped) or a single merged Markdown guide with collapsible answers.
- **Card Density, Custom Prompt & One-Click Regenerate**: Choose card density (`concise` 3–5 / `balanced` 5–8 / `detailed` 8–12), add custom prompt rules, and regenerate any existing item using new settings while preserving the source file/link.
- **Automatic Fallback AI Failover**: Configure a backup AI provider/model to seamlessly take over if the primary model hits rate limits or timeouts.
- **Internationalization & Open-Source Polish**: Added `README_EN.md` with top bilingual switcher, `CHANGELOG.md`, and GitHub Issue templates.

## [v1.1.0] - 2026-12-25
### Added
- **Compact Above-the-Fold Layout & Collapsible Sidebar**: Inline category selector inside Feed header (~80px vertical space saved) + manual/responsive 68px icon rail for split-screen study.
- **`Ctrl+V` Clipboard Screenshot & Quick Text Note**: Paste screenshots directly on the Feed page or submit Markdown/text snippets natively (`LocalTextDoc` `.md` support).
- **Offline Math Beautification & Flip-Card Quiz Mode**: Renders `$...$` fractions, roots, Greek symbols, and super/subscripts in flashcard preview & weak-point Top 6; interactive flip-card quick review inside the preview modal.
- **4-Tab Settings Center + Dirty-Save Bar + Storage Maintenance**: Reorganized settings into 4 clean tabs with floating unsaved-changes bar, disk usage breakdown, and one-click cache cleaner.
- **Color-Coded Logs & Rich Empty States**: Live log keyword filtering, status color-coding, and actionable empty-state cards.

## [v1.0.4] - 2026-12-25
### Added
- Inline flashcard editing synced to Anki & AnkiWeb (`updateNoteFields`) while preserving audio & diagrams.
- Live progress bar **Skip Current Task** button (safely terminates active AI subprocess and advances queue).
- **2-Round Strict Audit vs 1-Round Fast Mode** toggle (2x speed & 50% quota savings when disabled).
- JPEG (`quality=85`) slide compression + live OpenAI-compatible remote connectivity probe (`/models` + 1-token fallback).
- Anki card footer deep-links back to Obsidian lessons (`obsidian://open?...`).
- One-click **Exam Cheat Sheet + 10-Question Mock Quiz** generator.
- Built-in 3-step visual onboarding wizard replacing legacy Tkinter setup dialogs.
- Automated GitHub Actions Python-free Windows Portable build (`StudyInbox-Workbench-Portable-*.zip`, ~49 MB).

## [v1.0.3] - 2026-12-25
### Changed & Optimized
- SHA-256 `(path, size, mtime_ns)` poll cache in Workbench (71× faster file hashing, zero idle disk I/O).
- 5-way concurrent Edge Neural TTS batch synthesis (4–5× faster audio generation).
- Instant wake-up signaling (`wake.signal`) cutting trigger latency from up to 35s to ~250ms.
- Single-call `yt-dlp --write-info-json` title/media fetch + 4-thread parallel video frame extraction.
- Automatic Whisper unloading after transcription (frees 400–650 MB RAM), PEP 562 lazy imports, MuPDF store shrink, and Windows working-set trim (~2.3 MB idle watcher).
- Split `requirements-core.txt` / `requirements-asr.txt`, system `ffmpeg` reuse, and `.gitattributes` shrinking source release zip to < 120 KB.

## [v1.0.2] - 2026-12-25
### Added
- Pluggable multi-AI providers (`agy`, OpenAI-compatible API, local Ollama) with connection test.
- arXiv paper PDF/title auto-ingestion and SSRF-safe public web article extraction.
- Category subfolder & 3-level nested Anki deck routing auto-seeded from Obsidian vault folders.
- Customizable learner persona, card language (`en_exam` / `bilingual` / `zh`), presets, and Cloze card mode.
- Flashcard preview modal with single-card synced delete, 30-day weak-point analytics, and immediate drill scan.
- Windows single-instance lock, system tray (`pystray`), Toast notifications, log deduplication/rotation, Anki auto-detection, modular frontend, and GitHub Actions CI.

## [v1.0.1] - 2026-12-25
### Added
- Readable course titles for Bilibili/YouTube folders & Anki decks.
- Bilibili multi-part (`P1 ~ P5`) batch expander.
- Edge Neural TTS with 5 natural voices, English-only filtering, in-app voice preview, and SAPI fallback.

## [v1.0.0] - 2026-12-24
### Added
- Initial public release of StudyInbox Workbench (`pywebview` native desktop app, Dark/Light theme, real-time 4-stage progress & ETA, single/batch synchronized Obsidian + Anki + AnkiWeb deletion, Antigravity Gemini pipeline, Canvas mind maps, and adaptive mistake drills).

"""StudyInbox Workbench Desktop App (pywebview + Modular AI Backends)."""
import base64
import ctypes
import datetime
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

import webview
from webview.dom import DOMEventHandler

import courses
import drills
import enrich
import notify
import providers
import study
import web_ingest

HOME = Path(__file__).resolve().parent
UI_FILE = HOME / "ui" / "index.html"
WATCHER_LOG = study.DB / "watcher.log"

DOC_EXTS = {".pdf", ".pptx", ".docx"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED_EXTS = study.EXT

AGY_MODELS = [
    ("gemini-4-neon-medium", "Gemini Neon (Medium) · 推荐均衡"),
    ("gemini-4-neon-high", "Gemini Neon (High) · 深度解析"),
    ("gemini-4-neon-low", "Gemini Neon (Low) · 快速轻量"),
    ("gemini-4-carbon-medium", "Gemini Carbon (Medium)"),
    ("gemini-4-carbon-high", "Gemini Carbon (High)"),
]

STUDY_PRESETS = [
    {
        "id": "ee_en",
        "label": "工科全英文考试",
        "persona": "高校理工科学生，全英文考试，重视概念辨析、公式适用条件与推导关键步骤",
        "card_lang": "en_exam",
        "card_type": "basic",
    },
    {
        "id": "cs_bi",
        "label": "计算机 / AI 中英双语",
        "persona": "计算机与人工智能方向学习者，关注算法原理、架构设计、关键英文术语与工程实战",
        "card_lang": "bilingual",
        "card_type": "basic",
    },
    {
        "id": "paper_zh",
        "label": "论文精读 / 中文复习",
        "persona": "科研论文与中文课程学习者，重点提炼研究动机、核心方法、公式含义与实验结论",
        "card_lang": "zh",
        "card_type": "basic",
    },
    {
        "id": "cloze_drill",
        "label": "专业术语 Cloze 填空",
        "persona": "高校专业课高效记忆者，重点掌握关键定义、核心公式项与高频易混术语",
        "card_lang": "bilingual",
        "card_type": "cloze",
    },
]


def _file_kind(ext: str) -> str:
    ext = ext.lower()
    if ext in DOC_EXTS:
        return "document"
    if ext in IMG_EXTS:
        return "image"
    if ext in courses.MEDIA:
        return "media"
    if ext in courses.SUBS:
        return "subtitle"
    if ext in courses.LINKS:
        return "links"
    return "other"


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n:.1f} GB"


def _set_win_dark_titlebar(window, dark: bool) -> None:
    if os.name != "nt" or window is None:
        return
    try:
        native = getattr(window, "native", None)
        if native is None:
            return
        handle = int(native.Handle.ToInt64())
        val = ctypes.c_int(1 if dark else 0)
        dwmapi = ctypes.windll.dwmapi
        if dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(val), ctypes.sizeof(val)) != 0:
            dwmapi.DwmSetWindowAttribute(handle, 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def _find_anki_exe() -> Path | None:
    candidates = [
        Path(r"C:\Program Files\Anki\Anki.exe"),
        Path(r"C:\Program Files (x86)\Anki\Anki.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Anki" / "anki.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Anki" / "Anki.exe",
    ]
    for p in candidates:
        if p.is_file():
            return p
    w = shutil.which("anki") or shutil.which("anki.exe")
    return Path(w) if w else None


def _is_watcher_running() -> bool:
    lock_path = study.DB / "watch.lock"
    if not lock_path.exists() or os.name != "nt":
        return False
    import msvcrt

    f = None
    try:
        f = lock_path.open("r+b")
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        return False
    except OSError:
        return True
    finally:
        if f is not None:
            try:
                f.close()
            except OSError:
                pass


def _find_watcher_pids() -> list[int]:
    if os.name != "nt":
        return []
    try:
        r = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='pythonw.exe'\" "
                "| Where-Object { $_.CommandLine -like '*study.py*' -and $_.CommandLine -notlike '*--setup*' } "
                "| Select-Object -ExpandProperty ProcessId",
            ],
            capture_output=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        pids = []
        for line in r.stdout.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if line.isdigit() and int(line) != os.getpid():
                pids.append(int(line))
        return pids
    except Exception:
        return []


def _runtime_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    extra = [
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin"),
        str(Path.home() / ".deno" / "bin"),
        str(Path(os.environ.get("APPDATA", "")) / "npm"),
    ]
    current = env.get("PATH", "")
    prefix = os.pathsep.join(p for p in extra if p and p not in current)
    if prefix:
        env["PATH"] = prefix + os.pathsep + current
    return env


class Api:
    """Exposed to pywebview JS. Keep all internal attributes prefixed with '_'."""

    def __init__(self):
        self._window = None
        self._lock = threading.Lock()
        self._agy_cache = {"text": "", "ts": 0.0}
        self._hash_cache = {}
        self._quitting = False

    def _digest_cached(self, p: Path, st=None) -> str:
        st = st or p.stat()
        key = (str(p), st.st_size, st.st_mtime_ns)
        cached = self._hash_cache.get(key)
        if cached:
            return cached
        val = study.digest(p)
        if len(self._hash_cache) > 512:
            self._hash_cache.clear()
        self._hash_cache[key] = val
        return val

    def _set_window(self, window):
        self._window = window

    def _config(self) -> dict:
        if not study.CONFIG.is_file():
            raise RuntimeError("未找到 settings.json，请先完成 StudyInbox 配置。")
        return study.get(study.CONFIG)

    def _inbox_dir(self, cfg: dict | None = None) -> Path:
        c = cfg or self._config()
        p = Path(c["root"]) / "AI收件夹"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _notes_dir(self, cfg: dict | None = None) -> Path:
        c = cfg or self._config()
        p = Path(c["root"]) / "AI学习笔记"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _vault_name(self, cfg: dict) -> str:
        return Path(cfg["root"]).name

    def _vault_categories(self, cfg: dict) -> list[str]:
        cats = ["默认"]
        root = Path(cfg["root"])
        skip = {"AI收件夹", "AI学习笔记", "copilot", "templates", "attachments"}
        if root.is_dir():
            for p in sorted(root.iterdir()):
                if p.is_dir() and not p.name.startswith(".") and p.name not in skip:
                    cats.append(p.name)
        for extra in cfg.get("categories", []) or []:
            if extra and extra not in cats:
                cats.append(extra)
        return cats[:30]

    def _record_category(self, keys: list[str], category: str) -> None:
        cat = (category or "").strip()
        if not cat or cat == "默认":
            return
        cat_file = study.DB / "categories.json"
        mp = study.get(cat_file) if cat_file.is_file() else {}
        for k in keys:
            if k:
                mp[k] = cat
        study.put(cat_file, mp)

    def _anki_status(self, cfg: dict) -> dict:
        try:
            with socket.create_connection(("127.0.0.1", 8765), timeout=0.08):
                pass
            from urllib.request import ProxyHandler, Request, build_opener

            opener = build_opener(ProxyHandler({}))

            def quick_api(action, **params):
                body = json.dumps({"action": action, "params": params, "version": 6}).encode()
                req = Request(study.AC, body, {"Content-Type": "application/json"})
                with opener.open(req, timeout=2.0) as resp:
                    r = json.load(resp)
                if r.get("error"):
                    raise RuntimeError(str(r["error"]))
                return r.get("result")

            prof = quick_api("getActiveProfile")
            study_cards = len(quick_api("findNotes", query="tag:StudyInbox -tag:SI_Drill"))
            drill_cards = len(quick_api("findNotes", query="tag:SI_Drill"))
            return {
                "connected": True,
                "profile": prof,
                "profile_match": prof == cfg.get("profile"),
                "study_notes": study_cards,
                "drill_notes": drill_cards,
            }
        except Exception:
            return {
                "connected": False,
                "profile": cfg.get("profile", ""),
                "profile_match": False,
                "study_notes": 0,
                "drill_notes": 0,
            }

    def _scan_items(self, cfg: dict) -> tuple[list[dict], list[dict], dict]:
        inbox = self._inbox_dir(cfg)
        notes_root = self._notes_dir(cfg)
        vault_name = self._vault_name(cfg)
        root_path = Path(cfg["root"]).resolve()

        items = []
        if study.DB.is_dir():
            for directory in sorted(study.DB.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                if not directory.is_dir() or directory.name in ("practice", "voice-cache"):
                    continue
                parts = [study.get(f) for f in sorted(directory.glob("[0-9]*.json"))]
                has_draft = any(directory.glob("*.draft"))
                finished = (directory / "finished").exists()
                if not parts and not has_draft:
                    continue
                if parts:
                    last = parts[-1]
                    deck_parts = [p for p in last["deck"].split("::")[1:] if p]
                    dest = notes_root / Path(*deck_parts) if deck_parts else notes_root
                    md_files = sorted(dest.glob("*.md")) if dest.is_dir() else []
                    cv_files = sorted(dest.glob("*.canvas")) if dest.is_dir() else []
                    cards_total = sum(len(d.get("cards", [])) for d in parts)
                    cards_done = sum(len(d.get("done", [])) for d in parts)
                    all_synced = all(d.get("sync", False) for d in parts)
                    status = "done" if (finished and all_synced) else ("syncing" if finished else "processing")
                    src_url = last.get("source", "")
                    mode = last.get("mode", "文档")
                    if "youtu" in src_url:
                        kind = "youtube"
                    elif "bilibili" in src_url or "b23.tv" in src_url:
                        kind = "bilibili"
                    elif mode == "arXiv论文" or "arxiv.org" in src_url:
                        kind = "arxiv"
                    elif mode == "网页文章":
                        kind = "web"
                    elif mode and mode != "文档":
                        kind = "media"
                    else:
                        kind = _file_kind(Path(last.get("filename", "")).suffix)
                    cat = last.get("category") or (deck_parts[0] if len(deck_parts) >= 2 else "")
                    md_rel = str(md_files[0].relative_to(root_path)).replace("\\", "/") if md_files else ""
                    cv_rel = str(cv_files[0].relative_to(root_path)).replace("\\", "/") if cv_files else ""
                    items.append(
                        {
                            "id": directory.name,
                            "title": last.get("title") or last.get("filename", directory.name),
                            "filename": last.get("filename", ""),
                            "kind": kind,
                            "mode": mode,
                            "category": cat,
                            "status": status,
                            "end": last.get("end", 0),
                            "total": last.get("total", 0),
                            "cards_done": cards_done,
                            "cards_total": cards_total,
                            "range": last.get("range", ""),
                            "source_url": src_url,
                            "dest_dir": str(dest) if dest.is_dir() else "",
                            "md_rel": md_rel,
                            "cv_rel": cv_rel,
                            "vault": vault_name,
                            "mtime": int(directory.stat().st_mtime),
                        }
                    )
                else:
                    items.append(
                        {
                            "id": directory.name,
                            "title": "正在生成与复核中…",
                            "filename": directory.name[:12],
                            "kind": "processing",
                            "mode": "AI 处理中",
                            "category": "",
                            "status": "processing",
                            "end": 0,
                            "total": 0,
                            "cards_done": 0,
                            "cards_total": 0,
                            "range": "",
                            "source_url": "",
                            "dest_dir": "",
                            "md_rel": "",
                            "cv_rel": "",
                            "vault": vault_name,
                            "mtime": int(directory.stat().st_mtime),
                        }
                    )

        inbox_files = []
        if inbox.is_dir():
            for p in sorted(inbox.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
                if not p.is_file() or p.name.startswith(("~", ".")):
                    continue
                ext = p.suffix.lower()
                supported = ext in SUPPORTED_EXTS
                st = p.stat()
                state_label = "unsupported"
                if supported:
                    if ext in courses.LINKS:
                        raw_b = p.read_bytes()
                        raw_txt = raw_b.decode(
                            "utf-16" if raw_b.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig",
                            errors="replace",
                        )
                        entries = web_ingest.extract_all_links(raw_txt)
                        if not entries:
                            state_label = "empty_links"
                        else:
                            dirs = [
                                study.DB / study.stamp(("course:" if k in ("youtube", "bilibili") else k + ":") + u)
                                for k, u in entries
                            ]
                            if all((d / "finished").exists() for d in dirs):
                                state_label = "done"
                            elif any(d.is_dir() for d in dirs):
                                state_label = "processing"
                            else:
                                state_label = "queued"
                    else:
                        if st.st_size <= 50 * 1024 * 1024:
                            key = self._digest_cached(p, st)
                            state_label = "done" if (study.DB / key / "finished").exists() else (
                                "processing" if (study.DB / key).is_dir() else "queued"
                            )
                        else:
                            state_label = "queued"
                inbox_files.append(
                    {
                        "name": p.name,
                        "ext": ext,
                        "kind": _file_kind(ext),
                        "size": _fmt_size(st.st_size),
                        "supported": supported,
                        "status": state_label,
                        "path": str(p),
                        "mtime": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M"),
                    }
                )

        drill_list = []
        drill_total = 0
        drill_done = 0
        practice_root = study.DB / "practice"
        drill_notes_dir = notes_root / "错题强化"
        if practice_root.is_dir():
            for bf in sorted(practice_root.glob("*/batch.data"), key=lambda x: x.stat().st_mtime, reverse=True):
                d = study.get(bf)
                cards_n = len(d.get("cards", []))
                done_n = len(d.get("done", []))
                drill_total += cards_n
                drill_done += done_n
                md_path = drill_notes_dir / (bf.parent.name + ".md")
                md_rel = str(md_path.relative_to(root_path)).replace("\\", "/") if md_path.is_file() else ""
                drill_list.append(
                    {
                        "id": bf.parent.name,
                        "title": d.get("title", ""),
                        "original": d.get("original", ""),
                        "filename": d.get("filename", ""),
                        "range": d.get("range", ""),
                        "cards_done": done_n,
                        "cards_total": cards_n,
                        "md_rel": md_rel,
                        "vault": vault_name,
                    }
                )

        return items, inbox_files, {"total": drill_total, "done": drill_done, "items": drill_list}

    def get_state(self) -> dict:
        cfg = self._config()
        today_log = study.DB / (str(datetime.date.today()) + ".usage")
        used = study.get(today_log) if today_log.exists() else 0
        items, inbox_files, drills_info = self._scan_items(cfg)
        last_log = ""
        if WATCHER_LOG.is_file():
            lines = [
                ln.strip()
                for ln in WATCHER_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
                if ln.strip() and not ln.startswith("---")
            ]
            if lines:
                last_log = lines[-1]
        watcher_on = _is_watcher_running()
        live_prog = None
        prog_file = study.DB / "progress.json"
        if prog_file.is_file():
            try:
                lp = study.get(prog_file)
                now = time.time()
                if lp.get("active") and not watcher_on:
                    lp["active"] = False
                if lp.get("active") or (lp.get("stage") == "done" and now - float(lp.get("completed_at", 0)) < 15):
                    lp["server_now"] = now
                    live_prog = lp
            except Exception:
                pass
        safe_cfg = dict(cfg)
        if safe_cfg.get("api_key"):
            safe_cfg["has_api_key"] = True
        return {
            "ok": True,
            "config": safe_cfg,
            "theme": cfg.get("theme", "dark"),
            "providers": [{"id": p[0], "label": p[1]} for p in providers.PROVIDERS],
            "models": [{"id": m[0], "label": m[1]} for m in AGY_MODELS],
            "presets": STUDY_PRESETS,
            "categories": self._vault_categories(cfg),
            "tts_engines": [
                {"id": "edge", "label": "Edge 神经语音（自然真人 · 免 Key · 断网自动降级）"},
                {"id": "sapi", "label": "Windows 本地离线 SAPI（完全离线）"},
            ],
            "tts_voices": [{"id": v[0], "label": v[1]} for v in enrich.EDGE_VOICES],
            "watcher_running": watcher_on,
            "last_log": last_log,
            "live_progress": live_prog,
            "anki": self._anki_status(cfg),
            "usage": {"used": used, "limit": cfg.get("daily", 12)},
            "items": items,
            "inbox_files": inbox_files,
            "drills": drills_info,
            "inbox_dir": str(self._inbox_dir(cfg)),
            "notes_dir": str(self._notes_dir(cfg)),
        }

    def set_theme(self, theme: str) -> dict:
        theme = "dark" if theme == "dark" else "light"
        cfg = self._config()
        cfg["theme"] = theme
        study.put(study.CONFIG, cfg)
        _set_win_dark_titlebar(self._window, theme == "dark")
        return {"ok": True, "theme": theme}

    def pick_files(self, category: str = "") -> dict:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        file_types = (
            "StudyInbox 支持的资料 (*.pdf;*.pptx;*.docx;*.png;*.jpg;*.jpeg;*.webp;*.mp4;*.mkv;*.webm;*.mov;*.mp3;*.m4a;*.wav;*.srt;*.vtt;*.txt;*.links;*.url)",
            "所有文件 (*.*)",
        )
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=file_types,
        )
        if not result:
            return {"ok": True, "cancelled": True, "added": [], "skipped": [], "rejected": []}
        return self.import_paths(list(result), category=category)

    def import_paths(self, paths: list[str], category: str = "") -> dict:
        cfg = self._config()
        cat = category or cfg.get("active_category", "")
        inbox = self._inbox_dir(cfg)
        added = []
        skipped = []
        rejected = []

        existing_hashes = {}
        for p in inbox.iterdir():
            if p.is_file() and p.stat().st_size <= 80 * 1024 * 1024:
                try:
                    existing_hashes[self._digest_cached(p)] = p.name
                except OSError:
                    pass

        new_keys = []
        for raw in paths:
            if not raw:
                continue
            src = Path(raw)
            if src.is_dir():
                rejected.append({"name": src.name, "reason": "暂不支持直接拖入文件夹，请选中里面的文件"})
                continue
            if not src.is_file():
                rejected.append({"name": str(raw), "reason": "文件不存在"})
                continue
            ext = src.suffix.lower()
            if ext not in SUPPORTED_EXTS:
                rejected.append({"name": src.name, "reason": f"不支持的格式 ({ext or '无后缀'})"})
                continue
            if src.parent.resolve() == inbox.resolve():
                skipped.append({"name": src.name, "reason": "文件已在 AI收件夹中"})
                continue

            file_hash = None
            if src.stat().st_size <= 80 * 1024 * 1024:
                file_hash = study.digest(src)
                if file_hash in existing_hashes:
                    skipped.append({"name": src.name, "reason": f"收件夹已有相同文件（{existing_hashes[file_hash]}）"})
                    continue
                if (study.DB / file_hash / "finished").exists():
                    skipped.append({"name": src.name, "reason": "历史已处理完成，自动去重跳过"})
                    continue

            dest = inbox / src.name
            counter = 2
            while dest.exists():
                dest = inbox / f"{src.stem} ({counter}){src.suffix}"
                counter += 1

            tmp = inbox / (".~" + dest.name + ".part")
            shutil.copy2(src, tmp)
            tmp.replace(dest)
            if file_hash:
                existing_hashes[file_hash] = dest.name
                new_keys.append(file_hash)
            added.append({"name": dest.name, "size": _fmt_size(dest.stat().st_size), "kind": _file_kind(ext)})

        if new_keys and cat and cat != "默认":
            self._record_category(new_keys, cat)

        auto_started = False
        if added:
            if not _is_watcher_running():
                res = self.start_watcher()
                auto_started = bool(res.get("ok"))
            else:
                study.wake_watcher()

        return {
            "ok": True,
            "added": added,
            "skipped": skipped,
            "rejected": rejected,
            "auto_started": auto_started,
        }

    def parse_links(self, text: str) -> dict:
        entries = web_ingest.extract_all_links(text or "")
        labels = {"youtube": "YouTube", "bilibili": "B站", "arxiv": "arXiv论文", "web": "网页文章"}
        parsed = []
        for kind, u in entries:
            prefix = "course:" if kind in ("youtube", "bilibili") else (kind + ":")
            ident = study.stamp(prefix + u)
            done = (study.DB / ident / "finished").exists()
            parsed.append({"url": u, "kind": kind, "platform": labels.get(kind, kind), "done": done})
        return {"ok": True, "links": parsed, "bili_base": courses.bilibili_base(text or "")}

    def inspect_bilibili_parts(self, text: str) -> dict:
        try:
            info = courses.bilibili_part_count(text or "")
            return {"ok": True, **info}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def expand_bilibili_parts(self, text: str, start_p: int, end_p: int) -> dict:
        try:
            urls = courses.expand_bilibili_parts(text or "", int(start_p), int(end_p), max_parts=30)
            return {"ok": True, "urls": urls, "count": len(urls)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def submit_links(self, text: str, category: str = "") -> dict:
        cfg = self._config()
        cat = category or cfg.get("active_category", "")
        entries = web_ingest.extract_all_links(text or "")
        if not entries:
            return {"ok": False, "error": "未识别到有效的 B站、YouTube、arXiv 或公开网页文章链接。"}
        urls = [u for _, u in entries]
        has_video = any(k in ("youtube", "bilibili") for k, _ in entries)
        if has_video and not cfg.get("video", True):
            return {"ok": False, "error": "你当前在设置中关闭了「视频课程」开关，请先开启后再投放视频链接。"}

        if cat and cat != "默认":
            keys = [study.stamp(("course:" if k in ("youtube", "bilibili") else k + ":") + u) for k, u in entries]
            self._record_category(keys + urls, cat)

        inbox = self._inbox_dir(cfg)
        body = "\n".join(urls) + "\n"
        filename = inbox / ("课程-" + hashlib.sha256(body.encode()).hexdigest()[:16] + ".links")
        already = filename.exists()
        if not already:
            filename.write_text(body, encoding="utf-8")
        auto_started = False
        if not _is_watcher_running():
            res = self.start_watcher()
            auto_started = bool(res.get("ok"))
        else:
            study.wake_watcher()
        return {
            "ok": True,
            "count": len(urls),
            "urls": urls,
            "filename": filename.name,
            "already": already,
            "auto_started": auto_started,
        }

    def preview_tts(self, engine: str = "edge", voice: str = "en-US-JennyNeural", text: str = "") -> dict:
        try:
            sample = (text or "Study Inbox. Voltage equals current times resistance.").strip()
            p = enrich.speak(sample, study.DB / "voice-cache", engine=engine or "edge", voice=voice or "en-US-JennyNeural")
            if not p or not p.is_file():
                return {"ok": False, "error": "未能生成试听音频"}
            actual = "edge" if p.name.startswith("si_en_edge_") else "sapi"
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            return {"ok": True, "audio_uri": "data:audio/mpeg;base64," + b64, "actual_engine": actual, "filename": p.name}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def test_provider(self, patch: dict) -> dict:
        try:
            cfg = dict(self._config())
            for k in ("ai_provider", "ai_model", "api_base", "api_key", "ollama_url"):
                if k in patch:
                    cfg[k] = patch[k]
            msg = providers.check_account(cfg, agy_resolver=study.agy)
            return {"ok": True, "message": msg}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def save_settings(self, patch: dict, restart_if_running: bool = True) -> dict:
        cfg = self._config()
        if "daily" in patch:
            daily = int(patch["daily"])
            if daily < 0:
                return {"ok": False, "error": "每日请求上限不能为负数"}
            cfg["daily"] = daily
        for s_key in ("ai_provider", "ai_model", "api_base", "api_key", "ollama_url", "persona", "card_lang", "card_type", "tts_engine", "tts_voice", "active_category"):
            if s_key in patch:
                cfg[s_key] = str(patch[s_key]).strip()
        if "theme" in patch and patch["theme"] in ("dark", "light"):
            cfg["theme"] = patch["theme"]
            _set_win_dark_titlebar(self._window, cfg["theme"] == "dark")
        for b_key in ("speech", "speech_english_only", "practice", "video", "cloud", "toast", "minimize_to_tray"):
            if b_key in patch:
                cfg[b_key] = bool(patch[b_key])
        study.put(study.CONFIG, cfg)
        restarted = False
        if restart_if_running and _is_watcher_running():
            self.stop_watcher()
            time.sleep(0.5)
            restarted = bool(self.start_watcher().get("ok"))
        return {"ok": True, "config": cfg, "restarted": restarted}

    def start_watcher(self) -> dict:
        if _is_watcher_running():
            return {"ok": True, "already": True}
        study.DB.mkdir(parents=True, exist_ok=True)
        pyw = HOME / ".venv" / "Scripts" / "pythonw.exe"
        py = pyw if pyw.is_file() else Path(sys.executable)
        with WATCHER_LOG.open("a", encoding="utf-8") as log_fp:
            log_fp.write(f"\n--- [{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] StudyInbox 后台启动 ---\n")
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        subprocess.Popen(
            [str(py), "-X", "utf8", "-u", str(HOME / "study.py")],
            cwd=str(HOME),
            env=_runtime_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )
        for _ in range(20):
            time.sleep(0.2)
            if _is_watcher_running():
                return {"ok": True, "already": False}
        return {"ok": False, "error": "后台进程未能在 4 秒内就绪，请查看运行日志。"}

    def stop_watcher(self) -> dict:
        pids = _find_watcher_pids()
        if not pids:
            return {"ok": True, "stopped": 0}
        for pid in pids:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        time.sleep(0.4)
        return {"ok": True, "stopped": len(pids)}

    def restart_watcher(self) -> dict:
        self.stop_watcher()
        time.sleep(0.5)
        return self.start_watcher()

    def start_anki(self) -> dict:
        exe = _find_anki_exe()
        if not exe:
            return {"ok": False, "error": "未在常见安装目录找到 Anki.exe，请手动打开桌面 Anki。"}
        subprocess.Popen(["explorer.exe", str(exe)])
        return {"ok": True, "path": str(exe)}

    def sync_anki(self) -> dict:
        try:
            cfg = self._config()
            study.check(cfg)
            study.api("sync")
            return {"ok": True, "message": "已成功向 AnkiWeb 发起同步"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def scan_drills_now(self) -> dict:
        try:
            cfg = self._config()
            if not cfg.get("practice", True):
                return {"ok": False, "error": "错题强化开关已关闭，请先在「设置」中开启。"}
            res = drills.refresh(study, cfg) or {}
            study.dashboard(cfg)
            det = res.get("detected", 0)
            gen = res.get("generated", 0)
            if gen > 0:
                msg = f"扫描完成：捕获 {det} 条重来记录，已新生成 {gen} 张强化练习卡并同步！"
            elif det > 0:
                msg = f"扫描完成：近 7 天有 {det} 条重来记录，均已在 7 天冷却期内处理过。"
            else:
                msg = "扫描完成：近 7 天暂无新的 StudyInbox「重来」错题记录。"
            return {"ok": True, "message": msg, **res}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_weak_stats(self) -> dict:
        """Aggregate 30-day Again (ease=1) review counts across StudyInbox cards."""
        try:
            with socket.create_connection(("127.0.0.1", 8765), timeout=0.08):
                pass
            ids = study.api("findCards", query="tag:StudyInbox -tag:SI_Drill -is:suspended rated:30:1")
            if not ids:
                return {"ok": True, "connected": True, "total_again": 0, "weak_cards": 0, "by_deck": [], "top_cards": []}
            now = int(time.time() * 1000)
            cutoff = now - 30 * 86400000
            cards_info = study.api("cardsInfo", cards=ids[:200])
            reviews = study.api("getReviewsOfCards", cards=ids[:200])
            by_deck = {}
            top_cards = []
            total_again = 0
            for ci in cards_info:
                cid = ci["cardId"]
                revs = reviews.get(str(cid), reviews.get(cid, []))
                cnt = sum(1 for r in revs if int(r.get("ease", 0)) == 1 and int(r.get("id", 0)) >= cutoff)
                if cnt <= 0:
                    continue
                total_again += cnt
                deck = ci.get("deckName", "AI学习").replace("AI学习::", "")
                by_deck[deck] = by_deck.get(deck, 0) + cnt
                q_raw = next(iter(ci.get("fields", {}).values()), {}).get("value", "")
                q_clean = re.sub(r"\[sound:[^\]]+\]|<[^>]+>", " ", q_raw)
                q_clean = " ".join(q_clean.split())[:100]
                top_cards.append({"question": q_clean, "deck": deck, "again_count": cnt})
            deck_list = [{"deck": k, "count": v} for k, v in sorted(by_deck.items(), key=lambda x: x[1], reverse=True)[:8]]
            top_cards.sort(key=lambda x: x["again_count"], reverse=True)
            return {
                "ok": True,
                "connected": True,
                "total_again": total_again,
                "weak_cards": len(top_cards),
                "by_deck": deck_list,
                "top_cards": top_cards[:6],
            }
        except Exception:
            return {"ok": True, "connected": False, "total_again": 0, "weak_cards": 0, "by_deck": [], "top_cards": []}

    def get_item_cards(self, item_id: str) -> dict:
        if not item_id or "/" in item_id or "\\" in item_id or ".." in item_id:
            return {"ok": False, "error": "无效的项目标识"}
        sdir = study.DB / item_id
        if not sdir.is_dir() or not self._safe_within(sdir, study.DB):
            return {"ok": False, "error": "找不到项目缓存"}
        cards = []
        title = ""
        for bf in sorted(sdir.glob("[0-9]*.json")):
            d = study.get(bf)
            title = title or d.get("title", "")
            done_set = set(d.get("done", []))
            for idx, cd in enumerate(d.get("cards", [])):
                cards.append(
                    {
                        "batch": bf.name,
                        "index": idx,
                        "page": cd.get("page", 1),
                        "location": study.location(d, cd.get("page", 1)),
                        "question": cd.get("question", ""),
                        "answer": cd.get("answer", ""),
                        "reason": cd.get("reason", ""),
                        "spoken_question": cd.get("spoken_question", ""),
                        "spoken_answer": cd.get("spoken_answer", ""),
                        "synced": idx in done_set,
                        "tag": study.tag_for(bf, cd),
                    }
                )
        return {"ok": True, "item_id": item_id, "title": title, "cards": cards}

    def delete_single_card(self, item_id: str, batch_name: str, card_index: int) -> dict:
        cfg = self._config()
        if not item_id or not batch_name or ".." in item_id or ".." in batch_name:
            return {"ok": False, "error": "参数无效"}
        bf = study.DB / item_id / batch_name
        if not bf.is_file() or not self._safe_within(bf, study.DB):
            return {"ok": False, "error": "找不到对应批次文件"}
        try:
            study.check(cfg)
        except Exception as e:
            return {"ok": False, "error": f"请先打开 Anki（用户 {cfg.get('profile')}）以同步删除单卡：{e}"}

        d = study.get(bf)
        cards = d.get("cards", [])
        idx = int(card_index)
        if idx < 0 or idx >= len(cards):
            return {"ok": False, "error": "卡片索引越界"}
        cd = cards[idx]
        tag = study.tag_for(bf, cd)
        nids = study.api("findNotes", query=f"tag:{tag}")
        if nids:
            study.api("deleteNotes", notes=nids)
        synced = False
        try:
            study.check(cfg)
            study.api("sync")
            synced = True
        except Exception:
            pass
        cards.pop(idx)
        new_done = []
        for j in d.get("done", []):
            if j < idx:
                new_done.append(j)
            elif j > idx:
                new_done.append(j - 1)
        d["cards"] = cards
        d["done"] = new_done
        study.put(bf, d)
        try:
            study.dashboard(cfg)
        except Exception:
            pass
        return {"ok": True, "deleted_anki": len(nids), "ankiweb_synced": synced, "remaining": len(cards)}

    def check_agy_usage(self, force: bool = False) -> dict:
        cfg = self._config()
        if (cfg.get("ai_provider") or "agy").lower() != "agy":
            return self.test_provider({})
        now = time.time()
        if not force and self._agy_cache["text"] and now - self._agy_cache["ts"] < 60:
            return {"ok": True, "lines": self._agy_cache["text"]}
        try:
            r = subprocess.run(
                [study.agy(), "usage"],
                capture_output=True,
                timeout=25,
                stdin=subprocess.DEVNULL,
                env=_runtime_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            out = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
            lines = [ln.strip() for ln in out.splitlines() if "Limit" in ln or "Gemini" in ln or "%" in ln]
            text = "\n".join(lines) if lines else out[:500]
            self._agy_cache = {"text": text, "ts": now}
            return {"ok": True, "lines": text}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def get_logs(self) -> dict:
        watcher_text = ""
        if WATCHER_LOG.is_file():
            raw = WATCHER_LOG.read_text(encoding="utf-8", errors="replace")
            watcher_text = "\n".join(raw.splitlines()[-150:])
        ai_err = ""
        err_file = study.DB / "last_ai_error.log"
        if err_file.is_file():
            ai_err = err_file.read_text(encoding="utf-8", errors="replace")[-3000:]
        return {"ok": True, "watcher_log": watcher_text, "ai_error": ai_err}

    def clear_logs(self) -> dict:
        try:
            if WATCHER_LOG.is_file():
                WATCHER_LOG.write_text("", encoding="utf-8")
            (study.DB / "last_ai_error.log").unlink(missing_ok=True)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_folder(self, which: str) -> dict:
        cfg = self._config()
        if which == "inbox":
            target = self._inbox_dir(cfg)
        elif which == "notes":
            target = self._notes_dir(cfg)
        elif which == "app":
            target = HOME
        else:
            target = Path(which)
        if not target.exists():
            return {"ok": False, "error": "目录不存在"}
        os.startfile(str(target))
        return {"ok": True}

    def open_in_obsidian(self, rel_path: str) -> dict:
        cfg = self._config()
        vault = self._vault_name(cfg)
        uri = f"obsidian://open?vault={quote(vault)}&file={quote(rel_path)}"
        os.startfile(uri)
        return {"ok": True, "uri": uri}

    def open_url(self, url: str) -> dict:
        if url.startswith(("http://", "https://")):
            os.startfile(url)
            return {"ok": True}
        return {"ok": False, "error": "无效链接"}

    def _safe_within(self, child: Path, parent: Path) -> bool:
        try:
            child.resolve().relative_to(parent.resolve())
            return child.resolve() != parent.resolve()
        except ValueError:
            return False

    def _remove_inbox_source(self, cfg: dict, item_id: str, filename: str, source_url: str) -> list[str]:
        inbox = self._inbox_dir(cfg)
        removed = []
        if not inbox.is_dir():
            return removed
        if source_url:
            _, canon = web_ingest.classify_url(source_url)
            canon = canon or source_url
            for p in list(inbox.iterdir()):
                if not p.is_file() or p.suffix.lower() not in courses.LINKS:
                    continue
                raw_txt = p.read_bytes().decode(
                    "utf-16" if p.read_bytes().startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig",
                    errors="replace",
                )
                urls = [u for _, u in web_ingest.extract_all_links(raw_txt)]
                if canon not in urls:
                    continue
                remain = [u for u in urls if u != canon]
                if remain:
                    p.write_text("\n".join(remain) + "\n", encoding="utf-8")
                    removed.append(f"已从 {p.name} 移除链接")
                else:
                    p.unlink(missing_ok=True)
                    removed.append(p.name)
            return removed

        for p in list(inbox.iterdir()):
            if not p.is_file() or p.name.startswith(("~", ".")):
                continue
            matched = False
            try:
                if p.stat().st_size <= 80 * 1024 * 1024:
                    matched = study.digest(p) == item_id
                else:
                    matched = p.name == filename
            except OSError:
                continue
            if matched:
                p.unlink(missing_ok=True)
                removed.append(p.name)
        return removed

    def _delete_item_core(self, cfg: dict, item_id: str, do_sync: bool = True, do_dashboard: bool = True) -> dict:
        if not item_id or "/" in item_id or "\\" in item_id or ".." in item_id:
            return {"ok": False, "error": "无效的项目标识"}
        state_dir = study.DB / item_id
        if not state_dir.is_dir() or not self._safe_within(state_dir, study.DB):
            return {"ok": False, "error": "找不到该项目的本地记录"}

        decks_to_delete = set()
        note_tags = set()
        note_rel_paths = set()
        leaf_names = set()
        filename = ""
        source_url = ""
        for idx_file in sorted(state_dir.glob("[0-9]*.json")):
            d = study.get(idx_file)
            filename = d.get("filename") or filename
            source_url = d.get("source") or source_url
            deck = d.get("deck", "")
            if deck.startswith("AI学习::"):
                decks_to_delete.add(deck)
                parts = [p for p in deck.split("::")[1:] if p]
                if parts:
                    note_rel_paths.add(Path(*parts))
                    leaf = parts[-1]
                    leaf_names.add(leaf)
                    decks_to_delete.add("AI错题强化::" + leaf)
            for cd in d.get("cards", []):
                note_tags.add(study.tag_for(idx_file, cd))

        practice_root = study.DB / "practice"
        linked_practice_dirs = []
        if practice_root.is_dir():
            for bf in practice_root.glob("*/batch.data"):
                try:
                    bd = study.get(bf)
                except Exception:
                    continue
                bdeck = bd.get("deck", "")
                if bd.get("base_tag") in note_tags or any(bdeck == "AI错题强化::" + lf for lf in leaf_names):
                    linked_practice_dirs.append((bf.parent, bd))
                    if bdeck.startswith("AI错题强化::"):
                        decks_to_delete.add(bdeck)
                    for cd in bd.get("cards", []):
                        note_tags.add(study.tag_for(bf, cd))

        removed_inbox = self._remove_inbox_source(cfg, item_id, filename, source_url)

        existing_decks = set(study.api("deckNames"))
        safe_decks = sorted(dk for dk in decks_to_delete if dk in existing_decks and dk.startswith(("AI学习::", "AI错题强化::")))
        deleted_notes = 0
        if note_tags:
            nids = set()
            for tg in note_tags:
                for nid in study.api("findNotes", query=f"tag:{tg}"):
                    nids.add(nid)
            if nids:
                study.api("deleteNotes", notes=sorted(nids))
                deleted_notes = len(nids)
        if safe_decks:
            study.api("deleteDecks", decks=safe_decks, cardsToo=True)

        ankiweb_synced = False
        sync_error = ""
        if do_sync:
            try:
                study.check(cfg)
                study.api("sync")
                ankiweb_synced = True
            except Exception as e:
                sync_error = str(e)

        notes_root = self._notes_dir(cfg)
        removed_obsidian = []
        for rel in note_rel_paths:
            dest = notes_root / rel
            if dest.is_dir() and self._safe_within(dest, notes_root):
                shutil.rmtree(dest, ignore_errors=True)
                removed_obsidian.append(str(rel).replace("\\", "/"))
        drill_notes_dir = notes_root / "错题强化"
        for pdir, _ in linked_practice_dirs:
            md = drill_notes_dir / (pdir.name + ".md")
            if md.is_file() and self._safe_within(md, notes_root):
                md.unlink(missing_ok=True)
                removed_obsidian.append("错题强化/" + md.name)

        shutil.rmtree(state_dir, ignore_errors=True)
        for pdir, _ in linked_practice_dirs:
            if pdir.is_dir() and self._safe_within(pdir, study.DB):
                shutil.rmtree(pdir, ignore_errors=True)
        if do_dashboard:
            try:
                study.dashboard(cfg)
            except Exception:
                pass

        return {
            "ok": True,
            "deleted_decks": safe_decks,
            "deleted_notes": deleted_notes,
            "ankiweb_synced": ankiweb_synced,
            "sync_error": sync_error,
            "removed_obsidian": removed_obsidian,
            "removed_inbox": removed_inbox,
        }

    def delete_item(self, item_id: str) -> dict:
        cfg = self._config()
        try:
            study.check(cfg)
        except Exception as e:
            return {"ok": False, "error": f"请先打开电脑 Anki 并保持用户 {cfg.get('profile')} 在线，才能同步删除 AnkiWeb：{e}"}
        return self._delete_item_core(cfg, item_id, do_sync=True, do_dashboard=True)

    def delete_items(self, item_ids: list[str]) -> dict:
        cfg = self._config()
        ids = [i for i in dict.fromkeys(item_ids or []) if i]
        if not ids:
            return {"ok": False, "error": "请先勾选要删除的项目"}
        try:
            study.check(cfg)
        except Exception as e:
            return {"ok": False, "error": f"请先打开电脑 Anki 并保持用户 {cfg.get('profile')} 在线，才能同步删除 AnkiWeb：{e}"}

        deleted_count = 0
        deleted_notes = 0
        deleted_decks = []
        removed_obsidian = []
        removed_inbox = []
        errors = []
        for item_id in ids:
            r = self._delete_item_core(cfg, item_id, do_sync=False, do_dashboard=False)
            if r.get("ok"):
                deleted_count += 1
                deleted_notes += r.get("deleted_notes", 0)
                deleted_decks.extend(r.get("deleted_decks", []))
                removed_obsidian.extend(r.get("removed_obsidian", []))
                removed_inbox.extend(r.get("removed_inbox", []))
            else:
                errors.append(f"{item_id[:8]}: {r.get('error', '删除失败')}")

        ankiweb_synced = False
        sync_error = ""
        if deleted_count > 0:
            try:
                study.check(cfg)
                study.api("sync")
                ankiweb_synced = True
            except Exception as e:
                sync_error = str(e)
            try:
                study.dashboard(cfg)
            except Exception:
                pass

        return {
            "ok": deleted_count > 0,
            "deleted_count": deleted_count,
            "deleted_notes": deleted_notes,
            "deleted_decks": deleted_decks,
            "removed_obsidian": removed_obsidian,
            "removed_inbox": removed_inbox,
            "ankiweb_synced": ankiweb_synced,
            "sync_error": sync_error,
            "errors": errors,
            "error": "; ".join(errors) if (deleted_count == 0 and errors) else "",
        }

    def _delete_drill_core(self, cfg: dict, drill_id: str, do_sync: bool = True, do_dashboard: bool = True) -> dict:
        if not drill_id or "/" in drill_id or "\\" in drill_id or ".." in drill_id:
            return {"ok": False, "error": "无效的错题标识"}
        practice_root = study.DB / "practice"
        pdir = practice_root / drill_id
        bf = pdir / "batch.data"
        if not bf.is_file() or not self._safe_within(pdir, practice_root):
            return {"ok": False, "error": "找不到该错题强化记录"}

        bd = study.get(bf)
        nids = set()
        for cd in bd.get("cards", []):
            tg = study.tag_for(bf, cd)
            for nid in study.api("findNotes", query=f"tag:{tg}"):
                nids.add(nid)
        if nids:
            study.api("deleteNotes", notes=sorted(nids))

        bdeck = bd.get("deck", "")
        if bdeck.startswith("AI错题强化::") and bdeck in set(study.api("deckNames")):
            if not study.api("findCards", query=f'deck:"{bdeck}"'):
                study.api("deleteDecks", decks=[bdeck], cardsToo=True)

        ankiweb_synced = False
        sync_error = ""
        if do_sync:
            try:
                study.check(cfg)
                study.api("sync")
                ankiweb_synced = True
            except Exception as e:
                sync_error = str(e)

        notes_root = self._notes_dir(cfg)
        md = notes_root / "错题强化" / (drill_id + ".md")
        if md.is_file() and self._safe_within(md, notes_root):
            md.unlink(missing_ok=True)

        shutil.rmtree(pdir, ignore_errors=True)
        if do_dashboard:
            try:
                study.dashboard(cfg)
            except Exception:
                pass

        return {"ok": True, "deleted_notes": len(nids), "ankiweb_synced": ankiweb_synced, "sync_error": sync_error}

    def delete_drill(self, drill_id: str) -> dict:
        cfg = self._config()
        try:
            study.check(cfg)
        except Exception as e:
            return {"ok": False, "error": f"请先打开电脑 Anki 并保持用户 {cfg.get('profile')} 在线，才能同步删除 AnkiWeb：{e}"}
        return self._delete_drill_core(cfg, drill_id, do_sync=True, do_dashboard=True)

    def delete_drills(self, drill_ids: list[str]) -> dict:
        cfg = self._config()
        ids = [i for i in dict.fromkeys(drill_ids or []) if i]
        if not ids:
            return {"ok": False, "error": "请先勾选要删除的错题强化记录"}
        try:
            study.check(cfg)
        except Exception as e:
            return {"ok": False, "error": f"请先打开电脑 Anki 并保持用户 {cfg.get('profile')} 在线，才能同步删除 AnkiWeb：{e}"}

        deleted_count = 0
        deleted_notes = 0
        errors = []
        for did in ids:
            r = self._delete_drill_core(cfg, did, do_sync=False, do_dashboard=False)
            if r.get("ok"):
                deleted_count += 1
                deleted_notes += r.get("deleted_notes", 0)
            else:
                errors.append(f"{did}: {r.get('error', '删除失败')}")

        ankiweb_synced = False
        sync_error = ""
        if deleted_count > 0:
            try:
                study.check(cfg)
                study.api("sync")
                ankiweb_synced = True
            except Exception as e:
                sync_error = str(e)
            try:
                study.dashboard(cfg)
            except Exception:
                pass

        return {
            "ok": deleted_count > 0,
            "deleted_count": deleted_count,
            "deleted_notes": deleted_notes,
            "ankiweb_synced": ankiweb_synced,
            "sync_error": sync_error,
            "errors": errors,
            "error": "; ".join(errors) if (deleted_count == 0 and errors) else "",
        }

    def delete_inbox_file(self, filename: str) -> dict:
        cfg = self._config()
        if not filename or "/" in filename or "\\" in filename or ".." in filename:
            return {"ok": False, "error": "无效的文件名"}
        inbox = self._inbox_dir(cfg)
        target = inbox / filename
        if not target.is_file() or not self._safe_within(target, inbox):
            return {"ok": False, "error": "收件夹中找不到该文件"}
        target.unlink(missing_ok=True)
        return {"ok": True, "filename": filename}

    def delete_inbox_files(self, filenames: list[str]) -> dict:
        names = [n for n in dict.fromkeys(filenames or []) if n]
        if not names:
            return {"ok": False, "error": "请先勾选要移除的文件"}
        removed = []
        errors = []
        for name in names:
            r = self.delete_inbox_file(name)
            if r.get("ok"):
                removed.append(name)
            else:
                errors.append(f"{name}: {r.get('error', '移除失败')}")
        return {
            "ok": len(removed) > 0,
            "removed_count": len(removed),
            "removed": removed,
            "errors": errors,
            "error": "; ".join(errors) if (not removed and errors) else "",
        }


def _bind_drag_drop(window, api: Api):
    def on_drag_over(e):
        pass

    def on_drop(e):
        files = (e or {}).get("dataTransfer", {}).get("files", []) or []
        paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
        if not paths:
            window.evaluate_js("window.__onNativeDropCancel && window.__onNativeDropCancel()")
            return
        cat = ""
        try:
            cat = window.evaluate_js("document.getElementById('feedCategory')?.value || ''") or ""
        except Exception:
            pass
        res = api.import_paths(paths, category=cat)
        payload = json.dumps(res, ensure_ascii=False)
        window.evaluate_js(f"window.__onNativeDropResult && window.__onNativeDropResult({payload})")

    window.dom.document.events.dragenter += DOMEventHandler(on_drag_over, prevent_default=True, stop_propagation=True)
    window.dom.document.events.dragover += DOMEventHandler(on_drag_over, prevent_default=True, stop_propagation=True)
    window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True, stop_propagation=True)


def main():
    os.environ["PYTHONUTF8"] = "1"
    if not notify.acquire_single_instance("StudyInbox 工作台"):
        return

    api = Api()
    theme = "dark"
    try:
        theme = study.get(study.CONFIG).get("theme", "dark")
    except Exception:
        pass
    bg = "#0c1217" if theme == "dark" else "#f5f7f9"

    window = webview.create_window(
        title="StudyInbox 工作台 · AI 学习收件夹",
        url=str(UI_FILE),
        js_api=api,
        width=1180,
        height=780,
        min_size=(920, 640),
        background_color=bg,
        text_select=True,
    )
    api._set_window(window)

    def show_window():
        try:
            window.show()
            notify._focus_existing_window("StudyInbox 工作台")
        except Exception:
            pass

    def quit_app():
        api._quitting = True
        try:
            window.destroy()
        except Exception:
            pass

    tray = notify.TrayController(
        on_show=show_window,
        on_scan_drills=lambda: threading.Thread(target=api.scan_drills_now, daemon=True).start(),
        on_open_inbox=lambda: api.open_folder("inbox"),
        on_quit=quit_app,
    )
    tray_ready = tray.start()

    def on_closing():
        if api._quitting or not tray_ready:
            tray.stop()
            return True
        try:
            if api._config().get("minimize_to_tray", False):
                window.hide()
                notify.trim_process_memory()
                notify.send_toast("StudyInbox 已最小化到托盘", "右键右下角托盘图标可随时恢复或退出。")
                return False
        except Exception:
            pass
        tray.stop()
        return True

    def on_loaded():
        _set_win_dark_titlebar(window, theme == "dark")
        _bind_drag_drop(window, api)
        notify.trim_process_memory()

    window.events.closing += on_closing
    window.events.loaded += on_loaded
    webview.start(debug=False, http_server=True)
    tray.stop()


if __name__ == "__main__":
    main()

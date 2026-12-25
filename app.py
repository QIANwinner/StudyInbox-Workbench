"""StudyInbox 2.0 Desktop Workbench (pywebview + Antigravity Gemini)."""
import base64
import ctypes
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

import webview
from webview.dom import DOMEventHandler

import courses
import enrich
import study

HOME = Path(__file__).resolve().parent
UI_FILE = HOME / "ui" / "index.html"
WATCHER_LOG = study.DB / "watcher.log"

DOC_EXTS = {".pdf", ".pptx", ".docx"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED_EXTS = study.EXT

MODELS = [
    ("gemini-4-neon-medium", "Gemini Neon (Medium) · 推荐均衡"),
    ("gemini-4-neon-high", "Gemini Neon (High) · 深度解析"),
    ("gemini-4-neon-low", "Gemini Neon (Low) · 快速轻量"),
    ("gemini-4-carbon-medium", "Gemini Carbon (Medium)"),
    ("gemini-4-carbon-high", "Gemini Carbon (High)"),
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
    """Toggle Windows 10/11 native immersive dark title bar cleanly."""
    if os.name != "nt" or window is None:
        return
    try:
        native = getattr(window, "native", None)
        if native is None:
            return
        handle = int(native.Handle.ToInt64())
        val = ctypes.c_int(1 if dark else 0)
        dwmapi = ctypes.windll.dwmapi
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 20H1+ / Win11), 19 = older Win10 fallback
        if dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(val), ctypes.sizeof(val)) != 0:
            dwmapi.DwmSetWindowAttribute(handle, 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def _is_watcher_running() -> bool:
    lock_path = study.DB / "watch.lock"
    if not lock_path.exists():
        return False
    if os.name != "nt":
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
    """Exposed to pywebview JS. IMPORTANT: keep all internal attributes prefixed with '_'."""

    def __init__(self):
        self._window = None
        self._lock = threading.Lock()
        self._agy_cache = {"text": "", "ts": 0.0}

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

    def _anki_status(self, cfg: dict) -> dict:
        try:
            import socket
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
                    deck_leaf = last["deck"].split("::")[-1]
                    dest = notes_root / deck_leaf
                    md_files = sorted(dest.glob("*.md")) if dest.is_dir() else []
                    cv_files = sorted(dest.glob("*.canvas")) if dest.is_dir() else []
                    cards_total = sum(len(d.get("cards", [])) for d in parts)
                    cards_done = sum(len(d.get("done", [])) for d in parts)
                    all_synced = all(d.get("sync", False) for d in parts)
                    status = "done" if (finished and all_synced) else ("syncing" if finished else "processing")
                    src_url = last.get("source", "")
                    if "youtu" in src_url:
                        kind = "youtube"
                    elif "bilibili" in src_url or "b23.tv" in src_url:
                        kind = "bilibili"
                    elif last.get("mode"):
                        kind = "media"
                    else:
                        kind = _file_kind(Path(last.get("filename", "")).suffix)
                    md_rel = str(md_files[0].relative_to(root_path)).replace("\\", "/") if md_files else ""
                    cv_rel = str(cv_files[0].relative_to(root_path)).replace("\\", "/") if cv_files else ""
                    items.append(
                        {
                            "id": directory.name,
                            "title": last.get("title") or last.get("filename", directory.name),
                            "filename": last.get("filename", ""),
                            "kind": kind,
                            "mode": last.get("mode", "文档"),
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
                        urls = courses.urls(p)
                        if not urls:
                            state_label = "empty_links"
                        else:
                            dirs = [study.DB / study.stamp("course:" + u) for u in urls]
                            if all((d / "finished").exists() for d in dirs):
                                state_label = "done"
                            elif any(d.is_dir() for d in dirs):
                                state_label = "processing"
                            else:
                                state_label = "queued"
                    else:
                        if st.st_size <= 50 * 1024 * 1024:
                            key = study.digest(p)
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
        items, inbox_files, drills = self._scan_items(cfg)
        last_log = ""
        if WATCHER_LOG.is_file():
            lines = [ln.strip() for ln in WATCHER_LOG.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip() and not ln.startswith("---")]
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
        return {
            "ok": True,
            "config": cfg,
            "theme": cfg.get("theme", "dark"),
            "models": [{"id": m[0], "label": m[1]} for m in MODELS],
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
            "drills": drills,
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

    def pick_files(self) -> dict:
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
        return self.import_paths(list(result))

    def import_paths(self, paths: list[str]) -> dict:
        cfg = self._config()
        inbox = self._inbox_dir(cfg)
        added = []
        skipped = []
        rejected = []

        existing_hashes = {}
        for p in inbox.iterdir():
            if p.is_file() and p.stat().st_size <= 80 * 1024 * 1024:
                try:
                    existing_hashes[study.digest(p)] = p.name
                except OSError:
                    pass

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
            added.append({"name": dest.name, "size": _fmt_size(dest.stat().st_size), "kind": _file_kind(ext)})

        auto_started = False
        if added and not _is_watcher_running():
            res = self.start_watcher()
            auto_started = bool(res.get("ok"))

        return {
            "ok": True,
            "added": added,
            "skipped": skipped,
            "rejected": rejected,
            "auto_started": auto_started,
        }

    def parse_links(self, text: str) -> dict:
        urls = courses.links_in(text or "")
        parsed = []
        for u in urls:
            platform = "YouTube" if "youtu" in u else "B站"
            ident = study.stamp("course:" + u)
            done = (study.DB / ident / "finished").exists()
            parsed.append({"url": u, "platform": platform, "done": done})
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

    def preview_tts(self, engine: str = "edge", voice: str = "en-US-JennyNeural") -> dict:
        try:
            sample = "Study Inbox. Voltage equals current times resistance."
            p = enrich.speak(sample, study.DB / "voice-cache", engine=engine or "edge", voice=voice or "en-US-JennyNeural")
            if not p or not p.is_file():
                return {"ok": False, "error": "未能生成试听音频"}
            actual = "edge" if p.name.startswith("si_en_edge_") else "sapi"
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            return {"ok": True, "audio_uri": "data:audio/mpeg;base64," + b64, "actual_engine": actual, "filename": p.name}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def submit_links(self, text: str) -> dict:
        cfg = self._config()
        if not cfg.get("video", True):
            return {"ok": False, "error": "你当前在设置中关闭了「视频课程」开关，请先开启后再投放。"}
        urls = courses.links_in(text or "")
        if not urls:
            return {"ok": False, "error": "未识别到有效的 B站或 YouTube 单条视频链接。"}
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
        return {
            "ok": True,
            "count": len(urls),
            "urls": urls,
            "filename": filename.name,
            "already": already,
            "auto_started": auto_started,
        }

    def save_settings(self, patch: dict, restart_if_running: bool = True) -> dict:
        cfg = self._config()
        if "daily" in patch:
            daily = int(patch["daily"])
            if daily < 0:
                return {"ok": False, "error": "每日请求上限不能为负数"}
            cfg["daily"] = daily
        if "ai_model" in patch and str(patch["ai_model"]).strip():
            cfg["ai_model"] = str(patch["ai_model"]).strip()
        if "tts_engine" in patch and patch["tts_engine"] in ("edge", "sapi"):
            cfg["tts_engine"] = patch["tts_engine"]
        if "tts_voice" in patch and str(patch["tts_voice"]).strip():
            cfg["tts_voice"] = str(patch["tts_voice"]).strip()
        if "theme" in patch and patch["theme"] in ("dark", "light"):
            cfg["theme"] = patch["theme"]
            _set_win_dark_titlebar(self._window, cfg["theme"] == "dark")
        for key in ("speech", "speech_english_only", "practice", "video", "cloud"):
            if key in patch:
                cfg[key] = bool(patch[key])
        study.put(study.CONFIG, cfg)
        restarted = False
        if restart_if_running and _is_watcher_running():
            self.stop_watcher()
            time.sleep(0.6)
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
        exe = Path(r"C:\Program Files\Anki\Anki.exe")
        if not exe.is_file():
            return {"ok": False, "error": "未在默认路径找到 Anki.exe"}
        subprocess.Popen(["explorer.exe", str(exe)])
        return {"ok": True}

    def sync_anki(self) -> dict:
        try:
            cfg = self._config()
            study.check(cfg)
            study.api("sync")
            return {"ok": True, "message": "已成功向 AnkiWeb 发起同步"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def check_agy_usage(self, force: bool = False) -> dict:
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
            watcher_text = "\n".join(raw.splitlines()[-120:])
        ai_err = ""
        err_file = study.DB / "last_ai_error.log"
        if err_file.is_file():
            ai_err = err_file.read_text(encoding="utf-8", errors="replace")[-3000:]
        return {"ok": True, "watcher_log": watcher_text, "ai_error": ai_err}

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
        """Remove the matching source file or URL line from AI收件夹 first so watcher won't re-process it."""
        inbox = self._inbox_dir(cfg)
        removed = []
        if not inbox.is_dir():
            return removed
        if source_url:
            canon = courses.canonical(source_url) or source_url
            for p in list(inbox.iterdir()):
                if not p.is_file() or p.suffix.lower() not in courses.LINKS:
                    continue
                urls = courses.urls(p)
                if canon not in urls:
                    continue
                remain = [u for u in urls if u != canon]
                if remain:
                    p.write_text("\n".join(remain) + "\n", encoding="utf-8")
                    removed.append(f"已从 {p.name} 移除课程链接")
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
        deck_leaves = set()
        filename = ""
        source_url = ""
        for idx_file in sorted(state_dir.glob("[0-9]*.json")):
            d = study.get(idx_file)
            filename = d.get("filename") or filename
            source_url = d.get("source") or source_url
            deck = d.get("deck", "")
            if deck.startswith("AI学习::"):
                decks_to_delete.add(deck)
                leaf = deck.split("::", 1)[1]
                deck_leaves.add(leaf)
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
                if bd.get("base_tag") in note_tags or any(bdeck == "AI错题强化::" + lf for lf in deck_leaves):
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
        for leaf in deck_leaves:
            dest = notes_root / leaf
            if dest.is_dir() and self._safe_within(dest, notes_root):
                shutil.rmtree(dest, ignore_errors=True)
                removed_obsidian.append(leaf)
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
        """Delete a single StudyInbox project across AI收件夹, Anki + AnkiWeb, Obsidian, and local-state."""
        cfg = self._config()
        try:
            study.check(cfg)
        except Exception as e:
            return {"ok": False, "error": f"请先打开电脑 Anki 并保持用户 {cfg.get('profile')} 在线，才能同步删除 AnkiWeb：{e}"}
        return self._delete_item_core(cfg, item_id, do_sync=True, do_dashboard=True)

    def delete_items(self, item_ids: list[str]) -> dict:
        """Batch-delete multiple StudyInbox projects and perform one AnkiWeb sync at the end."""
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

        return {
            "ok": True,
            "deleted_notes": len(nids),
            "ankiweb_synced": ankiweb_synced,
            "sync_error": sync_error,
        }

    def delete_drill(self, drill_id: str) -> dict:
        """Delete a single mistake-drill record from Anki + AnkiWeb, Obsidian, and local-state."""
        cfg = self._config()
        try:
            study.check(cfg)
        except Exception as e:
            return {"ok": False, "error": f"请先打开电脑 Anki 并保持用户 {cfg.get('profile')} 在线，才能同步删除 AnkiWeb：{e}"}
        return self._delete_drill_core(cfg, drill_id, do_sync=True, do_dashboard=True)

    def delete_drills(self, drill_ids: list[str]) -> dict:
        """Batch-delete multiple mistake-drill records and sync AnkiWeb once."""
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
        """Remove a raw file from AI收件夹 (useful for queued/unsupported/unwanted inbox files)."""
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
        """Batch-remove multiple raw files from AI收件夹."""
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
        res = api.import_paths(paths)
        payload = json.dumps(res, ensure_ascii=False)
        window.evaluate_js(f"window.__onNativeDropResult && window.__onNativeDropResult({payload})")

    window.dom.document.events.dragenter += DOMEventHandler(on_drag_over, prevent_default=True, stop_propagation=True)
    window.dom.document.events.dragover += DOMEventHandler(on_drag_over, prevent_default=True, stop_propagation=True)
    window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True, stop_propagation=True)


def main():
    os.environ["PYTHONUTF8"] = "1"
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
        width=1140,
        height=760,
        min_size=(900, 620),
        background_color=bg,
        text_select=True,
    )
    api._set_window(window)

    def on_loaded():
        _set_win_dark_titlebar(window, theme == "dark")
        _bind_drag_drop(window, api)

    window.events.loaded += on_loaded
    webview.start(debug=False, http_server=True)


if __name__ == "__main__":
    main()

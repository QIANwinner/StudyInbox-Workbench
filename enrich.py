"""Offline & Edge Neural speech, media packaging and native Obsidian canvases."""
from pathlib import Path
import asyncio, hashlib, base64, os, re, tempfile, subprocess, shutil, json
from functools import lru_cache

EDGE_VOICES = [
    ("en-US-JennyNeural", "美式女声 · Jenny（自然清晰 · 推荐）"),
    ("en-US-GuyNeural", "美式男声 · Guy（沉稳标准）"),
    ("en-US-AriaNeural", "美式女声 · Aria（流畅讲解）"),
    ("en-GB-SoniaNeural", "英式女声 · Sonia（优雅英音）"),
    ("en-GB-RyanNeural", "英式男声 · Ryan（标准英音）"),
]

@lru_cache(maxsize=1)
def ffmpeg():
    exe=shutil.which("ffmpeg")
    if exe:return exe
    from imageio_ffmpeg import get_ffmpeg_exe
    return get_ffmpeg_exe()

SPEAK=r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$tts = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
 $en = $tts.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en' } | Select-Object -First 1
 if (-not $en) {throw 'No English SAPI voice'}
 $tts.SelectVoice($en.VoiceInfo.Name)
 $tts.Rate=-1
 $tts.SetOutputToWaveFile([IO.Path]::GetFullPath('voice.wav'))
 $tts.Speak([IO.File]::ReadAllText([IO.Path]::GetFullPath('text.txt'),[Text.Encoding]::UTF8))
} finally {$tts.Dispose()}
"""

def is_english_text(text):
    """Return True if text is primarily English (for optional English-only audio filtering)."""
    if not text:
        return False
    cleaned = re.sub(r"\$.*?\$", " ", str(text))
    cleaned = re.sub(r"https?://\S+", " ", cleaned)
    en_chars = len(re.findall(r"[A-Za-z]", cleaned))
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    return en_chars >= 4 and en_chars >= cjk_chars

def _speak_edge(text, voice, out_mp3):
    import edge_tts

    async def _run():
        comm = edge_tts.Communicate(text, voice)
        await comm.save(str(out_mp3))

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(asyncio.wait_for(_run(), timeout=45))
    finally:
        loop.close()
    if not out_mp3.is_file() or out_mp3.stat().st_size < 100:
        raise ValueError("Edge TTS produced empty audio")

def _speak_sapi(text, cache, target):
    with tempfile.TemporaryDirectory(dir=cache, ignore_cleanup_errors=True) as tmp:
        d = Path(tmp)
        (d / "text.txt").write_text(text, encoding="utf-8")

        def run(args):
            subprocess.run(args, check=True, timeout=75, cwd=d, capture_output=True, stdin=subprocess.DEVNULL)

        if os.name == "nt":
            run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SPEAK])
            audio = ["-i", "voice.wav"]
        else:
            audio = ["-f", "lavfi", "-i", "flite=textfile=text.txt:voice=slt"]
        run([ffmpeg(), "-nostdin", "-v", "error", *audio, "-ar", "24000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k", "voice.mp3"])
        if (d / "voice.mp3").stat().st_size < 100:
            raise ValueError("Audio is empty")
        (d / "voice.mp3").replace(target)
    return target

def _edge_cache_target(text, voice, cache):
    name = "si_en_edge_" + hashlib.sha256(("edge|" + voice + "|" + text).encode()).hexdigest()[:28] + ".mp3"
    return Path(cache) / name


def prefetch_audio_batch(c, cards, root, max_concurrency=5):
    """Concurrently pre-synthesize uncached Edge TTS audio clips for a batch of cards."""
    if not c.get("speech", False):
        return 0
    if (c.get("tts_engine") or "sapi").lower() != "edge":
        return 0
    voice = c.get("tts_voice", "en-US-JennyNeural") or "en-US-JennyNeural"
    english_only = c.get("speech_english_only", True)
    cache = Path(root) / "voice-cache"
    cache.mkdir(parents=True, exist_ok=True)

    jobs = {}
    for card in cards or []:
        for name in ("question", "answer"):
            spoken = (card.get("spoken_" + name) or "").strip()
            raw_field = card.get(name) or ""
            text = spoken or re.sub(r"\$.*?\$", "", raw_field)
            if english_only and not (is_english_text(raw_field) or is_english_text(spoken)):
                continue
            text = " ".join(str(text).split())[:800]
            if not re.search("[a-zA-Z]", text):
                continue
            target = _edge_cache_target(text, voice, cache)
            if not (target.is_file() and target.stat().st_size > 100):
                jobs[target] = text
    if not jobs:
        return 0

    try:
        import edge_tts
    except Exception:
        return 0

    async def _run_all():
        sem = asyncio.Semaphore(max(1, int(max_concurrency)))
        ok_count = 0

        async def _one(target, text):
            nonlocal ok_count
            async with sem:
                with tempfile.TemporaryDirectory(dir=cache, ignore_cleanup_errors=True) as tmp:
                    out_mp3 = Path(tmp) / "voice.mp3"
                    comm = edge_tts.Communicate(text, voice)
                    await asyncio.wait_for(comm.save(str(out_mp3)), timeout=45)
                    if out_mp3.is_file() and out_mp3.stat().st_size > 100:
                        out_mp3.replace(target)
                        ok_count += 1

        await asyncio.gather(*(_one(t, txt) for t, txt in jobs.items()), return_exceptions=True)
        return ok_count

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_run_all())
    except Exception:
        return 0
    finally:
        loop.close()


def speak(text, cache, engine="sapi", voice="en-US-JennyNeural"):
    text = " ".join(str(text).split())[:800]
    if not re.search("[a-zA-Z]", text):
        return None
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    engine = (engine or "sapi").lower()
    voice = voice or "en-US-JennyNeural"

    if engine == "edge":
        target = _edge_cache_target(text, voice, cache)
        if target.is_file() and target.stat().st_size > 100:
            return target
        try:
            with tempfile.TemporaryDirectory(dir=cache, ignore_cleanup_errors=True) as tmp:
                out_mp3 = Path(tmp) / "voice.mp3"
                _speak_edge(text, voice, out_mp3)
                out_mp3.replace(target)
            return target
        except Exception:
            # Automatic fallback to local offline SAPI when network or Edge TTS is unavailable
            pass

    name = "si_en_" + hashlib.sha256(("en2|" + text).encode()).hexdigest()[:32] + ".mp3"
    target = cache / name
    if target.is_file() and target.stat().st_size > 100:
        return target
    return _speak_sapi(text, cache, target)

def audio_fields(c, card, root, api):
    if not c.get("speech", False):
        return "", ""
    engine = c.get("tts_engine", "sapi")
    voice = c.get("tts_voice", "en-US-JennyNeural")
    english_only = c.get("speech_english_only", True)
    result = []
    for name in ("question", "answer"):
        spoken = card.get("spoken_" + name, "").strip()
        raw_field = card.get(name, "")
        text = spoken or re.sub(r"\$.*?\$", "", raw_field)
        if english_only and not (is_english_text(raw_field) or is_english_text(spoken)):
            result.append("")
            continue
        p = speak(text, root / "voice-cache", engine=engine, voice=voice)
        if not p:
            result.append("")
            continue
        ret = api("storeMediaFile", filename=p.name, data=base64.b64encode(p.read_bytes()).decode("ascii"))
        if ret != p.name:
            raise RuntimeError("Anki 未能确认语音文件")
        result.append("[sound:" + p.name + "]")
    return tuple(result)

def short(value, limit):
    value = " ".join(str(value).split()).replace("[[", "[ [").replace("](", "] (").replace("<", "&lt;")
    return value if len(value) <= limit else value[:limit - 1] + "…"

def canvas(data, path, put):
    if path.exists():
        return
    branches = data.get("branches", [])[:6]
    if not branches:
        branches = [dict(label=cd["question"], points=[cd["answer"], cd["reason"]]) for cd in data["cards"][:6]]
    if not branches:
        branches = [dict(label="本节概览", points=[data["lesson"]])]
    nodes = []; edges = []

    def node(x, y, w, h, color, text):
        uid = f"{len(nodes)+1:016x}"
        nodes.append(dict(id=uid, type="text", x=x, y=y, width=w, height=h, color=color, text=text))
        return uid

    def link(a, b, side):
        edges.append(dict(id=f"{100+len(edges):016x}", fromNode=a, toNode=b,
                          fromSide="right" if side == 1 else "left", toSide="left" if side == 1 else "right"))

    root = node(-155, -92, 310, 184, "5", "### " + short(data["title"], 42) + "\n\n" + data.get("range", f"p. {data['start']}–{data['end']}"))
    for side, items in ((1, branches[::2]), (-1, branches[1::2])):
        for index, b in enumerate(items):
            y = int((index - (len(items) - 1) / 2) * 560)
            color = ("4", "3", "6")[index] if side == 1 else ("2", "5", "1")[index]
            branch = node(300 if side == 1 else -580, y - 82, 280, 164, color, "**" + short(b["label"], 54) + "**")
            link(root, branch, side)
            points = [s for s in b["points"] if s.strip()][:3] or [b["label"]]
            for j, item in enumerate(points):
                ty = y + int((j - (len(points) - 1) / 2) * 174)
                n = node(710 if side == 1 else -1110, ty - 79, 400, 158, color, short(item, 78))
                link(branch, n, side)
    put(path, {"nodes": nodes, "edges": edges})

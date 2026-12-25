"""Build a Python-free Windows Portable bundle of StudyInbox Workbench using PyInstaller."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "StudyInbox-Workbench"


def main():
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name", "StudyInbox-Workbench",
        "--add-data", "ui;ui",
        "--hidden-import", "study",
        "--hidden-import", "courses",
        "--hidden-import", "drills",
        "--hidden-import", "enrich",
        "--hidden-import", "providers",
        "--hidden-import", "web_ingest",
        "--hidden-import", "notify",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "PIL._tkinter_finder",
        "--hidden-import", "edge_tts",
        "--hidden-import", "pymupdf",
        "--collect-submodules", "yt_dlp",
        "--collect-data", "webview",
        "--exclude-module", "tkinter",
        "--exclude-module", "matplotlib",
        "--exclude-module", "scipy",
        "--exclude-module", "torch",
        "app.py",
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)
    for extra in ("README.md", "LICENSE", "settings.example.json"):
        src = ROOT / extra
        if src.is_file():
            shutil.copy2(src, DIST / extra)
    print(f"Portable build ready at: {DIST}")


if __name__ == "__main__":
    main()

"""Windows single-instance lock, native Toast notifications, optional System Tray, and RAM trim."""
import ctypes
import gc
import os
import subprocess
import threading

_MUTEX_HANDLE = None


def trim_process_memory() -> None:
    """Trigger Python GC and ask Windows to trim unused working-set pages back to the OS."""
    try:
        gc.collect()
    except Exception:
        pass
    if os.name != "nt":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
        kernel32.SetProcessWorkingSetSize.restype = ctypes.c_bool
        handle = kernel32.GetCurrentProcess()
        neg1 = ctypes.c_size_t(-1)
        kernel32.SetProcessWorkingSetSize(handle, neg1, neg1)
    except Exception:
        pass


def startup_shortcut_path():
    from pathlib import Path

    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "StudyInbox.lnk"


def get_autostart_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        return startup_shortcut_path().is_file()
    except Exception:
        return False


def set_autostart(enabled: bool, target_path: str, arguments: str = "", working_dir: str = "") -> bool:
    """Create or remove the Windows Startup shortcut for silent background auto-start."""
    if os.name != "nt":
        return False
    lnk = startup_shortcut_path()
    if not enabled:
        try:
            lnk.unlink(missing_ok=True)
        except OSError:
            return False
        return True
    lnk.parent.mkdir(parents=True, exist_ok=True)
    esc = lambda s: str(s or "").replace("'", "''")
    ps = (
        "$sh = New-Object -ComObject WScript.Shell; "
        f"$sc = $sh.CreateShortcut('{esc(lnk)}'); "
        f"$sc.TargetPath = '{esc(target_path)}'; "
        f"$sc.Arguments = '{esc(arguments)}'; "
        f"$sc.WorkingDirectory = '{esc(working_dir)}'; "
        "$sc.WindowStyle = 7; "
        "$sc.Description = 'StudyInbox AI Background Watcher'; "
        "$sc.Save()"
    )
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
        capture_output=True,
        timeout=15,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return r.returncode == 0 and lnk.is_file()


def acquire_single_instance(window_title_prefix: str = "StudyInbox 工作台") -> bool:
    """Acquire a per-user Windows named mutex. If already running, focus existing window and return False."""
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\StudyInboxWorkbenchSingletonV1")
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            _focus_existing_window(window_title_prefix)
            return False
        _MUTEX_HANDLE = handle
        return True
    except Exception:
        return True


def _focus_existing_window(title_prefix: str) -> None:
    if os.name != "nt":
        return
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        found = []

        def callback(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                pass
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if title_prefix in buf.value:
                    found.append(hwnd)
                    return False
            return True

        user32.EnumWindows(WNDENUMPROC(callback), 0)
        if found:
            hwnd = found[0]
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def send_toast(title: str, message: str) -> None:
    """Send a non-blocking Windows desktop Toast notification."""
    if os.name != "nt":
        return

    def _run():
        try:
            t = str(title or "StudyInbox").replace("'", "''")[:80]
            m = str(message or "").replace("'", "''")[:200]
            ps = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
                "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null;"
                "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument;"
                "$xml.LoadXml(\"<toast><visual><binding template='ToastText02'>"
                f"<text id='1'>{t}</text><text id='2'>{m}</text>"
                "</binding></visual></toast>\");"
                "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml);"
                "$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)"
            )
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
                capture_output=True,
                timeout=12,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def _make_tray_icon():
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 60, 60), radius=14, fill=(14, 130, 117, 255))
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 30)
    except Exception:
        font = ImageFont.load_default()
    d.text((17, 13), "SI", fill=(255, 255, 255, 255), font=font)
    return im


class TrayController:
    """Optional Windows system tray icon with quick actions."""

    def __init__(self, on_show, on_scan_drills, on_open_inbox, on_quit):
        self._on_show = on_show
        self._on_scan = on_scan_drills
        self._on_inbox = on_open_inbox
        self._on_quit = on_quit
        self._icon = None

    def start(self) -> bool:
        try:
            import pystray

            menu = pystray.Menu(
                pystray.MenuItem("打开 StudyInbox 工作台", lambda icon, item: self._on_show(), default=True),
                pystray.MenuItem("立即扫描错题", lambda icon, item: self._on_scan()),
                pystray.MenuItem("打开 AI收件夹", lambda icon, item: self._on_inbox()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出工作台", lambda icon, item: self._quit()),
            )
            self._icon = pystray.Icon("StudyInbox", _make_tray_icon(), "StudyInbox 工作台", menu)
            threading.Thread(target=self._icon.run, daemon=True).start()
            return True
        except Exception:
            return False

    def _quit(self):
        self.stop()
        self._on_quit()

    def stop(self):
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None

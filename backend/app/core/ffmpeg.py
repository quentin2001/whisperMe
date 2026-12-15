"""FFmpeg auto-discovery, duration probing, and version inspection."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

_FFMPEG_CACHE: str | None = None
_FFMPEG_SEARCHED: bool = False
_COMMON_PATHS = (
    [os.path.expandvars(p) for p in (r"%LOCALAPPDATA%\Microsoft\WinGet\Packages", r"%PROGRAMFILES%\ffmpeg\bin", r"%USERPROFILE%\scoop\shims", r"%USERPROFILE%\scoop\apps\ffmpeg\current\bin", r"%PROGRAMFILES%\Chocolatey\bin")]
    if sys.platform == "win32"
    else ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/snap/bin"]
)


def _get_bundled_ffmpeg() -> str | None:
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    cand = Path(__file__).resolve().parents[3] / "ffmpeg" / exe
    return str(cand) if cand.is_file() else None


def find_ffmpeg() -> str | None:
    global _FFMPEG_CACHE, _FFMPEG_SEARCHED
    if _FFMPEG_SEARCHED and _FFMPEG_CACHE and os.path.isfile(_FFMPEG_CACHE):
        return _FFMPEG_CACHE

    def _cache(val: str | None) -> str | None:
        global _FFMPEG_CACHE, _FFMPEG_SEARCHED
        _FFMPEG_CACHE, _FFMPEG_SEARCHED = val, True
        return val

    if bundled := _get_bundled_ffmpeg():
        return _cache(bundled)
    try:
        from app.config import config as app_config
        up = app_config.get("ffmpeg_path", "").strip()
        if up and os.path.isfile(up) and subprocess.run([up, "-version"], capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0).returncode == 0:
            return up
    except Exception:
        pass
    if which := shutil.which("ffmpeg"):
        return _cache(os.path.abspath(which))
    for base_dir in _COMMON_PATHS:
        if not os.path.isdir(base_dir):
            continue
        if "WinGet" in base_dir:
            try:
                for entry in os.scandir(base_dir):
                    if entry.is_dir() and "ffmpeg" in entry.name.lower():
                        cand = os.path.join(entry.path, "bin", "ffmpeg.exe")
                        if os.path.isfile(cand):
                            return cand
            except Exception:
                continue
        else:
            cand = os.path.join(base_dir, "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
            if os.path.isfile(cand):
                return cand
    try:
        import imageio_ffmpeg
        if (exe := imageio_ffmpeg.get_ffmpeg_exe()) and os.path.isfile(exe):
            return _cache(exe)
    except ImportError:
        pass
    return _cache(None)


def get_audio_duration_seconds(file_path: str) -> float:
    try:
        from app.config import FFMPEG_PATH
        res = subprocess.run([FFMPEG_PATH or find_ffmpeg() or "ffmpeg", "-i", file_path], capture_output=True, text=True, errors="ignore", creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        if m := re.search(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)", res.stderr or ""):
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def get_audio_duration_str(file_path: str) -> str:
    secs = int(get_audio_duration_seconds(file_path))
    if secs <= 0:
        return "00:00"
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def find_ffmpeg_dir() -> str | None:
    fp = find_ffmpeg()
    return os.path.dirname(fp) if fp else None


def get_ffmpeg_info(ffmpeg_path: str = None) -> dict:
    path = ffmpeg_path or find_ffmpeg()
    if not path:
        return {"available": False, "path": None, "version": None, "error": "FFmpeg not found"}
    try:
        res = subprocess.run([path, "-version"], capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        first = (res.stdout.decode("utf-8", errors="ignore").splitlines() or [""])[0].strip()
        m = re.search(r"(\d+\.\d+[\.\d]*)", first)
        return {"available": res.returncode == 0, "path": path, "version": m.group(1) if m else first, "error": None if res.returncode == 0 else res.stderr.decode("utf-8", errors="ignore")[:200]}
    except FileNotFoundError:
        return {"available": False, "path": path, "version": None, "error": f"File not found: {path}"}
    except Exception as e:
        return {"available": False, "path": path, "version": None, "error": str(e)}


def get_install_hint() -> str:
    if sys.platform == "win32":
        return "Windows 安装 FFmpeg:\n  winget install Gyan.FFmpeg\n  或从 https://ffmpeg.org/download.html 下载"
    return "macOS 安装 FFmpeg:\n  brew install ffmpeg" if sys.platform == "darwin" else "Linux 安装 FFmpeg:\n  sudo apt install ffmpeg"

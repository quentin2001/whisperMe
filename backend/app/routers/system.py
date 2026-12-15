import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from fastapi import APIRouter, HTTPException, Response
import app.config as _cfg
from app.config import CURRENT_VERSION, PROJECT_DIR, STORAGE_BASE, config
from app.core.network import get_http_client
from app.core.queue_manager import queue_manager

router = APIRouter(prefix="/api", tags=["system"])
ALLOWED_IMAGE_DOMAINS = {"xiaoyuzhoufm.com", "xyzcdn.net", "bilibili.com", "hdslb.com", "xmcdn.com", "lizhi.fm", "music.126.net", "126.net", "unsplash.com"}
SYSTEM_PERF_CACHE = {"cpu": 0.0, "ram": {"total": 0.0, "used": 0.0, "percent": 0.0}, "vram": {"has_gpu": False}, "disk": {"total": 0.0, "used": 0.0, "percent": 0.0}, "queue": {"size": 0}, "llm_status": "offline"}
VERSION_CHECK_CACHE = {"last_checked": 0.0, "latest_version": None, "has_update": False, "release_url": "https://github.com/quentin2001/whisperMe/releases", "release_notes": ""}


def _query_nvidia_smi(fields: str) -> list[str] | None:
    try:
        res = subprocess.run(
            ["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        if res.returncode == 0 and res.stdout.strip():
            return [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
    except Exception:
        pass
    return None


def background_perf_monitor():
    global SYSTEM_PERF_CACHE
    while True:
        try:
            perf = {"cpu": 0.0, "ram": {"total": 0.0, "used": 0.0, "percent": 0.0}, "vram": {"has_gpu": False}, "disk": {"total": 0.0, "used": 0.0, "percent": 0.0}, "queue": {"size": 0}, "llm_status": "online_mode"}
            try:
                import psutil
                perf["cpu"] = float(psutil.cpu_percent(interval=None))
                mem = psutil.virtual_memory()
                perf["ram"] = {"total": round(mem.total / (1024 ** 3), 1), "used": round(mem.used / (1024 ** 3), 1), "percent": mem.percent}
            except Exception:
                pass
            if parts := _query_nvidia_smi("name,temperature.gpu,utilization.gpu,memory.total,memory.used,memory.free"):
                if len(parts) >= 6:
                    t_mb, u_mb = float(parts[3]), float(parts[4])
                    perf["vram"] = {"has_gpu": True, "gpu_name": parts[0], "gpu_temp": float(parts[1] or 0), "gpu_util": float(parts[2] or 0), "total": t_mb, "used": u_mb, "percent": round((u_mb / t_mb) * 100, 1) if t_mb > 0 else 0.0}
            try:
                tot, usd, _ = shutil.disk_usage(str(STORAGE_BASE))
                perf["disk"] = {"total": round(tot / (1024 ** 3), 1), "used": round(usd / (1024 ** 3), 1), "percent": round((usd / tot) * 100, 1)}
            except Exception:
                pass
            try:
                from app.database import db
                c = db.core.conn.cursor()
                c.execute("SELECT COUNT(*) as cnt FROM tasks WHERE status IN ('pending', 'downloading', 'transcribing', 'summarizing', 'diarizing')")
                row = c.fetchone()
                perf["queue"]["size"] = row["cnt"] if row else 0
            except Exception:
                perf["queue"]["size"] = len(queue_manager.get_current_task_ids())
            try:
                if config.get("summary_mode", "local") == "local":
                    p = urllib.parse.urlparse(config.get("ollama_url", "http://localhost:11434").strip())
                    with socket.create_connection((p.hostname or "localhost", p.port or 11434), timeout=0.3):
                        perf["llm_status"] = "connected"
            except Exception:
                perf["llm_status"] = "offline"
            SYSTEM_PERF_CACHE = perf
        except Exception:
            pass
        time.sleep(4)


def parse_version_tuple(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.lstrip("vV").strip().split("."))
    except Exception:
        return (0, 0, 0)


def fetch_latest_release_worker():
    try:
        req = urllib.request.Request("https://api.github.com/repos/quentin2001/whisperMe/releases/latest", headers={"User-Agent": "whisperMe-App"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                tag = data.get("tag_name", "").lstrip("vV").strip()
                VERSION_CHECK_CACHE.update(last_checked=time.time(), latest_version=tag or CURRENT_VERSION, release_url=data.get("html_url", VERSION_CHECK_CACHE["release_url"]), release_notes=data.get("body", ""))
    except Exception:
        VERSION_CHECK_CACHE["last_checked"] = time.time()


@router.get("/performance")
def get_performance():
    return SYSTEM_PERF_CACHE


@router.get("/dependencies")
def check_dependencies(ffmpeg_path: str = None):
    from app.core.ffmpeg import get_ffmpeg_info
    ffmpeg_info = get_ffmpeg_info(ffmpeg_path or _cfg.FFMPEG_PATH)
    hf_valid = bool(_cfg.HF_TOKEN and len(_cfg.HF_TOKEN) >= 30)
    ollama_ok, ollama_ver = False, None
    try:
        resp = get_http_client(trust_env=False).get(f"{_cfg.OLLAMA_URL}/api/version", timeout=3.0)
        if resp.status_code == 200:
            ollama_ok, ollama_ver = True, resp.json().get("version", "")
    except Exception:
        pass
    system_ram = 8.0
    try:
        import psutil
        system_ram = round(psutil.virtual_memory().total / (1024 ** 3), 1)
    except Exception:
        pass
    gpu_info = {"available": False, "name": None, "vram_total": None, "vram_free": None}
    if sys.platform == "darwin":
        try:
            brand = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"]).decode("utf-8", errors="ignore").strip()
        except Exception:
            brand = "Apple Silicon" if getattr(os, "uname", lambda: type("U", (), {"machine": "arm64"})())().machine == "arm64" else "Intel Mac"
        try:
            import torch
            has_mps = torch.backends.mps.is_available()
        except Exception:
            has_mps = "Apple" in brand
        if has_mps:
            gpu_info = {"available": True, "name": brand, "vram_total": f"{system_ram} GB (Unified)", "vram_free": f"{round(system_ram * 0.7, 1)} GB (Est.)"}
    elif parts := _query_nvidia_smi("name,memory.total,memory.free"):
        if len(parts) >= 3:
            gpu_info = {"available": True, "name": parts[0], "vram_total": f"{parts[1]} MB", "vram_free": f"{parts[2]} MB"}
    return {"ffmpeg": ffmpeg_info, "huggingface": {"token_valid": hf_valid}, "ollama": {"available": ollama_ok, "url": _cfg.OLLAMA_URL, "model": _cfg.OLLAMA_MODEL, "version": ollama_ver}, "gpu": gpu_info, "system_ram": system_ram}


@router.get("/version/check")
def check_software_version(force: bool = False):
    if force or VERSION_CHECK_CACHE["latest_version"] is None or (time.time() - VERSION_CHECK_CACHE["last_checked"] > 43200):
        if force:
            fetch_latest_release_worker()
        else:
            threading.Thread(target=fetch_latest_release_worker, daemon=True).start()
            t0 = time.time()
            while VERSION_CHECK_CACHE["latest_version"] is None and time.time() - t0 < 1.5:
                time.sleep(0.05)
    latest = VERSION_CHECK_CACHE["latest_version"] or CURRENT_VERSION
    return {"current_version": CURRENT_VERSION, "latest_version": latest, "has_update": parse_version_tuple(latest) > parse_version_tuple(CURRENT_VERSION), "release_url": VERSION_CHECK_CACHE["release_url"], "release_notes": VERSION_CHECK_CACHE["release_notes"]}


@router.post("/system/upgrade")
def system_upgrade():
    try:
        if (PROJECT_DIR / ".git").is_dir():
            res = subprocess.run(["git", "pull", "origin", "main"], cwd=str(PROJECT_DIR), capture_output=True, text=True, timeout=30)
            if res.returncode != 0:
                raise Exception(f"Git pull failed: {res.stderr}")
            req_txt = PROJECT_DIR / "backend" / "requirements.txt"
            pip_exe = PROJECT_DIR / "venv" / ("Scripts/pip.exe" if sys.platform == "win32" else "bin/pip")
            if req_txt.is_file() and pip_exe.is_file():
                subprocess.run([str(pip_exe), "install", "-r", str(req_txt)], cwd=str(PROJECT_DIR), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        else:
            req = urllib.request.Request("https://api.github.com/repos/quentin2001/whisperMe/releases/latest", headers={"User-Agent": "whisperMe-Updater-FastAPI"})
            with urllib.request.urlopen(req, timeout=10) as r:
                zip_url = json.loads(r.read().decode("utf-8")).get("zipball_url")
            if not zip_url:
                raise Exception("No zipball URL found in release data.")
            tmp = tempfile.gettempdir()
            zp, ex_dir = os.path.join(tmp, "whisperMe_update.zip"), os.path.join(tmp, "whisperMe_extracted")
            urllib.request.urlretrieve(zip_url, zp)
            shutil.rmtree(ex_dir, ignore_errors=True)
            os.makedirs(ex_dir, exist_ok=True)
            with zipfile.ZipFile(zp, "r") as zf:
                root = os.path.realpath(ex_dir)
                for m in zf.namelist():
                    tgt = os.path.realpath(os.path.join(root, m))
                    if not (tgt == root or tgt.startswith(root + os.sep)):
                        raise HTTPException(status_code=400, detail="Unsafe path in upgrade archive")
                zf.extractall(ex_dir)
            if subdirs := os.listdir(ex_dir):
                src_root = os.path.join(ex_dir, subdirs[0])
                for item in os.listdir(src_root):
                    if item in ("config.json", "prompt.json", "data", "downloads", "logs", ".git", ".whisperMe.pid"):
                        continue
                    s, d = os.path.join(src_root, item), os.path.join(str(PROJECT_DIR), item)
                    if os.path.isdir(s):
                        shutil.rmtree(d, ignore_errors=True)
                        shutil.copytree(s, d)
                    else:
                        shutil.copy2(s, d)
            shutil.rmtree(ex_dir, ignore_errors=True)
            os.remove(zp)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upgrade failed: {e}")

    def _restart():
        time.sleep(1.0)
        try:
            if sys.platform == "win32":
                subprocess.Popen(f'ping 127.0.0.1 -n 3 > nul && cd /d "{PROJECT_DIR}" && start.bat', shell=True, creationflags=0x08000000)
            elif sys.platform == "darwin":
                subprocess.Popen(f'sleep 2 && osascript -e \'tell application "Terminal" to do script "cd \\"{PROJECT_DIR}\\" && ./start.sh"\' &', shell=True)
            else:
                subprocess.Popen(f'sleep 2 && cd "{PROJECT_DIR}" && python3 scripts/launcher.py &', shell=True)
        finally:
            os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=_restart, daemon=True).start()
    return {"status": "success", "message": "Upgrade completed successfully. Restarting server..."}


@router.get("/proxy/image")
def proxy_image(url: str):
    if not url:
        raise HTTPException(status_code=400, detail="Missing url parameter")
    p = urllib.parse.urlparse(url)
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or not host:
        raise HTTPException(status_code=403, detail="Invalid protocol or url")
    if not any(host == d or host.endswith("." + d) for d in ALLOWED_IMAGE_DOMAINS):
        raise HTTPException(status_code=403, detail="Domain not allowed")
    try:
        resp = get_http_client(trust_env=False, follow_redirects=True).get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": ""}, timeout=10)
        if resp.status_code == 200:
            return Response(content=resp.content, media_type=resp.headers.get("content-type", "image/jpeg"), headers={"Cache-Control": "public, max-age=86400"})
        raise HTTPException(status_code=resp.status_code, detail="Upstream error")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=502, detail="Bad Gateway")


@router.post("/system/select-directory")
def select_directory():
    sys_name, directory = platform.system(), None
    if sys_name == "Windows":
        ps = "[System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms')|Out-Null;$d=New-Object System.Windows.Forms.FolderBrowserDialog;if($d.ShowDialog() -eq 'OK'){Write-Output $d.SelectedPath}"
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, startupinfo=si)
        out, _ = proc.communicate(timeout=60)
        if proc.returncode == 0:
            directory = out.strip()
    elif sys_name == "Darwin":
        proc = subprocess.Popen(["osascript", "-e", 'tell application "System Events" to POSIX path of (choose folder with prompt "Select Local ASR Model Directory")'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out, _ = proc.communicate(timeout=60)
        if proc.returncode == 0:
            directory = out.strip()
    else:
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            directory = filedialog.askdirectory()
            root.destroy()
        except Exception:
            pass
    if directory:
        return {"directory": directory}
    raise HTTPException(status_code=400, detail="User cancelled or failed to select directory")


@router.get("/system/detect-models")
def detect_local_models():
    ollama_models, ollama_running = [], False
    ollama_url = config.get("ollama_url", "http://localhost:11434").strip()
    client = get_http_client(trust_env=False)
    for url, key, field in ((f"{ollama_url.replace('/v1', '').rstrip('/')}/api/tags", "models", "name"), (f"{ollama_url.rstrip('/')}/models", "data", "id")):
        try:
            r = client.get(url, timeout=1.5)
            if r.status_code == 200:
                ollama_running = True
                ollama_models = [m.get(field) or m.get("model") for m in r.json().get(key, []) if isinstance(m, dict) and (m.get(field) or m.get("model"))]
                if ollama_models:
                    break
        except Exception:
            pass
    asr_paths = list(dict.fromkeys(
        str(c.resolve()).replace("\\", "/")
        for c in (PROJECT_DIR / "models" / "funasr", PROJECT_DIR / "models", Path.home() / ".cache" / "huggingface" / "hub", Path.home() / ".cache" / "modelscope" / "hub")
        if c.is_dir()
    ))
    return {"llm": {"service_running": ollama_running, "detected_models": ollama_models, "ollama_url": ollama_url, "current_model": config.get("ollama_model", "")}, "asr": {"detected_paths": asr_paths, "current_path": config.get("local_whisper_model_path", "")}}


def start_system_background_tasks():
    threading.Thread(target=background_perf_monitor, daemon=True).start()

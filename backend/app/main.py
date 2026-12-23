import logging
import os
import signal
import threading
import time
from datetime import datetime
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.config import ACTIVE_TASK_STATUSES, CURRENT_VERSION, FFMPEG_PATH, PROJECT_DIR, SHORT_DOWNLOADS_DIR, config
from app.core.compat import patch_subprocess_no_window

patch_subprocess_no_window()

from app.core import logger
from app.core.pipeline import run_podcast_pipeline
from app.core.queue_manager import queue_manager
from app.database import db
from app.routers.config import router as config_router
from app.routers.system import router as system_router, start_system_background_tasks
from app.routers.tasks import router as tasks_router, upload_router

print = logger.info
app = FastAPI(title="whisperMe Local Podcast Processor", version=CURRENT_VERSION)
app.add_middleware(CORSMiddleware, allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+", allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.mount("/audio", StaticFiles(directory=str(SHORT_DOWNLOADS_DIR)), name="audio")


@app.middleware("http")
async def sniff_audio_content_type(request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/audio/") and resp.status_code in (200, 206):
        fn = os.path.basename(request.url.path)
        fp = os.path.join(str(SHORT_DOWNLOADS_DIR), fn)
        if os.path.isfile(fp):
            try:
                with open(fp, "rb") as f:
                    hdr = f.read(12)
                if len(hdr) >= 8 and hdr[4:8] == b"ftyp":
                    resp.headers["content-type"] = "audio/mp4"
                elif hdr.startswith(b"OggS"):
                    resp.headers["content-type"] = "audio/ogg"
                elif hdr.startswith(b"fLaC"):
                    resp.headers["content-type"] = "audio/flac"
                elif hdr.startswith(b"RIFF"):
                    resp.headers["content-type"] = "audio/wav"
                elif hdr.startswith(b"ID3") or (len(hdr) >= 2 and hdr[0] == 0xFF and (hdr[1] & 0xE0) == 0xE0):
                    resp.headers["content-type"] = "audio/mpeg"
            except OSError:
                pass
    return resp
app.include_router(tasks_router)
app.include_router(upload_router)
app.include_router(config_router)
app.include_router(system_router)


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "app": "whisperMe", "version": CURRENT_VERSION}


try:
    from app.mcp_server import mcp as mcp_server
    app.mount("/mcp", mcp_server.streamable_http_app())
    print("✅ [STARTUP] MCP Server 已挂载到 /mcp")
except Exception as e:
    print(f"⚠️ [STARTUP] MCP Server 跳过/挂载失败: {e}")

if (_frontend_dist := PROJECT_DIR / "frontend" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
    print(f"✅ [STARTUP] 前端静态文件已托管: {_frontend_dist}")


@app.post("/api/shutdown")
async def shutdown():
    threading.Thread(target=lambda: (time.sleep(0.5), os.kill(os.getpid(), signal.SIGTERM)), daemon=True).start()
    return {"message": "whisperMe is shutting down..."}


def run_auto_cleanup():
    if not config.get("enable_auto_cleanup", False):
        return
    threshold_days = int(config.get("cleanup_threshold_days", 30))
    try:
        all_tasks, now = db.get_all_tasks(), datetime.now()
        _parse_dt = lambda s: datetime.strptime(s.split("+")[0][:19], "%Y-%m-%dT%H:%M:%S")
        for task in all_tasks:
            au, ca = task.get("audio_url"), task.get("created_at")
            if not au or not ca:
                continue
            try:
                if (now - _parse_dt(ca)).days < threshold_days:
                    continue
                fn = os.path.basename(au)
                shared = any(ot.get("id") != task["id"] and os.path.basename(ot.get("audio_url") or "") == fn and ot.get("created_at") and (now - _parse_dt(ot["created_at"])).days < threshold_days for ot in all_tasks)
                if not shared and os.path.exists(fp := os.path.join(SHORT_DOWNLOADS_DIR, fn)):
                    try: os.remove(fp)
                    except Exception: pass
                db.update_task_field(task["id"], audio_url="", return_row=False)
            except Exception:
                pass
    except Exception as e:
        print(f"❌ [Auto Cleanup] Error checking tasks: {e}")


def background_auto_cleanup_loop():
    time.sleep(5)
    while True:
        try: run_auto_cleanup()
        except Exception: pass
        time.sleep(3600)


@app.on_event("startup")
def startup_event():
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.propagate = False
        lg.handlers = [logger.console_handler]

    from app.core.ffmpeg import get_ffmpeg_info, get_install_hint
    ff = get_ffmpeg_info(FFMPEG_PATH)
    print(f"[STARTUP] FFmpeg: {ff['version']} ({ff['path']})" if ff["available"] else f"[STARTUP WARNING] FFmpeg not found!\n{get_install_hint()}")

    start_system_background_tasks()
    threading.Thread(target=background_auto_cleanup_loop, daemon=True).start()
    from app.core.transcriber import model_cache_manager
    threading.Thread(target=model_cache_manager.preload_models, daemon=True).start()
    queue_manager.start(run_podcast_pipeline)

    try:
        for t in db.get_all_tasks():
            if t.get("status") in ACTIVE_TASK_STATUSES:
                db.update_task_field(t["id"], status="pending", progress=0.0, error_message=None, return_row=False)
                queue_manager.add_task(t["id"], t["url"])
    except Exception as e:
        print(f"❌ [STARTUP] 恢复未完成任务失败: {e}")

import math
import os
import re
import shutil
import uuid
from urllib.parse import quote
from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel
from app.config import ACTIVE_TASK_STATUSES, EXPORTABLE_TASK_STATUSES, PROJECT_DIR, SHORT_DOWNLOADS_DIR, config, load_config
from app.core import logger
from app.core.network import validate_url_safety as _core_validate_url_safety
from app.core.pipeline import downloader, summarizer, transcriber
from app.core.qa_service import answer_podcast_question
from app.core.queue_manager import queue_manager
from app.database import db

print = logger.info
router = APIRouter(prefix="/api/tasks", tags=["tasks"])
upload_router = APIRouter(prefix="/api/upload", tags=["upload"])
_REUSABLE_STATUSES = set(ACTIVE_TASK_STATUSES) | {"completed", "transcribed"}


def validate_url_safety(url: str):
    try:
        _core_validate_url_safety(url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


class CreateTaskRequest(BaseModel):
    url: str
    asr_mode: str = "local"


class BatchCreateRequest(BaseModel):
    urls: list[str]
    asr_mode: str = "local"


class RenameSpeakerRequest(BaseModel):
    speaker_id: str
    new_name: str


class QARequest(BaseModel):
    question: str
    history: list[dict] = []


class MergeSpeakerRequest(BaseModel):
    source_name: str
    target_name: str


class ForgetSpeakerRequest(BaseModel):
    name: str


class StartSummaryRequest(BaseModel):
    prompt_text: str | None = None


def _require_task(task_id: str) -> dict:
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="未找到该任务")
    return task


def _attachment_headers(title: str, suffix: str) -> dict[str, str]:
    safe = "".join(c for c in (title or "export") if c not in '<>:"/\\|?*')[:60] or "export"
    return {"Content-Disposition": f"attachment; filename*=utf-8''{quote(f'{safe}{suffix}')}"}


def check_low_disk_space():
    try:
        from app.config import STORAGE_BASE
        check_path = STORAGE_BASE if (STORAGE_BASE and os.path.exists(STORAGE_BASE)) else PROJECT_DIR
        if os.path.exists(check_path):
            free = shutil.disk_usage(check_path).free
            if free < 2 * 1024 ** 3:
                return f"警告：当前设置中的存储路径或系统盘剩余空间不足 2.0 GB（仅剩 {free / (1024**3):.2f} GB），可能会导致后续播客音频下载或转录失败，请及时清理磁盘！"
    except Exception:
        pass
    return None


def sanitize_floats(obj):
    if isinstance(obj, dict):
        return {k: sanitize_floats(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_floats(x) for x in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return 0.0
    return obj


def _enqueue_url(url: str, asr_mode: str, summary_mode: str) -> tuple[str, str, bool]:
    existing = db.get_task_by_url(url)
    if existing and existing["status"] in _REUSABLE_STATUSES:
        return existing["id"], existing["status"], True
    task_id = str(uuid.uuid4())
    db.add_task(task_id, url, asr_mode=asr_mode, summary_mode=summary_mode)
    queue_manager.add_task(task_id, url)
    return task_id, "pending", False


@router.get("")
def list_tasks():
    tasks = db.get_all_tasks()
    try:
        existing_files = set(os.listdir(SHORT_DOWNLOADS_DIR))
    except Exception:
        existing_files = set()
    for t in tasks:
        au = t.get("audio_url")
        if au and au.startswith("/audio/") and os.path.basename(au) not in existing_files:
            t["audio_url"] = ""
        if t.get("status") == "pending":
            t["queue_position"] = queue_manager.get_queue_position(t.get("id"))
    return tasks


@router.get("/speakers/list")
def list_speakers():
    return {"speakers": db.get_all_speakers()}


@router.post("/speakers/merge")
def merge_speakers(req: MergeSpeakerRequest):
    if req.source_name == req.target_name:
        raise HTTPException(status_code=400, detail="不能合并同一个说话人")
    if not db.merge_speakers(req.source_name, req.target_name):
        raise HTTPException(status_code=404, detail="未找到指定说话人")
    return {"success": True, "message": f"已将 '{req.source_name}' 合并到 '{req.target_name}'"}


@router.post("/speakers/forget")
def forget_speaker(req: ForgetSpeakerRequest):
    if not db.delete_speaker(req.name):
        raise HTTPException(status_code=404, detail="未找到指定说话人")
    return {"success": True, "message": f"已从声纹库中移除 '{req.name}'"}


@router.get("/{task_id}")
def get_task_details(task_id: str):
    task = _require_task(task_id)
    au = task.get("audio_url")
    if au and not os.path.exists(os.path.join(SHORT_DOWNLOADS_DIR, os.path.basename(au))):
        task["audio_url"] = ""
    if task.get("status") == "pending":
        task["queue_position"] = queue_manager.get_queue_position(task_id)
    try:
        paragraphs = db.get_paragraphs_by_podcast(task_id) or []
        if task.get("status") == "completed" and task.get("transcript") and (
            not paragraphs or not isinstance(paragraphs[0].get("sentences"), list)
        ):
            paragraphs = transcriber.cluster_segments_to_paragraphs(task_id, task["transcript"])
            db.delete_paragraphs_by_podcast(task_id)
            db.add_paragraphs(paragraphs)
        task["paragraphs"] = paragraphs
    except Exception:
        task["paragraphs"] = []
    return sanitize_floats(task)


@router.get("/{task_id}/transcript")
def get_task_transcript(task_id: str, format: str = "text"):
    task = _require_task(task_id)
    if task.get("status") not in EXPORTABLE_TASK_STATUSES:
        raise HTTPException(status_code=400, detail="任务尚未完成转录，无法导出转录文本")
    speaker_mappings = task.get("speaker_mappings", {})
    paragraphs = db.get_paragraphs_by_podcast(task_id)
    if format == "json":
        return {"task_id": task_id, "title": task.get("title"), "paragraphs": paragraphs, "speaker_mappings": speaker_mappings}
    items = paragraphs or task.get("transcript", [])
    if not items:
        raise HTTPException(status_code=404, detail="无转录数据")
    resolve = lambda s: speaker_mappings.get(s, s)
    title = task.get("title", "逐字稿")

    if format == "srt":
        from app.utils.formatters import format_srt
        return PlainTextResponse(format_srt(items, resolve), media_type="text/plain", headers={"Content-Disposition": "attachment; filename=transcript.srt"})
    if format == "vtt":
        from app.utils.formatters import format_vtt
        return PlainTextResponse(format_vtt(items, resolve), media_type="text/vtt", headers={"Content-Disposition": "attachment; filename=transcript.vtt"})
    if format in ("markdown", "md"):
        from app.utils.formatters import format_markdown
        return PlainTextResponse(format_markdown(task, items, resolve), media_type="text/markdown; charset=utf-8", headers=_attachment_headers(title, "_逐字稿.md"))
    if format == "docx":
        from app.utils.docx_formatter import generate_transcript_docx
        return StreamingResponse(generate_transcript_docx(task, items, resolve), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers=_attachment_headers(title, "_逐字稿.docx"))
    if format == "pdf":
        from app.utils.pdf_formatter import generate_transcript_pdf
        return Response(content=generate_transcript_pdf(task, items, resolve_speaker=resolve), media_type="application/pdf", headers=_attachment_headers(title, "_逐字稿.pdf"))
    from app.utils.formatters import format_text
    return PlainTextResponse(format_text(items, resolve), media_type="text/plain")


@router.get("/{task_id}/summary/export")
def export_task_summary(task_id: str, format: str = "docx"):
    task = _require_task(task_id)
    if not task.get("summary"):
        raise HTTPException(status_code=400, detail="该任务尚未生成 AI 总结报告，无法导出")
    title = task.get("title", "AI总结")
    if format in ("markdown", "md"):
        return PlainTextResponse(task["summary"], media_type="text/markdown", headers=_attachment_headers(title, "_AI总结.md"))
    if format == "docx":
        from app.utils.docx_formatter import generate_summary_docx
        return StreamingResponse(generate_summary_docx(task), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", headers=_attachment_headers(title, "_AI总结报告.docx"))
    if format == "pdf":
        from app.utils.pdf_formatter import generate_summary_pdf
        return Response(content=generate_summary_pdf(task), media_type="application/pdf", headers=_attachment_headers(title, "_AI总结报告.pdf"))
    raise HTTPException(status_code=400, detail=f"不支持的导出格式: {format}")


@router.post("/{task_id}/qa")
def ask_podcast(task_id: str, req: QARequest):
    from app.core.llm_utils import LLMError
    task = _require_task(task_id)
    if task.get("status") not in ("completed", "transcribed"):
        raise HTTPException(status_code=400, detail="任务尚未转录完成，无法进行问答")
    qa_history = task.get("qa_history") or []
    try:
        answer = answer_podcast_question(task, db.get_paragraphs_by_podcast(task_id), req.question, history=qa_history or req.history)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LLMError as e:
        raise HTTPException(status_code=504 if "timed out" in str(e).lower() else 500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"问答服务处理失败: {e}")
    qa_history.extend([{"role": "user", "content": req.question}, {"role": "assistant", "content": answer}])
    db.update_task_field(task_id, qa_history=qa_history, return_row=False)
    return {"answer": answer, "history": qa_history}


@router.get("/{task_id}/qa")
def get_qa_history(task_id: str):
    return {"history": _require_task(task_id).get("qa_history") or []}


@router.delete("/{task_id}/qa")
def clear_qa_history(task_id: str):
    _require_task(task_id)
    db.update_task_field(task_id, qa_history=[], return_row=False)
    return {"success": True, "message": "问答历史已清空"}


@router.post("")
def create_task(req: CreateTaskRequest):
    urls = [u.strip() for u in re.split(r"[\s,]+", req.url.strip()) if u.strip().startswith("http")]
    if not urls:
        raise HTTPException(status_code=400, detail="未检测到有效的 URL 链接")
    sm = config.get("summary_mode", "local")
    for u in urls:
        validate_url_safety(u)
    if len(urls) > 1:
        ids = [_enqueue_url(u, req.asr_mode, sm)[0] for u in urls]
        res = {"task_id": ids[0], "status": "pending", "is_duplicate": False, "batch_count": len(ids)}
    else:
        tid, st, is_dup = _enqueue_url(urls[0], req.asr_mode, sm)
        res = {"task_id": tid, "status": st, "is_duplicate": is_dup}
    if not res.get("is_duplicate") and (warn := check_low_disk_space()):
        res["warning"] = warn
    return res


@router.post("/batch")
def create_batch_tasks(req: BatchCreateRequest):
    if not req.urls:
        raise HTTPException(status_code=400, detail="URL 列表不能为空")
    if len(req.urls) > 20:
        raise HTTPException(status_code=400, detail="单次批量最多支持 20 个链接")
    sm, created = config.get("summary_mode", "local"), []
    for raw in req.urls:
        u = raw.strip()
        if not u:
            continue
        validate_url_safety(u)
        tid, st, is_dup = _enqueue_url(u, req.asr_mode, sm)
        created.append({"task_id": tid, "url": u, "status": st, "is_duplicate": is_dup})
    res = {"created": sum(1 for c in created if not c["is_duplicate"]), "tasks": created}
    if warn := check_low_disk_space():
        res["warning"] = warn
    return res


@router.delete("/{task_id}")
def delete_task(task_id: str):
    task = _require_task(task_id)
    if task.get("status") in ACTIVE_TASK_STATUSES:
        db.update_task_field(task_id, status="cancelled", progress=100.0, error_message="任务在删除前已被取消。", return_row=False)
    au = task.get("audio_url")
    if au:
        fn = os.path.basename(au)
        shared = any(t.get("id") != task_id and t.get("audio_url") and os.path.basename(t["audio_url"]) == fn for t in db.get_all_tasks())
        if not shared:
            fp = os.path.join(SHORT_DOWNLOADS_DIR, fn)
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except Exception:
                    pass
    return {"success": db.delete_task(task_id)}


@router.post("/{task_id}/cancel")
def cancel_task(task_id: str):
    task = _require_task(task_id)
    if task.get("status") in ACTIVE_TASK_STATUSES:
        db.update_task_field(task_id, status="cancelled", progress=100.0, error_message="任务已被手动取消。", return_row=False)
        return {"success": True, "message": "任务已被手动取消。"}
    return {"success": False, "message": f"当前任务状态为 {task.get('status')}，不可取消。"}


@router.post("/{task_id}/retry")
def retry_task(task_id: str):
    task = _require_task(task_id)
    if task.get("status") not in ("failed", "cancelled"):
        raise HTTPException(status_code=400, detail=f"当前任务状态为 {task.get('status')}，仅支持重试失败或已取消的任务")
    cfg = load_config()
    db.update_task_field(task_id, status="pending", progress=0.0, error_message="", asr_mode=cfg.get("asr_mode", "online"), summary_mode=cfg.get("summary_mode", "online"), return_row=False)
    queue_manager.add_task(task_id, task.get("url", ""))
    return {"success": True, "message": "任务已重新加入队列", "task_id": task_id}


@router.post("/{task_id}/redownload")
def redownload_task_audio(task_id: str, background_tasks: BackgroundTasks):
    task = _require_task(task_id)
    fn = os.path.basename(task["audio_url"]) if task.get("audio_url") else None
    if fn and os.path.exists(os.path.join(SHORT_DOWNLOADS_DIR, fn)):
        return {"success": True, "message": "音频文件已存在，无需重新下载"}
    db.update_task_field(task_id, restoring=True, restore_progress=0.0, return_row=False)

    def do_redownload():
        try:
            local_path, _ = downloader.download_url_audio(task["url"], progress_callback=lambda p: db.update_task_field(task_id, restore_progress=round(p, 1), return_row=False))
            dl_fn = os.path.basename(local_path)
            if fn and dl_fn != fn and os.path.exists(os.path.join(SHORT_DOWNLOADS_DIR, dl_fn)):
                shutil.move(os.path.join(SHORT_DOWNLOADS_DIR, dl_fn), os.path.join(SHORT_DOWNLOADS_DIR, fn))
                dl_fn = fn
            db.update_task_field(task_id, audio_url=f"/audio/{dl_fn}", restoring=False, restore_progress=100.0, return_row=False)
        except Exception:
            db.update_task_field(task_id, restoring=False, restore_progress=0.0, return_row=False)

    background_tasks.add_task(do_redownload)
    return {"success": True, "message": "已在后台启动音频文件下载修复"}


@router.post("/{task_id}/speaker/rename")
def rename_speaker(task_id: str, req: RenameSpeakerRequest):
    task = _require_task(task_id)
    mappings = task.get("speaker_mappings", {})
    mappings[req.speaker_id] = req.new_name
    db.update_task_field(task_id, speaker_mappings=mappings, return_row=False)
    if emb := (task.get("speaker_embeddings") or {}).get(req.speaker_id):
        try:
            db.upsert_speaker(req.new_name, emb)
        except Exception:
            pass
    return {"success": True, "speaker_mappings": mappings}


@router.post("/{task_id}/summary/start")
def start_summary(task_id: str, req: StartSummaryRequest, background_tasks: BackgroundTasks):
    task = _require_task(task_id)
    if task["status"] not in ("completed", "failed", "transcribed"):
        raise HTTPException(status_code=400, detail="任务处于非就绪状态，无法启动总结")

    def run_re_summarize():
        try:
            db.update_task_field(task_id, status="summarizing", progress=80.0, return_row=False)
            rep = summarizer.summarize(task["metadata"], task["transcript"], speaker_mappings=task.get("speaker_mappings"), summary_mode=task.get("summary_mode", "local"), custom_prompt=req.prompt_text if req else None)
            if not rep or rep.startswith("⚠️"):
                db.update_task_field(task_id, status="failed", summary=rep or "", error_message="AI 总结生成失败，请检查模型配置后重试", progress=100.0, return_row=False)
            else:
                db.update_task_field(task_id, status="completed", summary=rep, progress=100.0, return_row=False)
        except Exception as ex:
            db.update_task_field(task_id, status="failed", error_message=str(ex), progress=100.0, return_row=False)

    background_tasks.add_task(run_re_summarize)
    return {"status": "summarizing"}


@router.post("/{task_id}/metadata/refresh")
def refresh_metadata(task_id: str):
    task = _require_task(task_id)
    url = task.get("url")
    if not url or not url.startswith("http"):
        raise HTTPException(status_code=400, detail="本地上传任务没有源链接，无法刷新元数据")
    try:
        new_meta = downloader.parse_metadata(url)
        merged = {**(task.get("metadata") or {}), **{k: v for k, v in new_meta.items() if v is not None}}
        updated = db.update_task_field(
            task_id, metadata=merged,
            title=new_meta.get("title", task.get("title")),
            podcast_name=new_meta.get("podcast_name", task.get("podcast_name")),
            image_url=new_meta.get("image_url", task.get("image_url")),
        )
        return {"success": True, "task": {k: updated.get(k) for k in ("id", "url", "asr_mode", "summary_mode", "title", "podcast_name", "status", "progress", "error_message", "created_at", "image_url", "metadata", "audio_url")}}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"刷新元数据失败: {e}")


@upload_router.post("")
def upload_audio(file: UploadFile = File(...), asr_mode: str = Form("local")):
    if not file.filename:
        raise HTTPException(status_code=400, detail="上传文件缺少有效文件名")
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"):
        raise HTTPException(status_code=400, detail="不支持的音频格式。仅支持 mp3, wav, m4a, aac, flac, ogg 等格式。")
    task_id = str(uuid.uuid4())
    local_path = os.path.join(SHORT_DOWNLOADS_DIR, f"uploaded_{task_id}{ext}")
    try:
        with open(local_path, "wb") as buf:
            shutil.copyfileobj(file.file, buf)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"保存上传音频文件失败: {e}")

    db.add_task(task_id, local_path, asr_mode=asr_mode, summary_mode=config.get("summary_mode", "local"))
    name = os.path.splitext(file.filename)[0]
    db.update_task_field(task_id, title=name, podcast_name="本地导入", metadata={"title": name, "podcast_name": "本地导入", "shownotes": "用户上传的本地音频文件，完全离线处理。", "like_count": 0, "comment_count": 0, "comments": [], "source": "local"}, return_row=False)
    queue_manager.add_task(task_id, local_path)
    res = {"task_id": task_id, "status": "pending"}
    if warn := check_low_disk_space():
        res["warning"] = warn
    return res

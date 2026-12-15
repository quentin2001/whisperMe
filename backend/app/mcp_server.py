"""MCP Server for whisperMe — exposes podcast tools, resources, and prompts to AI Agents."""
import json
import uuid
from mcp.server.fastmcp import FastMCP
from app.config import config, ACTIVE_TASK_STATUSES, EXPORTABLE_TASK_STATUSES
from app.database import db
from app.core.network import validate_url_safety
from app.core.qa_service import answer_podcast_question
from app.utils.formatters import format_markdown, format_srt, format_text, format_vtt

mcp = FastMCP(
    "whisperMe",
    instructions="AI播客转录与知识提炼工具。支持播客下载、转录、说话人识别、AI总结和问答。",
)


@mcp.tool()
def list_tasks(status: str = None, limit: int = 50) -> str:
    """列出播客任务列表。"""
    tasks = db.get_all_tasks()
    if status:
        tasks = [t for t in tasks if t.get("status") == status]
    result = [
        {
            "id": t.get("id"),
            "title": t.get("title"),
            "podcast_name": t.get("podcast_name"),
            "status": t.get("status"),
            "created_at": t.get("created_at"),
        }
        for t in tasks[:limit]
    ]
    return json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool()
def get_task(task_id: str) -> str:
    """获取播客任务详情，包含段落、摘要和说话人信息。"""
    task = db.get_task(task_id)
    if not task:
        return json.dumps({"error": "未找到该任务"}, ensure_ascii=False)
    task["paragraphs"] = db.get_paragraphs_by_podcast(task_id) or []
    task.pop("speaker_embeddings", None)
    return json.dumps(task, ensure_ascii=False, indent=2, default=str)


@mcp.tool()
def create_task(url: str) -> str:
    """创建新的播客转录任务（强制 SSRF 校验并去重）。"""
    from app.core.queue_manager import queue_manager

    try:
        safe_url = validate_url_safety(url)
    except ValueError as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

    existing = db.get_task_by_url(safe_url)
    if existing and existing.get("status") in ACTIVE_TASK_STATUSES:
        return json.dumps({"task_id": existing["id"], "status": existing["status"], "deduplicated": True}, ensure_ascii=False)

    task_id = str(uuid.uuid4())
    db.add_task(task_id, safe_url, asr_mode=config.get("asr_mode", "online"), summary_mode=config.get("summary_mode", "online"))
    queue_manager.add_task(task_id, safe_url)
    return json.dumps({"task_id": task_id, "status": "pending"}, ensure_ascii=False)


@mcp.tool()
def export_transcript(task_id: str, format: str = "markdown") -> str:
    """导出指定任务的逐字稿。format: markdown / srt / vtt / text。"""
    task = db.get_task(task_id)
    if not task:
        return "错误：未找到该任务"
    if task.get("status") not in EXPORTABLE_TASK_STATUSES:
        return f"错误：任务尚未完成转录（当前状态: {task.get('status')}）"

    paragraphs = db.get_paragraphs_by_podcast(task_id)
    items = paragraphs if paragraphs else (task.get("transcript") or [])
    if not items:
        return "错误：该任务无转录内容"

    mappings = task.get("speaker_mappings") or {}
    resolve = lambda s: mappings.get(s, s) or "发言人"
    fmt = format.lower()
    if fmt == "srt":
        return format_srt(items, resolve)
    if fmt == "vtt":
        return format_vtt(items, resolve)
    if fmt == "text":
        return format_text(items, resolve)
    return format_markdown(task, items, resolve)


@mcp.tool()
def search_tasks(query: str) -> str:
    """按关键词搜索播客任务标题、播客名与转录摘要。"""
    q = (query or "").strip().lower()
    if not q:
        return "[]"
    matches = []
    for t in db.get_all_tasks():
        if q in (t.get("title") or "").lower() or q in (t.get("podcast_name") or "").lower():
            matches.append({"id": t.get("id"), "title": t.get("title"), "podcast_name": t.get("podcast_name"), "status": t.get("status")})
    return json.dumps(matches[:30], ensure_ascii=False, indent=2)


@mcp.tool()
def ask_podcast(task_id: str, question: str) -> str:
    """基于指定播客转录内容进行 AI 问答。"""
    task = db.get_task(task_id)
    if not task:
        return "错误：未找到该任务"
    if task.get("status") not in ("completed", "transcribed"):
        return f"错误：任务尚未完成转录（当前状态: {task.get('status')}）"
    paragraphs = db.get_paragraphs_by_podcast(task_id)
    try:
        return answer_podcast_question(task, paragraphs, question)
    except Exception as e:
        return f"问答失败: {e}"


@mcp.tool()
def get_system_status() -> str:
    """获取系统状态（CPU、内存、GPU、队列等性能指标）。"""
    import psutil

    mem = psutil.virtual_memory()
    status = {
        "cpu_percent": psutil.cpu_percent(interval=0.2),
        "memory": {
            "total_gb": round(mem.total / (1024 ** 3), 1),
            "used_gb": round(mem.used / (1024 ** 3), 1),
            "percent": mem.percent,
        },
    }
    try:
        import torch
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            status["gpu"] = {
                "name": torch.cuda.get_device_name(0),
                "memory_total_gb": round(props.total_memory / (1024 ** 3), 1),
                "memory_used_gb": round(torch.cuda.memory_allocated(0) / (1024 ** 3), 1),
            }
    except Exception:
        status["gpu"] = "不可用"

    tasks = db.get_all_tasks()
    status["queue"] = {
        "pending": sum(1 for t in tasks if t.get("status") == "pending"),
        "processing": sum(1 for t in tasks if t.get("status") in ACTIVE_TASK_STATUSES and t.get("status") != "pending"),
        "completed": sum(1 for t in tasks if t.get("status") == "completed"),
        "total": len(tasks),
    }
    return json.dumps(status, ensure_ascii=False, indent=2)


@mcp.tool()
def get_config() -> str:
    """获取当前系统配置（API密钥已脱敏）。"""
    safe_cfg = {
        k: ("***" if v else "") if any(s in k.lower() for s in ("key", "token", "secret", "password")) else v
        for k, v in dict(config).items()
    }
    return json.dumps(safe_cfg, ensure_ascii=False, indent=2)


@mcp.resource("whisperme://tasks")
def resource_tasks() -> str:
    return list_tasks()


@mcp.resource("whisperme://tasks/{task_id}")
def resource_task_detail(task_id: str) -> str:
    return get_task(task_id)


@mcp.resource("whisperme://speakers")
def resource_speakers() -> str:
    return json.dumps(db.get_all_speakers(), ensure_ascii=False, indent=2, default=str)


@mcp.prompt()
def summarize_podcast_prompt(task_id: str) -> str:
    return f"请读取 whisperme://tasks/{task_id} 的转录内容并提炼核心观点、金句与行动建议。"

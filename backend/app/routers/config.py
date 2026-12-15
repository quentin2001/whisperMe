import os
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import app.config as app_config
from app.config import config, save_config, load_config as load_config_dict
from app.core.network import get_http_client, validate_url_safety
from app.core.prompt_manager import (
    load_prompt, save_prompt, get_templates, get_template_prompt,
    save_custom_template, delete_custom_template, save_template_order,
)
from app.core.notifier import PodcastNotifier

router = APIRouter(prefix="/api", tags=["config"])


class UpdateConfigRequest(BaseModel):
    ffmpeg_path: Optional[str] = None
    ffmpeg_bin_dir: Optional[str] = None
    local_whisper_model_path: Optional[str] = None
    hf_token: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: Optional[str] = None
    smtp_server: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_sender: Optional[str] = None
    notification_email: Optional[str] = None
    enable_win_notification: Optional[bool] = None
    enable_email_notification: Optional[bool] = None
    asr_mode: Optional[str] = None
    online_asr_provider: Optional[str] = None
    online_api_key: Optional[str] = None
    online_base_url: Optional[str] = None
    online_model: Optional[str] = None
    custom_asr_endpoint: Optional[str] = None
    custom_asr_method: Optional[str] = None
    custom_asr_headers: Optional[str] = None
    custom_asr_body_template: Optional[str] = None
    custom_asr_response_jsonpath: Optional[str] = None
    custom_asr_timestamp_jsonpath: Optional[str] = None
    custom_asr_audio_format: Optional[str] = None
    custom_asr_chunk_duration: Optional[int] = None
    summary_mode: Optional[str] = None
    online_summary_api_key: Optional[str] = None
    online_summary_base_url: Optional[str] = None
    online_summary_model: Optional[str] = None
    enable_llm_semantic_sewing: Optional[bool] = None
    webhook_url: Optional[str] = None
    custom_storage_dir: Optional[str] = None
    language: Optional[str] = None
    enable_autostart_windows: Optional[bool] = None
    enable_speaker_inference: Optional[bool] = None
    local_whisper_model_size: Optional[str] = None
    local_model_idle_timeout: Optional[int] = None
    enable_auto_cleanup: Optional[bool] = None
    cleanup_threshold_days: Optional[int] = None
    max_concurrent_tasks: Optional[int] = None
    preload_models: Optional[bool] = None
    use_mp3_chunks: Optional[bool] = None
    use_hf_mirror: Optional[bool] = None


class TestConfigRequest(BaseModel):
    api_key: str = ""
    base_url: str = ""
    model: str = ""


def _probe_openai_endpoint(req: TestConfigRequest, is_asr: bool = False) -> dict:
    try:
        base = validate_url_safety(req.base_url)
        test_url = base.rstrip("/") if (is_asr and "mimo" in base.lower()) else (base.rstrip("/") + "/models")
        headers = {"Authorization": f"Bearer {req.api_key}"} if req.api_key else {}
        resp = get_http_client(True, True).get(test_url, headers=headers, timeout=5.0)
        if resp.status_code in (200, 401, 403, 404):
            return {"success": True, "message": "连接成功"}
        return {"success": False, "message": f"服务器返回异常状态码: {resp.status_code}"}
    except Exception as e:
        return {"success": False, "message": f"连接失败: {e}"}


@router.post("/config/test/asr")
def test_asr_connection(req: TestConfigRequest):
    return _probe_openai_endpoint(req, is_asr=True)


@router.post("/config/test/llm")
def test_llm_connection(req: TestConfigRequest):
    return _probe_openai_endpoint(req, is_asr=False)


class TestLocalAsrRequest(BaseModel):
    model_path: str


@router.post("/config/test/local_asr")
def test_local_asr_connection(req: TestLocalAsrRequest):
    try:
        path = req.model_path.strip()
        if path and not os.path.isabs(path):
            return {"success": False, "message": "错误：必须使用绝对路径（例如 E:\\Projects\\whisperMe\\models\\funasr），不支持相对路径。"}
        try:
            import funasr, torch  # noqa: F401
        except ImportError:
            return {"success": False, "message": "依赖缺失：未能加载 FunASR 或 PyTorch。"}
        if not path:
            return {"success": True, "message": "提示：路径为空。首次转录时将自动下载模型。"}
        if not os.path.exists(path):
            return {"success": False, "message": f"错误：未在您的电脑上找到该目录 ({path})"}
        ms_dir = os.path.join(path, "iic", "speech_paraformer-large-vad-punc_asr_nat-zh-cn-16k-common-vocab8404-pytorch")
        has_config = any(os.path.exists(os.path.join(path, f)) for f in ("config.yaml", "config.json", "model.onnx")) or any(
            os.path.exists(os.path.join(ms_dir, f)) for f in ("configuration.json", "config.yaml")
        )
        if not has_config:
            return {"success": False, "message": "错误：目录已找到，但里面似乎没有模型文件 (缺少 config.yaml/json)"}
        return {"success": True, "message": "本地环境一切正常，模型路径有效！"}
    except Exception as e:
        return {"success": False, "message": f"测试异常: {e}"}


@router.get("/config")
def get_global_config():
    return load_config_dict()


@router.get("/asr-providers")
def list_asr_providers():
    from app.core.asr_providers import list_providers
    return list_providers()


@router.post("/config")
def update_global_config(req: UpdateConfigRequest):
    new_cfg = {**load_config_dict(), **{k: v for k, v in req.model_dump().items() if v is not None}}
    save_config(new_cfg)
    config.update(new_cfg)

    new_token = new_cfg.get("hf_token", "").strip()
    app_config.HF_TOKEN = new_token
    import app.core.transcriber as tr_mod
    tr_mod.HF_TOKEN = new_token

    new_ffmpeg = new_cfg.get("ffmpeg_path", "").strip()
    if new_ffmpeg:
        app_config.FFMPEG_PATH, app_config.FFMPEG_BIN_DIR = new_ffmpeg, new_cfg.get("ffmpeg_bin_dir", "").strip()
    else:
        from app.core.ffmpeg import find_ffmpeg, find_ffmpeg_dir
        app_config.FFMPEG_PATH, app_config.FFMPEG_BIN_DIR = find_ffmpeg() or "", find_ffmpeg_dir() or ""

    endpoint = "https://hf-mirror.com" if new_cfg.get("use_hf_mirror", not (new_token and len(new_token) >= 30)) else "https://huggingface.co"
    os.environ["HF_ENDPOINT"] = endpoint
    try:
        import huggingface_hub.constants as hf_const
        hf_const.ENDPOINT = endpoint
        hf_const.HUGGINGFACE_CO_URL_TEMPLATE = f"{endpoint}/{{repo_id}}/resolve/{{revision}}/{{filename}}"
    except Exception:
        pass

    import app.core.notifier as notifier_mod
    notifier_mod.notifier = PodcastNotifier()
    return {"success": True}


@router.get("/prompt")
def get_prompt():
    return load_prompt()


@router.post("/prompt")
def set_prompt(req: dict):
    save_prompt(req)
    return {"status": "ok"}


@router.get("/settings/hf-token-status")
def get_hf_token_status():
    token = config.get("hf_token", "").strip()
    if not token or len(token) < 30:
        return {"status": "missing", "message": "未配置 HuggingFace Token"}
    try:
        resp = get_http_client(True, False).get("https://hf-mirror.com/api/whoami-v2", headers={"Authorization": f"Bearer {token}"}, timeout=10.0)
        if resp.status_code == 200:
            return {"status": "valid", "username": resp.json().get("name", "unknown")}
        return {"status": "invalid", "message": "Token 无效或已过期"} if resp.status_code == 401 else {"status": "unknown", "message": f"验证失败 (HTTP {resp.status_code})"}
    except Exception as e:
        return {"status": "unknown", "message": f"无法验证（网络异常）: {str(e)[:80]}"}


@router.get("/prompt/templates")
def list_prompt_templates():
    return get_templates()


@router.get("/prompt/template/{template_id}")
def get_prompt_template(template_id: str):
    prompt = get_template_prompt(template_id)
    if prompt is None:
        raise HTTPException(status_code=404, detail=f"模板 '{template_id}' 不存在")
    return {"id": template_id, "prompt": prompt}


class CustomTemplateRequest(BaseModel):
    id: str = ""
    name: str
    description: str = ""
    prompt: str


@router.post("/prompt/template")
def save_template(req: CustomTemplateRequest):
    try:
        return {"status": "ok", "id": save_custom_template(req.id, req.name, req.description, req.prompt)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/prompt/template/{template_id}")
def delete_template(template_id: str):
    if not delete_custom_template(template_id):
        raise HTTPException(status_code=404, detail="Template not found or could not be deleted")
    return {"status": "ok"}


@router.post("/prompt/templates/reorder")
def reorder_templates(req: dict):
    save_template_order(req.get("order", []))
    return {"status": "ok"}

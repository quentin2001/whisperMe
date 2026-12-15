import os
import sys
import io
import json
import ctypes
from pathlib import Path

# NumPy 2.0 compatibility patch is applied lazily in transcriber/speaker when numpy is actually loaded.

# ==================== 🛡️ 钢铁防御层 1：强行重写控制台物理输出流 ====================
# 仅在编码不是 UTF-8 时替换，避免破坏 pytest 等工具的输出捕获机制
if hasattr(sys.stdout, "buffer") and getattr(sys.stdout, "encoding", "").lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='ignore')
if hasattr(sys.stderr, "buffer") and getattr(sys.stderr, "encoding", "").lower() != "utf-8":
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='ignore')
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# 基础目录定义
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
DATA_DIR = PROJECT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE_PATH = DATA_DIR / "config.json"

# ==================== 🔄 自动结构升级 (Auto-Migration) ====================
for _old_name in ("config.json", "prompt.json", "whisperMe.db", "whisperMe.db-shm", "whisperMe.db-wal", "whisperMe.db.bak"):
    _old_p, _new_p = PROJECT_DIR / _old_name, DATA_DIR / _old_name
    if _old_p.exists() and not _new_p.exists():
        try:
            import shutil
            shutil.move(str(_old_p), str(_new_p))
        except Exception:
            pass

def get_short_path_name(long_name_path):
    try:
        long_name = str(long_name_path)
        if sys.platform != "win32":
            return long_name
        buf = ctypes.create_unicode_buffer(1024)
        return buf.value.replace("\\", "/") if ctypes.windll.kernel32.GetShortPathNameW(long_name, buf, 1024) else long_name
    except Exception:
        return str(long_name_path)

# ==================== Pydantic 配置模型校验 ====================
from pydantic import BaseModel, Field

class AppConfigModel(BaseModel):
    ffmpeg_path: str = ""
    ffmpeg_bin_dir: str = ""
    local_whisper_model_path: str = str((PROJECT_DIR / "models" / "funasr").resolve()).replace("\\", "/")
    local_whisper_model_size: str = "large-v3-turbo"
    local_model_idle_timeout: int = 300
    hf_token: str = ""
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b-instruct"
    smtp_server: str = "smtp.qq.com"
    smtp_port: int = 465
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_sender: str = ""
    notification_email: str = ""
    enable_win_notification: bool = True
    enable_email_notification: bool = False
    asr_mode: str = "online"
    online_asr_provider: str = "mimo"
    online_api_key: str = ""
    online_base_url: str = Field(default="")
    online_model: str = Field(default="")
    custom_asr_endpoint: str = ""
    custom_asr_method: str = "POST"
    custom_asr_headers: str = "{}"
    custom_asr_body_template: str = ""
    custom_asr_response_jsonpath: str = "$.data.text"
    custom_asr_timestamp_jsonpath: str = ""
    custom_asr_audio_format: str = "mp3"
    custom_asr_chunk_duration: int = 60
    summary_mode: str = "online"
    online_summary_api_key: str = ""
    online_summary_base_url: str = Field(default="")
    online_summary_model: str = Field(default="")
    enable_llm_semantic_sewing: bool = False
    webhook_url: str = ""
    custom_storage_dir: str = ""
    language: str = "en"
    enable_autostart_windows: bool = False
    enable_auto_cleanup: bool = False
    cleanup_threshold_days: int = 30
    max_concurrent_tasks: int = 0  # 0 = 自动检测 GPU 显存决定，1 = 串行，2+ = 并行
    enable_speaker_inference: bool = False
    preload_models: bool = True
    use_mp3_chunks: bool = False
    use_hf_mirror: bool = True

def load_config() -> dict:
    default_config = AppConfigModel().model_dump()
    if not CONFIG_FILE_PATH.exists():
        CONFIG_FILE_PATH.write_text(json.dumps(default_config, ensure_ascii=False, indent=2), encoding="utf-8")
        return default_config
    try:
        loaded = json.loads(CONFIG_FILE_PATH.read_text(encoding="utf-8"))
        if not loaded.get("local_whisper_model_path"):
            loaded["local_whisper_model_path"] = str((PROJECT_DIR / "models" / "funasr").resolve()).replace("\\", "/")
        if "online_asr_provider" not in loaded:
            base_url = loaded.get("online_base_url", "")
            loaded["online_asr_provider"] = "openai" if "openai.com" in base_url else "mimo"
        validated_dict = AppConfigModel.model_validate(loaded).model_dump()
        if len(loaded) != len(validated_dict):
            CONFIG_FILE_PATH.write_text(json.dumps(validated_dict, ensure_ascii=False, indent=2), encoding="utf-8")
        return validated_dict
    except Exception as e:
        print(f"⚠️ [CONFIG] 配置文件解析异常，将使用默认配置: {e}")
        return default_config

def save_config(new_config: dict):
    try:
        data = AppConfigModel.model_validate(new_config).model_dump()
    except Exception as e:
        print(f"❌ [CONFIG] 配置文件校验并保存失败: {e}")
        data = new_config
    CONFIG_FILE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

config = load_config()

venv_base = BACKEND_DIR / "venv"
if not venv_base.exists():
    venv_base = PROJECT_DIR / "venv"
if sys.platform == "win32":
    _site_packages = venv_base / "Lib" / "site-packages"
else:
    import glob as _glob
    _matches = list(_glob.glob(str(venv_base / "lib" / "python*" / "site-packages")))
    _site_packages = Path(_matches[0]) if _matches else venv_base / "lib" / "site-packages"
for _nv in ("cublas", "cudnn"):
    _nv_bin = _site_packages / "nvidia" / _nv / "bin"
    if _nv_bin.exists():
        os.environ["PATH"] = str(_nv_bin) + os.pathsep + os.environ["PATH"]

# ==================== 🛡️ 钢铁防御层 3：构建本地沙盒和 HF 镜像 ====================
CUSTOM_STORAGE_DIR = config.get("custom_storage_dir", "").strip()
storage_base = Path(CUSTOM_STORAGE_DIR) if CUSTOM_STORAGE_DIR and Path(CUSTOM_STORAGE_DIR).exists() else DATA_DIR
DOWNLOADS_DIR = storage_base / "downloads"
TRANSCRIPTS_DIR = storage_base / "transcripts"
TEMP_SANDBOX_DIR = storage_base / "temp_sandbox"
HF_CACHE_DIR = storage_base / "models" / "huggingface"
for _d in (DOWNLOADS_DIR, TRANSCRIPTS_DIR, TEMP_SANDBOX_DIR, HF_CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

SHORT_TEMP_DIR = get_short_path_name(TEMP_SANDBOX_DIR)
SHORT_HF_CACHE_DIR = get_short_path_name(HF_CACHE_DIR)
_tmp_val = SHORT_TEMP_DIR if sys.platform == "win32" else str(TEMP_SANDBOX_DIR)
os.environ["TEMP"] = os.environ["TMP"] = _tmp_val

def is_china_region():
    try:
        if sys.platform == "win32":
            return ctypes.windll.kernel32.GetUserDefaultUILanguage() in (0x0804, 0x0404, 0x0c04, 0x1004, 0x1404)
        import locale
        loc = locale.getdefaultlocale()
        return bool(loc and loc[0] and "CN" in loc[0])
    except Exception:
        return False

use_hf_mirror = config.get("use_hf_mirror", is_china_region())
HF_TOKEN = config.get("hf_token", "").strip()
os.environ.update({
    "HF_HOME": SHORT_HF_CACHE_DIR,
    "HF_HUB_CACHE": SHORT_HF_CACHE_DIR,
    "HF_ASSETS_CACHE": SHORT_HF_CACHE_DIR,
    "XDG_CACHE_HOME": SHORT_HF_CACHE_DIR,
    "HF_HUB_DISABLE_SYMLINKS_WARNING": "True",
    "HF_ENDPOINT": os.environ.get("HF_ENDPOINT") or ("https://hf-mirror.com" if use_hf_mirror else "https://huggingface.co"),
})
if HF_TOKEN:
    os.environ["HF_TOKEN"] = HF_TOKEN

from app.core.ffmpeg import find_ffmpeg, find_ffmpeg_dir
FFMPEG_PATH = config.get("ffmpeg_path") or ""
FFMPEG_BIN_DIR = config.get("ffmpeg_bin_dir") or ""
if not FFMPEG_PATH or not os.path.isfile(FFMPEG_PATH):
    if _auto_ffmpeg := find_ffmpeg():
        FFMPEG_PATH = _auto_ffmpeg
        FFMPEG_BIN_DIR = find_ffmpeg_dir() or ""
        config["ffmpeg_path"], config["ffmpeg_bin_dir"] = FFMPEG_PATH, FFMPEG_BIN_DIR

LOCAL_WHISPER_MODEL_PATH = config.get("local_whisper_model_path")
OLLAMA_URL = config.get("ollama_url", "http://localhost:11434")
OLLAMA_MODEL = config.get("ollama_model", "qwen2.5:7b-instruct")
SUMMARY_MODE = config.get("summary_mode", "online")
ONLINE_SUMMARY_API_KEY = config.get("online_summary_api_key", "").strip()
ONLINE_SUMMARY_BASE_URL = config.get("online_summary_base_url", "").strip()
ONLINE_SUMMARY_MODEL = config.get("online_summary_model", "").strip()
SHORT_LOCAL_WHISPER_MODEL_PATH = get_short_path_name(LOCAL_WHISPER_MODEL_PATH)
SHORT_DOWNLOADS_DIR = get_short_path_name(DOWNLOADS_DIR)
SHORT_TRANSCRIPTS_DIR = get_short_path_name(TRANSCRIPTS_DIR)
STORAGE_BASE = storage_base

ACTIVE_TASK_STATUSES = ("pending", "downloading", "diarizing", "transcribing", "summarizing")
EXPORTABLE_TASK_STATUSES = ("completed", "transcribed", "summarizing")

_VERSION_FILE = PROJECT_DIR / "VERSION"
CURRENT_VERSION = _VERSION_FILE.read_text(encoding="utf-8").strip() if _VERSION_FILE.exists() else "1.0.3"


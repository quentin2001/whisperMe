import json
import time
from pathlib import Path
from app.config import DATA_DIR

PROMPT_FILE = DATA_DIR / "prompt.json"
_ASSETS_PROMPTS_DIR = Path(__file__).resolve().parents[1] / "assets" / "prompts"


def _load_asset(name: str) -> str:
    return (_ASSETS_PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


DEFAULT_PROMPT = _load_asset("standard")

BUILTIN_TEMPLATES = {
    "standard": {"name": "标准分析", "name_en": "Standard Analysis", "description": "均衡全景：全景速览、多议题拆解、发言人博弈、金句索引与舆情分析", "description_en": "Balanced overview: full summary, viewpoint breakdown, speaker dynamics, quotes, and sentiments", "prompt": DEFAULT_PROMPT},
    "concise": {"name": "精简速览", "name_en": "Concise Brief", "description": "1分钟电梯速读：3大核心洞见、高光金句、行动建议与收听决策", "description_en": "1-min quick brief: 3 key insights, top quotes, action guides, and decision rating", "prompt": _load_asset("concise")},
    "deep": {"name": "深度研报", "name_en": "Deep Analysis", "description": "智库研报级：底层假设、论证逻辑链、认知博弈、批判性盲区与概念图谱", "description_en": "Deep intelligence: underlying assumptions, argument chains, critical blindspots, and concept graph", "prompt": _load_asset("deep")},
}


def load_prompt() -> dict:
    """Load prompt.json with defaults and legacy base_prompt+action_prompt migration."""
    default_data = {"prompt": DEFAULT_PROMPT, "default_template_id": "standard", "template_order": ["standard", "concise", "deep"]}
    if not PROMPT_FILE.exists():
        try:
            PROMPT_FILE.write_text(json.dumps(default_data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        return default_data
    try:
        data = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))
        migrated = False
        if not data.get("prompt") and ("base_prompt" in data or "action_prompt" in data):
            data["prompt"] = f"{data.get('base_prompt', '')}\n\n{{{{PODCAST_DATA}}}}\n\n{data.get('action_prompt', '')}"
            migrated = True
        data["prompt"] = data.get("prompt") or DEFAULT_PROMPT
        data.setdefault("default_template_id", "standard")
        data.setdefault("template_order", ["standard", "concise", "deep"])
        if data["default_template_id"] not in BUILTIN_TEMPLATES and data["default_template_id"] not in data.get("custom_templates", {}):
            data["default_template_id"] = "standard"
            migrated = True
        if migrated:
            PROMPT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data
    except Exception:
        return default_data


def save_prompt(data: dict) -> None:
    existing = load_prompt()
    for key in ("custom_templates", "default_template_id", "template_order"):
        if key not in data and key in existing:
            data[key] = existing[key]
    did = data.get("default_template_id", "standard")
    if did != "standard" and did in BUILTIN_TEMPLATES and data.get("prompt") == BUILTIN_TEMPLATES[did]["prompt"]:
        data["prompt"] = existing.get("prompt", DEFAULT_PROMPT)
    PROMPT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_template_order(order: list) -> None:
    data = load_prompt()
    data["template_order"] = order
    save_prompt(data)


def get_templates() -> dict:
    data = load_prompt()
    custom, default_id, order = data.get("custom_templates", {}), data.get("default_template_id", "standard"), data.get("template_order", [])
    all_tpls = {
        tid: {"name": t["name"], "name_en": t["name_en"], "description": t["description"], "description_en": t["description_en"], "is_builtin": True, "is_default": tid == default_id}
        for tid, t in BUILTIN_TEMPLATES.items()
    }
    for tid, t in custom.items():
        name = t.get("name", "Custom")
        desc = t.get("description", "")
        all_tpls[tid] = {"name": name, "name_en": t.get("name_en", name), "description": desc, "description_en": t.get("description_en", desc), "is_builtin": False, "is_default": tid == default_id}
    ordered = {tid: all_tpls[tid] for tid in order if tid in all_tpls}
    for tid, t in all_tpls.items():
        ordered.setdefault(tid, t)
    return ordered


def get_template_prompt(template_id: str) -> str | None:
    data = load_prompt()
    custom = data.get("custom_templates", {})
    if template_id in custom:
        return custom[template_id].get("prompt")
    if template_id == "standard":
        return data["prompt"] if data.get("prompt") and data["prompt"].strip() else BUILTIN_TEMPLATES["standard"]["prompt"]
    return BUILTIN_TEMPLATES[template_id]["prompt"] if template_id in BUILTIN_TEMPLATES else None


def save_custom_template(template_id: str, name: str, description: str, prompt: str) -> str:
    if template_id in BUILTIN_TEMPLATES:
        raise ValueError("Cannot overwrite builtin templates")
    data = load_prompt()
    tid = template_id or f"custom_{int(time.time() * 1000)}"
    data.setdefault("custom_templates", {})[tid] = {"id": tid, "name": name, "name_en": name, "description": description, "description_en": description, "prompt": prompt}
    save_prompt(data)
    return tid


def delete_custom_template(template_id: str) -> bool:
    if template_id in BUILTIN_TEMPLATES:
        return False
    data = load_prompt()
    custom = data.get("custom_templates", {})
    if template_id in custom:
        del custom[template_id]
        if data.get("default_template_id") == template_id:
            data["default_template_id"] = "standard"
        save_prompt(data)
        return True
    return False

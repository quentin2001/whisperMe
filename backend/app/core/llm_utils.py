"""Shared LLM calling utility for boards, Q&A, and MCP tools."""
import threading
from app.config import config
from app.core import logger
from app.core.network import doh_dns_bypass, get_http_client

print = logger.info

_local_concurrency = config.get("max_local_llm_concurrency", 1)
local_llm_semaphore = threading.Semaphore(_local_concurrency)


class LLMError(Exception):
    pass


def _is_local_url(url: str) -> bool:
    clean = url.lower()
    return any(h in clean for h in ("127.0.0.1", "localhost", "0.0.0.0", "::1", ".local"))


def _post_llm(api_url: str, payload: dict, headers: dict, timeout: float, trust_env: bool) -> str:
    resp = get_http_client(trust_env=trust_env).post(api_url, json=payload, headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def _execute_llm_call(api_url: str, payload: dict, headers: dict, timeout: float, label: str) -> str:
    if _is_local_url(api_url):
        try:
            return _post_llm(api_url, payload, headers, timeout, True)
        except Exception as e_local:
            print(f"❌ [LOG] {label} 本地 LLM 请求失败: {e_local}")
            if "timed out" in str(e_local).lower():
                raise LLMError(f"本地 LLM 推理超时 ({int(timeout)}秒)，建议检查本地大模型服务响应速度或减小问答文本上下文")
            raise LLMError(f"本地 LLM 服务错误 (code Unknown): {e_local}")

    try:
        return _post_llm(api_url, payload, headers, timeout, True)
    except Exception as e_proxy:
        print(f"⚠️ [LOG] {label} 代理请求失败: {e_proxy}。尝试直连...")

    try:
        with doh_dns_bypass(api_url):
            return _post_llm(api_url, payload, headers, timeout, False)
    except Exception as e_doh:
        print(f"❌ [LOG] {label} 直连(DoH DNS 绕过)请求失败: {e_doh}")
        raise LLMError(f"LLM API error (code Unknown): {e_doh}")


def call_llm(prompt: str, system_prompt: str = None, summary_mode: str = None, label: str = "LLM调用",
             temperature: float = 0.1, timeout: float = 120.0, max_tokens: int = None) -> str:
    """Call the configured LLM (local Ollama or online OpenAI-compatible API) with proxy -> DoH fallback."""
    summary_mode = summary_mode or config.get("summary_mode", "local")
    headers = {"Content-Type": "application/json"}
    if summary_mode == "online":
        api_key = config.get("online_summary_api_key", "").strip()
        base_url = config.get("online_summary_base_url", "https://api.openai.com/v1").strip()
        target_model = config.get("online_summary_model", "gpt-4o-mini").strip()
        api_url = f"{base_url.rstrip('/')}/chat/completions"
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
    else:
        base_url = config.get("ollama_url", "http://localhost:11434").strip().rstrip("/")
        target_model = config.get("ollama_model", "qwen2.5:7b-instruct").strip()
        if not base_url.endswith(("/v1", "/api")):
            base_url += "/v1"
        api_url = f"{base_url}/chat/completions"

    messages = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + [{"role": "user", "content": prompt}]
    effective_max_tokens = (2048 if summary_mode != "online" else 8192) if max_tokens is None else max_tokens
    payload = {"model": target_model, "messages": messages, "stream": False, "temperature": temperature, "max_tokens": effective_max_tokens}

    if summary_mode != "online":
        with local_llm_semaphore:
            return _execute_llm_call(api_url, payload, headers, timeout, label)
    return _execute_llm_call(api_url, payload, headers, timeout, label)

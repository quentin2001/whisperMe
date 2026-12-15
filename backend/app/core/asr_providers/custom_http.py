"""Custom HTTP JSONPath ASR Provider with safe concurrency and template validation."""
import json
from app.config import config
from app.core.asr_providers.base import ASRProvider
from app.core.network import safe_httpx_request


def _extract_jsonpath(data, expr: str):
    if not expr or not expr.startswith("$."):
        return None
    cur = data
    for key in expr[2:].split("."):
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        elif isinstance(cur, list) and key.isdigit() and int(key) < len(cur):
            cur = cur[int(key)]
        else:
            return None
    return cur


class CustomHTTPProvider(ASRProvider):
    def get_display_name(self) -> str:
        return "Custom HTTP ASR"

    def transcribe(self, wav_path: str, diarization_segments: list[dict], progress_callback=None) -> list[dict]:
        endpoint = config.get("custom_asr_endpoint", "").strip()
        if not endpoint:
            raise ValueError("未配置自定义 ASR Endpoint，请在设置中填写。")
        method = (config.get("custom_asr_method") or "POST").upper()
        try:
            headers = json.loads(config.get("custom_asr_headers") or "{}")
            if not isinstance(headers, dict):
                headers = {}
        except Exception:
            headers = {}

        body_tpl = config.get("custom_asr_body_template") or ""
        resp_path = config.get("custom_asr_response_jsonpath") or "$.data.text"
        ts_path = config.get("custom_asr_timestamp_jsonpath") or ""
        fmt = (config.get("custom_asr_audio_format") or "mp3").lower()
        ext = "wav" if fmt == "wav" else "mp3"
        chunk_dur = max(10, int(config.get("custom_asr_chunk_duration") or 60))
        max_workers = max(1, int(config.get("max_concurrent_tasks") or 2))

        def _worker(idx: int, start: float, end: float, path: str) -> list[dict]:
            b64_audio = self.audio_file_to_base64(path)
            raw_body = body_tpl.replace("{{AUDIO_BASE64}}", b64_audio) if body_tpl else ""
            req_kwargs: dict = {"headers": headers, "timeout": 300.0}
            if raw_body:
                try:
                    req_kwargs["json"] = json.loads(raw_body)
                except json.JSONDecodeError:
                    req_kwargs["content"] = raw_body.encode("utf-8")
            else:
                req_kwargs["json"] = {"audio": b64_audio, "format": ext}

            resp = safe_httpx_request(method, endpoint, **req_kwargs)
            resp.raise_for_status()
            payload = resp.json()

            text = _extract_jsonpath(payload, resp_path) or ""
            if isinstance(text, list):
                text = " ".join(str(x) for x in text)
            text = str(text).strip()
            if not text:
                return []

            sents = self.deduplicate_sentences(self.split_text_to_sentences(text))
            ts_data = _extract_jsonpath(payload, ts_path) if ts_path else None
            if isinstance(ts_data, list) and len(ts_data) == len(sents):
                out = []
                for sent, pair in zip(sents, ts_data):
                    if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                        s_sec = start + float(pair[0]) / 1000.0
                        e_sec = min(end, start + float(pair[1]) / 1000.0)
                        out.append({"start": s_sec, "end": max(s_sec + 0.1, e_sec), "text": sent})
                if out:
                    return out

            return self.map_sentences_to_timestamps(sents, diarization_segments, start, end)

        return self.run_chunked_asr(
            wav_path,
            chunk_duration=chunk_dur,
            ext=ext,
            max_workers=max_workers,
            worker_fn=_worker,
            progress_callback=progress_callback,
        )

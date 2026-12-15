"""OpenAI Whisper / Whisper-compatible verbose_json ASR Provider."""
import os
from app.config import config
from app.core.asr_providers.base import ASRProvider
from app.core.network import safe_httpx_request


class OpenAIWhisperProvider(ASRProvider):
    def get_display_name(self) -> str:
        return "OpenAI Whisper API"

    @property
    def supports_native_timestamps(self) -> bool:
        return True

    def transcribe(self, wav_path: str, diarization_segments: list[dict], progress_callback=None) -> list[dict]:
        api_key = config.get("online_api_key", "").strip()
        if not api_key:
            raise ValueError("未配置 OpenAI Whisper API Key，请在设置中填写。")
        base_url = config.get("online_base_url", "https://api.openai.com/v1").strip().rstrip("/")
        model = config.get("online_model", "whisper-1").strip() or "whisper-1"
        url = f"{base_url}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {api_key}"}

        def _worker(idx: int, start: float, end: float, path: str) -> list[dict]:
            with open(path, "rb") as f:
                files = {"file": (os.path.basename(path), f, "audio/mpeg")}
                data = {
                    "model": model,
                    "response_format": "verbose_json",
                    "timestamp_granularities[]": "segment",
                }
                resp = safe_httpx_request("POST", url, headers=headers, files=files, data=data, timeout=300.0)
                resp.raise_for_status()
                res_json = resp.json()

            segs = res_json.get("segments") or []
            if segs:
                out = []
                for s in segs:
                    txt = (s.get("text") or "").strip()
                    if txt:
                        out.append({
                            "start": start + float(s.get("start", 0.0)),
                            "end": min(end, start + float(s.get("end", 0.0))),
                            "text": txt,
                        })
                return out

            text = (res_json.get("text") or "").strip()
            if not text:
                return []
            sents = self.deduplicate_sentences(self.split_text_to_sentences(text))
            return self.map_sentences_to_timestamps(sents, diarization_segments, start, end)

        return self.run_chunked_asr(
            wav_path,
            chunk_duration=300,
            ext="mp3",
            max_workers=2,
            worker_fn=_worker,
            progress_callback=progress_callback,
        )

"""Xiaomi MiMo ASR Provider (pooled HTTP + instant DoH failover)."""
from app.config import config
from app.core.asr_providers.base import ASRProvider
from app.core.network import safe_httpx_request


class MiMoASRProvider(ASRProvider):
    def get_display_name(self) -> str:
        return "Xiaomi MiMo ASR"

    def transcribe(self, wav_path: str, diarization_segments: list[dict], progress_callback=None) -> list[dict]:
        api_key = config.get("online_api_key", "").strip()
        if not api_key:
            raise ValueError("未配置在线 ASR API Key，请在设置中填写。")
        base_url = config.get("online_base_url", "https://token-plan-sgp.xiaomimimo.com/v1").strip().rstrip("/")
        model = config.get("online_model", "mimo-v2-asr").strip() or "mimo-v2-asr"
        ext = "mp3" if config.get("use_mp3_chunks", True) else "wav"
        url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

        def _worker(idx: int, start: float, end: float, path: str) -> list[dict]:
            b64_audio = self.audio_file_to_base64(path)
            payload = {
                "model": model,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "请完整、准确地转录这段音频中的所有对话内容，保留标点符号。不要输出任何解释或总结，只输出转录的原文。"},
                        {"type": "input_audio", "input_audio": {"data": b64_audio, "format": ext}},
                    ],
                }],
            }
            resp = safe_httpx_request("POST", url, headers=headers, json=payload, timeout=420.0)
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].strip()
            sents = self.deduplicate_sentences(self.split_text_to_sentences(text))
            return self.map_sentences_to_timestamps(sents, diarization_segments, start, end)

        return self.run_chunked_asr(
            wav_path,
            chunk_duration=180,
            ext=ext,
            max_workers=2,
            worker_fn=_worker,
            progress_callback=progress_callback,
        )

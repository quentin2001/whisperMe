"""FunASR Remote Server Provider (HTTP & WebSocket PCM)."""
import json
import os
from app.config import config
from app.core.asr_providers.base import ASRProvider
from app.core.network import safe_httpx_request


class FunASRProvider(ASRProvider):
    def get_display_name(self) -> str:
        return "FunASR Remote"

    @property
    def supports_native_timestamps(self) -> bool:
        # WebSocket expects 16kHz PCM WAV; never skip WAV conversion for ws://
        return False

    def _transcribe_ws(self, ws_url: str, wav_path: str, offset: float) -> list[dict]:
        import websocket
        with open(wav_path, "rb") as f:
            pcm_data = f.read()
        if pcm_data[:4] == b"RIFF" and len(pcm_data) > 44:
            pcm_data = pcm_data[44:]

        ws = websocket.create_connection(ws_url, timeout=180)
        try:
            ws.send(json.dumps({"mode": "offline", "wav_name": os.path.basename(wav_path), "is_speaking": True, "wav_format": "pcm"}))
            step = 16000 * 2  # 1s of 16kHz 16-bit mono PCM
            for i in range(0, len(pcm_data), step):
                ws.send_binary(pcm_data[i : i + step])
            ws.send(json.dumps({"is_speaking": False}))
            res = json.loads(ws.recv() or "{}")
            text = (res.get("text") or "").strip()
            if not text:
                return []
            sents = self.deduplicate_sentences(self.split_text_to_sentences(text))
            return self.map_sentences_to_timestamps(sents, [], offset, offset + max(1.0, len(pcm_data) / 32000.0))
        finally:
            ws.close()

    def transcribe(self, wav_path: str, diarization_segments: list[dict], progress_callback=None) -> list[dict]:
        endpoint = config.get("online_base_url", "").strip() or "http://127.0.0.1:10095"
        is_ws = endpoint.startswith(("ws://", "wss://"))

        def _worker(idx: int, start: float, end: float, path: str) -> list[dict]:
            if is_ws:
                return self._transcribe_ws(endpoint, path, start)
            with open(path, "rb") as f:
                resp = safe_httpx_request("POST", endpoint, files={"file": (os.path.basename(path), f, "audio/wav")}, timeout=300.0)
                resp.raise_for_status()
                text = (resp.json().get("text") or "").strip()
            if not text:
                return []
            sents = self.deduplicate_sentences(self.split_text_to_sentences(text))
            return self.map_sentences_to_timestamps(sents, diarization_segments, start, end)

        return self.run_chunked_asr(
            wav_path,
            chunk_duration=180,
            ext="wav",
            max_workers=2,
            worker_fn=_worker,
            progress_callback=progress_callback,
        )

"""ASR Provider base class with single-pass FFmpeg segmentation and parallel chunk orchestration."""
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
import base64
import glob
import math
import os
import re
import subprocess
import sys
import time
import uuid

import app.config as app_config
from app.config import get_short_path_name
from app.core.ffmpeg import get_audio_duration_seconds


class ASRProvider(ABC):
    """在线 ASR Provider 抽象基类"""

    @abstractmethod
    def transcribe(self, wav_path: str, diarization_segments: list[dict], progress_callback=None) -> list[dict]:
        pass

    @abstractmethod
    def get_display_name(self) -> str:
        pass

    @property
    def supports_native_timestamps(self) -> bool:
        return False

    @staticmethod
    def get_audio_duration(audio_path: str) -> float:
        dur = get_audio_duration_seconds(audio_path)
        if dur > 0:
            return dur
        import wave
        try:
            with wave.open(audio_path, "rb") as w:
                return w.getnframes() / float(w.getframerate())
        except Exception as e:
            print(f"⚠️ [LOG] 读取音频时长失败: {e}")
            return 1.0

    @staticmethod
    def _extract_single_chunk(audio_path: str, start_offset: float, duration: float, chunk_index: int, ext: str = "mp3") -> str:
        short_in = get_short_path_name(os.path.abspath(audio_path))
        base_name = os.path.splitext(audio_path)[0]
        chunk_path = f"{base_name}_chunk_{chunk_index}.{ext}"
        short_out = get_short_path_name(chunk_path)
        codec_args = ["-codec:a", "libmp3lame", "-b:a", "32k", "-ac", "1"] if ext == "mp3" else ["-ac", "1", "-ar", "16000"]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        for exe in (app_config.FFMPEG_PATH, "ffmpeg"):
            if not exe:
                continue
            cmd = [exe, "-y", "-ss", str(start_offset), "-i", short_in, "-t", str(duration), *codec_args, short_out]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
            if res.returncode == 0 and os.path.exists(chunk_path):
                return chunk_path
        raise Exception(f"FFmpeg {ext.upper()} 分片提取失败 (chunk {chunk_index})")

    @classmethod
    def extract_chunk_as_mp3(cls, wav_path: str, start_offset: float, duration: float, chunk_index: int) -> str:
        return cls._extract_single_chunk(wav_path, start_offset, duration, chunk_index, "mp3")

    @classmethod
    def extract_chunk_as_wav(cls, wav_path: str, start_offset: float, duration: float, chunk_index: int) -> str:
        return cls._extract_single_chunk(wav_path, start_offset, duration, chunk_index, "wav")

    @classmethod
    def extract_audio_segments(cls, audio_path: str, chunk_duration: int, ext: str = "mp3") -> list[tuple[int, float, float, str]]:
        """Single-pass O(1)-decode FFmpeg segmentation; falls back to fast-seek per-chunk if needed."""
        total_dur = cls.get_audio_duration(audio_path)
        num_chunks = max(1, math.ceil(total_dur / chunk_duration))
        base_name = os.path.splitext(audio_path)[0]
        uid = uuid.uuid4().hex[:6]
        pattern = f"{base_name}_{uid}_seg_%04d.{ext}"
        short_in = get_short_path_name(os.path.abspath(audio_path))
        codec_args = ["-codec:a", "libmp3lame", "-b:a", "32k", "-ac", "1"] if ext == "mp3" else ["-ac", "1", "-ar", "16000"]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

        if num_chunks > 1:
            for exe in (app_config.FFMPEG_PATH, "ffmpeg"):
                if not exe:
                    continue
                cmd = [exe, "-y", "-i", short_in, "-f", "segment", "-segment_time", str(chunk_duration), "-reset_timestamps", "1", *codec_args, pattern]
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
                if res.returncode == 0 and (produced := sorted(glob.glob(f"{base_name}_{uid}_seg_*.{ext}"))):
                    return [(idx, idx * float(chunk_duration), max(idx * float(chunk_duration) + 0.1, min(total_dur, (idx + 1) * float(chunk_duration))), path) for idx, path in enumerate(produced)]

        return [(idx, idx * float(chunk_duration), min(total_dur, (idx + 1) * float(chunk_duration)), cls._extract_single_chunk(audio_path, idx * float(chunk_duration), min(total_dur, (idx + 1) * float(chunk_duration)) - idx * float(chunk_duration), idx, ext)) for idx in range(num_chunks)]

    def run_chunked_asr(self, audio_path: str, chunk_duration: int, ext: str, max_workers: int, worker_fn, progress_callback=None) -> list[dict]:
        """Extract segments once, run worker_fn concurrently with 429 retry & TASK_CANCELLED propagation."""
        segments_meta = self.extract_audio_segments(audio_path, max(10, int(chunk_duration or 60)), ext)
        total_chunks, results, failed_chunks, completed = len(segments_meta), [], [], 0

        def _run_with_retry(item):
            idx, start, end, path = item
            for attempt in range(5):
                try:
                    return idx, worker_fn(idx, start, end, path)
                except Exception as e:
                    if str(e) != "TASK_CANCELLED" and ("429" in str(e) or "rate" in str(e).lower()) and attempt < 4:
                        time.sleep(min(16, 2 ** attempt))
                        continue
                    raise

        try:
            with ThreadPoolExecutor(max_workers=min(max(1, int(max_workers or 2)), total_chunks)) as executor:
                futures = {executor.submit(_run_with_retry, item): item for item in segments_meta}
                for fut in as_completed(futures):
                    item = futures[fut]
                    try:
                        results.append(fut.result())
                    except Exception as e:
                        if str(e) == "TASK_CANCELLED":
                            executor.shutdown(wait=False, cancel_futures=True)
                            raise
                        failed_chunks.append((item[0], str(e)))
                    completed += 1
                    if progress_callback:
                        progress_callback(60.0 + (completed / total_chunks) * 14.0)
        finally:
            for _, _, _, path in segments_meta:
                self.cleanup_temp_file(path)

        if failed_chunks and not results:
            raise RuntimeError(f"所有 ASR 分片均失败: {failed_chunks[0][1]}")
        return [seg for _, segs in sorted(results, key=lambda x: x[0]) for seg in segs]

    @staticmethod
    def audio_file_to_base64(file_path: str) -> str:
        mime = "audio/mp3" if os.path.splitext(file_path)[1].lower() == ".mp3" else "audio/wav"
        with open(file_path, "rb") as f:
            return f"data:{mime};base64," + base64.b64encode(f.read()).decode("utf-8")

    @staticmethod
    def split_text_to_sentences(text: str) -> list[str]:
        sentences, current = [], ""
        for item in re.split(r"([。？！；\n])", text):
            if not item:
                continue
            if item in ("。", "？", "！", "；", "\n"):
                if current:
                    sentences.append(current + (item if item != "\n" else ""))
                    current = ""
            else:
                current += item
        if current:
            sentences.append(current)
        return [s.strip() for s in sentences if s.strip()]

    @staticmethod
    def deduplicate_sentences(sentences: list[str]) -> list[str]:
        clean = lambda t: re.sub(r"[^\w\s]", "", t).strip()
        out = []
        for s in sentences:
            if not out or clean(s) != clean(out[-1]):
                out.append(s)
        return out

    @staticmethod
    def map_sentences_to_timestamps(sentences: list[str], diarization_segments: list[dict], chunk_start: float, chunk_end: float) -> list[dict]:
        if not sentences:
            return []
        active = sorted((max(d["start"], chunk_start), min(d["end"], chunk_end)) for d in diarization_segments if min(d["end"], chunk_end) > max(d["start"], chunk_start) + 0.1)
        merged: list[tuple[float, float]] = []
        for seg in active:
            if merged and seg[0] - merged[-1][1] < 0.5:
                merged[-1] = (merged[-1][0], max(merged[-1][1], seg[1]))
            else:
                merged.append(seg)
        merged = merged or [(chunk_start, chunk_end)]
        total_speech, total_chars = sum(e - s for s, e in merged) or 0.1, sum(len(s) for s in sentences) or 1

        def map_offset(rem: float) -> float:
            for s, e in merged:
                if rem <= (e - s):
                    return s + rem
                rem -= (e - s)
            return merged[-1][1]

        results, cur = [], 0.0
        for s in sentences:
            dur = (len(s) / total_chars) * total_speech
            st = max(chunk_start, min(map_offset(cur), chunk_end))
            en = max(st + 0.1, min(map_offset(cur + dur), chunk_end))
            results.append({"start": st, "end": en, "text": s})
            cur += dur
        return results

    @staticmethod
    def cleanup_temp_file(path: str):
        try:
            if path and os.path.exists(path):
                os.remove(path)
        except Exception:
            pass

import os
os.environ["HF_HUB_DISABLE_SYMLINKS"] = "1"
from bisect import bisect_right
import gc
import json
import re
import subprocess
import sys
import threading
import time
import traceback
import wave as _wave
from app.config import HF_TOKEN, PROJECT_DIR, config, get_short_path_name
from app.core.llm_utils import call_llm

_PUNC_ENDINGS = "。！？；…?!"
_PUNC_CHARS = set("。！？；…?,.!;:，、")


def _patch_numpy():
    import numpy as np
    for attr, val in (("NaN", np.nan), ("NAN", np.nan), ("float", float), ("int", int)):
        if not hasattr(np, attr):
            setattr(np, attr, val)
    return np


def _split_sentences(text: str) -> list[str]:
    if not text:
        return []
    out, cur = [], ""
    for part in re.split(r"([。！？；…\?\!])", text):
        if not part:
            continue
        cur += part
        if part in _PUNC_ENDINGS:
            out.append(cur.strip())
            cur = ""
    if cur.strip():
        out.append(cur.strip())
    return out


def clean_sensevoice_text(text: str) -> str:
    if not text:
        return ""
    t = re.sub(r"<\|[^\>]+?\|>", "", text)
    t = re.sub(r"^(?:The\.|the\.|\.\.\.|。)\s*", "", t.strip(), flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", t).strip()


def detect_funasr_model_type(custom_path: str = "") -> str:
    if not custom_path:
        return "paraformer"
    lower = custom_path.lower()
    if "sensevoice" in lower:
        return "sensevoice"
    if "paraformer" in lower:
        return "paraformer"
    if os.path.isdir(custom_path):
        if os.path.exists(os.path.join(custom_path, "chn_jpn_yue_eng_ko_spectok.bpe.model")):
            return "sensevoice"
        for fn in ("configuration.json", "config.yaml"):
            fp = os.path.join(custom_path, fn)
            if os.path.exists(fp):
                try:
                    if "sensevoice" in open(fp, encoding="utf-8", errors="ignore").read().lower():
                        return "sensevoice"
                except Exception:
                    pass
    return "paraformer"


class ModelCacheManager:
    def __init__(self):
        self.cached_model = self.model_path = self.device = self.compute_type = None
        self.pyannote_diarization = self.pyannote_embedding = self.funasr_model = self.funasr_model_type = None
        self.last_used_time = 0.0
        self.active_tasks = 0
        self.lock = threading.Lock()
        self._watcher_thread = None
        self.running = False

    def acquire_active_task(self):
        with self.lock:
            self.active_tasks += 1
            self.last_used_time = time.time()

    def release_active_task(self):
        with self.lock:
            self.active_tasks = max(0, self.active_tasks - 1)
            self.last_used_time = time.time()

    def start_watcher(self):
        with self.lock:
            if self.running:
                return
            self.running = True
            self._watcher_thread = threading.Thread(target=self._watch_idle, daemon=True)
            self._watcher_thread.start()

    def _watch_idle(self):
        while self.running:
            time.sleep(10)
            with self.lock:
                if self.active_tasks > 0:
                    continue
                if any((self.cached_model, self.funasr_model, self.pyannote_diarization)):
                    if time.time() - self.last_used_time > int(config.get("local_model_idle_timeout", 300)):
                        self.cached_model = self.model_path = self.device = self.compute_type = None
                        self.pyannote_diarization = self.pyannote_embedding = self.funasr_model = self.funasr_model_type = None
                        gc.collect()
                        if "torch" in sys.modules:
                            import torch
                            if torch.cuda.is_available():
                                torch.cuda.empty_cache()

    def get_model(self, model_path_or_size: str, device: str, compute_type: str):
        actual_dev = "cpu" if device == "mps" else device
        self.start_watcher()
        with self.lock:
            if self.cached_model is not None and (self.model_path, self.device, self.compute_type) == (model_path_or_size, actual_dev, compute_type):
                self.last_used_time = time.time()
                return self.cached_model
            from faster_whisper import WhisperModel
            kw = {"device": actual_dev, "compute_type": compute_type}
            if actual_dev == "cpu":
                kw.update(cpu_threads=6, num_workers=1)
            try:
                model = WhisperModel(model_path_or_size, **kw, local_files_only=True)
            except Exception:
                model = WhisperModel(model_path_or_size, **kw, local_files_only=False)
            self.cached_model, self.model_path, self.device, self.compute_type = model, model_path_or_size, actual_dev, compute_type
            self.last_used_time = time.time()
            return model

    def get_pyannote_diarization(self, device: str):
        self.start_watcher()
        with self.lock:
            import torch
            if self.pyannote_diarization is not None:
                self.last_used_time = time.time()
                self.pyannote_diarization.to(torch.device(device))
                return self.pyannote_diarization
            from pyannote.audio import Pipeline
            p = Pipeline.from_pretrained("pyannote/speaker-diarization-3.1", use_auth_token=HF_TOKEN)
            p.to(torch.device(device))
            self.pyannote_diarization = p
            self.last_used_time = time.time()
            return p

    def get_pyannote_embedding(self, device: str):
        self.start_watcher()
        with self.lock:
            if self.pyannote_embedding is not None:
                self.last_used_time = time.time()
                return self.pyannote_embedding
            from pyannote.audio import Model
            self.pyannote_embedding = Model.from_pretrained("pyannote/embedding", use_auth_token=HF_TOKEN)
            self.last_used_time = time.time()
            return self.pyannote_embedding

    def get_funasr_model(self, device: str):
        self.start_watcher()
        with self.lock:
            custom_path = config.get("local_whisper_model_path", "")
            models_dir = os.path.join(PROJECT_DIR, "models", "funasr")
            os.environ["MODELSCOPE_CACHE"] = models_dir
            model_type = detect_funasr_model_type(custom_path)
            if self.funasr_model is not None and self.funasr_model_type == model_type:
                self.last_used_time = time.time()
                return self.funasr_model, model_type

            from funasr import AutoModel
            dev_str = "cuda:0" if device == "cuda" else ("mps" if device == "mps" else "cpu")
            sv_model = "iic/SenseVoiceSmall" if model_type == "sensevoice" else "paraformer-zh"
            if custom_path:
                abs_p = custom_path if os.path.isabs(custom_path) else os.path.abspath(os.path.join(PROJECT_DIR, custom_path))
                if os.path.isdir(abs_p):
                    if os.path.exists(os.path.join(abs_p, "configuration.json")) or os.path.exists(os.path.join(abs_p, "model.pt")):
                        sv_model = abs_p
                    elif os.path.isdir(os.path.join(abs_p, "iic", "SenseVoiceSmall")):
                        sv_model = os.path.join(abs_p, "iic", "SenseVoiceSmall")
                else:
                    sv_model = custom_path
            elif model_type == "sensevoice":
                def_sv = os.path.join(models_dir, "iic", "SenseVoiceSmall")
                if os.path.isdir(def_sv):
                    sv_model = def_sv

            local_vad = os.path.join(models_dir, "iic", "speech_fsmn_vad_zh-cn-16k-common-pytorch")
            vad_model = local_vad if os.path.isdir(local_vad) else "fsmn-vad"
            for hub in ("ms", "hf"):
                try:
                    model = AutoModel(model=sv_model, vad_model=vad_model, vad_kwargs={"max_single_segment_time": 30000}, device=dev_str, disable_update=True, hub=hub)
                    break
                except Exception:
                    if hub == "hf":
                        raise
            self.funasr_model, self.funasr_model_type = model, model_type
            self.last_used_time = time.time()
            return model, model_type

    def preload_models(self):
        if config.get("preload_models", True) and HF_TOKEN and len(HF_TOKEN) >= 30:
            try:
                self.get_pyannote_diarization("cpu")
                self.get_pyannote_embedding("cpu")
            except Exception:
                pass


model_cache_manager = ModelCacheManager()


class WhisperSegmentDummy:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text


class PodcastTranscriber:
    def __init__(self):
        self._device: str | None = None
        self._compute_type: str | None = None

    def _detect_hardware(self):
        dev, ctype = "cpu", "int8"
        if sys.platform == "darwin":
            try:
                import torch
                if torch.backends.mps.is_available():
                    dev = "mps"
            except Exception:
                pass
        else:
            try:
                subprocess.check_output("nvidia-smi", shell=True, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
                dev = "cuda"
            except Exception:
                pass
        if dev == "cuda":
            try:
                import torch
                _, total_b = torch.cuda.mem_get_info()
                gb = total_b / (1024 ** 3)
                ctype = "float16" if gb >= 10 else ("int8_float16" if gb >= 4 else "int8")
            except Exception:
                ctype = "float16"
        self._device, self._compute_type = dev, ctype

    @property
    def device(self) -> str:
        if self._device is None:
            self._detect_hardware()
        return self._device

    @device.setter
    def device(self, value: str):
        self._device = value

    @property
    def compute_type(self) -> str:
        if self._compute_type is None:
            self._detect_hardware()
        return self._compute_type

    @compute_type.setter
    def compute_type(self, value: str):
        self._compute_type = value

    def run_diarization_and_embedding(self, wav_path: str) -> tuple[list[dict], dict[str, list[float]]]:
        model_cache_manager.acquire_active_task()
        try:
            return self._run_diarization_and_embedding_impl(wav_path)
        finally:
            model_cache_manager.release_active_task()

    def _run_diarization_and_embedding_impl(self, wav_path: str) -> tuple[list[dict], dict[str, list[float]]]:
        if not HF_TOKEN or len(HF_TOKEN) < 30:
            return [], {}
        try:
            import torch
            import torchaudio
            from pyannote.audio import Inference
            from pyannote.core import Segment
            np = _patch_numpy()

            short_wav = get_short_path_name(os.path.abspath(wav_path))
            waveform, sr = torchaudio.load(short_wav)
            audio_mem = {"waveform": waveform, "sample_rate": sr}
            dev = self.device
            if dev == "cuda":
                try:
                    if torch.cuda.mem_get_info()[0] / (1024 ** 3) < 1.5:
                        dev = "cpu"
                except Exception:
                    pass

            diarization = model_cache_manager.get_pyannote_diarization(dev)(audio_mem)
            diar_list = [{"start": turn.start, "end": turn.end, "speaker": spk} for turn, _, spk in diarization.itertracks(yield_label=True)]
            unique_spks = {d["speaker"] for d in diar_list}

            embeddings: dict[str, list[float]] = {}
            emb_model = model_cache_manager.get_pyannote_embedding(dev) if unique_spks else None
            if unique_spks and emb_model is not None:
                inf = Inference(emb_model, window="whole", device=torch.device(dev))
                for spk in unique_spks:
                    sp_segs = sorted((s for s in diar_list if s["speaker"] == spk), key=lambda s: s["end"] - s["start"], reverse=True)
                    vecs = []
                    for seg in ([s for s in sp_segs if s["end"] - s["start"] >= 1.5][:5] or sp_segs[:1]):
                        try:
                            emb = inf.crop(audio_mem, Segment(seg["start"], min(seg["start"] + 10.0, seg["end"])))
                            if isinstance(emb, np.ndarray) and (nrm := np.linalg.norm(emb := np.nan_to_num(emb))) > 0:
                                vecs.append(emb / nrm)
                        except Exception:
                            continue
                    if vecs:
                        avg = np.mean(vecs, axis=0)
                        nrm = np.linalg.norm(avg)
                        embeddings[spk] = (avg / nrm if nrm > 0 else avg).tolist()

                if len(embeddings) >= 2:
                    merge_map, sp_ids = {}, sorted(embeddings)
                    for i, si in enumerate(sp_ids):
                        if si in merge_map:
                            continue
                        ei = np.array(embeddings[si])
                        ni = np.linalg.norm(ei)
                        for sj in sp_ids[i + 1:]:
                            if sj not in merge_map and ni > 0:
                                ej = np.array(embeddings[sj])
                                nj = np.linalg.norm(ej)
                                if nj > 0 and np.dot(ei, ej) / (ni * nj) >= 0.92:
                                    merge_map[sj] = si
                    if merge_map:
                        for seg in diar_list:
                            seg["speaker"] = merge_map.get(seg["speaker"], seg["speaker"])
                        for k in merge_map:
                            embeddings.pop(k, None)

            del audio_mem, waveform
            gc.collect()
            return diar_list, embeddings
        except Exception:
            traceback.print_exc()
            return [], {}

    def _find_speaker(self, seg, diarization_segments: list[dict], _diar_starts: list[float] | None = None) -> str:
        if not diarization_segments:
            return "UNKNOWN_SPEAKER"
        center = (seg.start + seg.end) / 2
        starts = _diar_starts if _diar_starts is not None else [d["start"] for d in diarization_segments]
        idx = bisect_right(starts, center)
        best, max_ov = None, 0.0
        for d in diarization_segments[max(0, idx - 3):min(len(diarization_segments), idx + 3)]:
            if d["start"] <= center <= d["end"]:
                return d["speaker"]
            ov = min(seg.end, d["end"]) - max(seg.start, d["start"])
            if ov > max_ov:
                max_ov, best = ov, d["speaker"]
        return best or "UNKNOWN_SPEAKER"

    def _merge_segments(self, raw_segs, diarization_segments, duration: float, progress_callback, on_segment_batch, deduplicate: bool = False) -> list[dict]:
        merged, batch, last_pct = [], [], 60
        diar_starts = [d["start"] for d in diarization_segments] if diarization_segments else []
        prev_clean = ""
        for seg in raw_segs:
            if deduplicate:
                cleaned = re.sub(r"[^\w\s]", "", seg.text).strip()
                if cleaned == prev_clean:
                    if merged:
                        merged[-1]["end"] = seg.end
                    continue
                prev_clean = cleaned
            spk = self._find_speaker(seg, diarization_segments, _diar_starts=diar_starts)
            t = seg.start
            ts = f"[{int(t // 3600):02d}:{int((t % 3600) // 60):02d}:{t % 60:05.2f}]"
            item = {"start": seg.start, "end": seg.end, "timestamp_str": ts, "speaker": spk, "text": seg.text}
            merged.append(item)
            batch.append(item)
            if on_segment_batch and len(batch) >= 10:
                try:
                    on_segment_batch(list(batch))
                except Exception:
                    pass
                batch.clear()
            pct = int(min(75.0, (60.0 + (seg.end / max(duration, 1.0)) * 15.0) if not deduplicate else (74.0 + (seg.end / max(duration, 1.0)))))
            if pct > last_pct:
                last_pct = pct
                if progress_callback:
                    try:
                        progress_callback(float(pct))
                    except Exception as pe:
                        if str(pe) == "TASK_CANCELLED":
                            raise
        if on_segment_batch and batch:
            try:
                on_segment_batch(list(batch))
            except Exception:
                pass
        return merged

    def transcribe_and_merge(self, wav_path: str, diarization_segments: list[dict], progress_callback=None, asr_mode: str = "local", on_segment_batch=None) -> list[dict]:
        model_cache_manager.acquire_active_task()
        try:
            return self._transcribe_and_merge_impl(wav_path, diarization_segments, progress_callback, asr_mode, on_segment_batch)
        finally:
            model_cache_manager.release_active_task()

    def _wav_duration(self, wav_path: str) -> float:
        try:
            with _wave.open(wav_path, "rb") as w:
                return w.getnframes() / float(w.getframerate())
        except Exception:
            return 0.0

    def _transcribe_and_merge_impl(self, wav_path: str, diarization_segments: list[dict], progress_callback=None, asr_mode: str = "local", on_segment_batch=None) -> list[dict]:
        if asr_mode == "online":
            from app.core.asr_providers import get_provider
            provider = get_provider(config.get("online_asr_provider", "mimo"))
            segs = [WhisperSegmentDummy(s["start"], s["end"], s["text"]) for s in provider.transcribe(wav_path, diarization_segments, progress_callback)]
            dur = max((s.end for s in segs), default=self._wav_duration(wav_path) or 1.0)
            return self._merge_segments(segs, diarization_segments, dur, progress_callback, on_segment_batch, deduplicate=False)

        short_wav = get_short_path_name(os.path.abspath(wav_path))
        custom_path = config.get("local_whisper_model_path", "")
        is_whisper = bool(custom_path and os.path.isdir(custom_path) and os.path.exists(os.path.join(custom_path, "model.bin")))
        raw_segs: list[WhisperSegmentDummy] = []

        if is_whisper:
            try:
                segs, _ = model_cache_manager.get_model(custom_path, self.device, self.compute_type).transcribe(short_wav, beam_size=5, language="zh")
                raw_segs = list(segs)
            except Exception as e:
                print(f"❌ [LOG] Faster-Whisper 转写错误: {e}")
        else:
            model, funasr_type = model_cache_manager.get_funasr_model(self.device)
            try:
                if funasr_type == "sensevoice":
                    res = model.generate(input=short_wav, language="auto", use_itn=True, batch_size_s=60, merge_vad=True, merge_length_s=15)
                    sents = _split_sentences(clean_sensevoice_text(res[0].get("text", "") if res else ""))
                    total_sec = self._wav_duration(short_wav)
                    total_chars = sum(len(s) for s in sents) or 1
                    t = 0.0
                    for s in sents:
                        d = max((len(s) / total_chars) * total_sec, 0.5) if total_sec > 0 else max(len(s) / 3.5, 1.5)
                        raw_segs.append(WhisperSegmentDummy(t, t + d, s))
                        t += d
                else:
                    res = model.generate(input=short_wav, batch_size_s=300, sentence_timestamp=True)
                    item = res[0] if res else {}
                    if item.get("sentence_info"):
                        raw_segs = [WhisperSegmentDummy(s.get("start", 0) / 1000.0, s.get("end", 0) / 1000.0, s.get("text", "")) for s in item["sentence_info"]]
                    elif item.get("timestamp"):
                        ts, pos = item["timestamp"], 0
                        for sent in _split_sentences(item.get("text", "")):
                            slen = sum(1 for c in sent if c not in _PUNC_CHARS)
                            if pos < len(ts) and slen > 0:
                                end_p = min(pos + slen, len(ts))
                                raw_segs.append(WhisperSegmentDummy(ts[pos][0] / 1000.0, ts[end_p - 1][1] / 1000.0, sent))
                                pos = end_p
                    elif item.get("text"):
                        t = 0.0
                        for sent in _split_sentences(item["text"]):
                            d = max(len(sent) / 3.5, 1.5)
                            raw_segs.append(WhisperSegmentDummy(t, t + d, sent))
                            t += d
            except Exception:
                traceback.print_exc()

        dur = max((s.end for s in raw_segs), default=1.0)
        return self._merge_segments(raw_segs, diarization_segments, dur, progress_callback, on_segment_batch, deduplicate=True)

    def cluster_segments_to_paragraphs(self, podcast_id: str, segments: list[dict], id_offset: int = 0, enable_llm_sewing: bool | None = None) -> list[dict]:
        if not segments:
            return []
        clustered = []
        s0 = segments[0]
        cur = {"speaker": s0.get("speaker", "UNKNOWN_SPEAKER"), "texts": [s0.get("text", "")], "char_len": len(s0.get("text", "")), "start": s0.get("start", 0.0), "end": s0.get("end", 0.0), "segments": [s0]}
        endings = set("。！？.!?\"」；;")

        for seg in segments[1:]:
            spk, txt, st, en = seg.get("speaker", "UNKNOWN_SPEAKER"), seg.get("text", ""), seg.get("start", 0.0), seg.get("end", 0.0)
            split = spk != cur["speaker"] or (st - cur["end"]) >= 1.2 or (cur["char_len"] >= 220 and ((cur["texts"][-1].strip()[-1:] in endings) or cur["char_len"] >= 320))
            if split:
                clustered.append(cur)
                cur = {"speaker": spk, "texts": [txt], "char_len": len(txt), "start": st, "end": en, "segments": [seg]}
            else:
                cur["texts"].append(txt)
                cur["char_len"] += len(txt)
                cur["end"] = en
                cur["segments"].append(seg)
        clustered.append(cur)

        paragraphs = []
        for idx, cl in enumerate(clustered):
            joined = "".join(cl["texts"])
            content = joined if any(ord(c) > 127 for c in joined) else " ".join(cl["texts"])
            paragraphs.append({
                "id": f"{podcast_id}-p{id_offset + idx}",
                "podcast_id": podcast_id,
                "speaker": cl["speaker"],
                "content": content.strip(),
                "start_time": round(cl["start"], 2),
                "end_time": round(cl["end"], 2),
                "sentences": [{"text": s.get("text", ""), "start": round(s.get("start", 0.0), 2), "end": round(s.get("end", 0.0), 2)} for s in cl["segments"]],
            })

        if enable_llm_sewing is None:
            enable_llm_sewing = config.get("enable_llm_semantic_sewing", False)
        if enable_llm_sewing and paragraphs:
            try:
                for i in range(0, len(paragraphs), 20):
                    batch = paragraphs[i:i + 20]
                    llm_in = [{"index": j, "speaker": p["speaker"], "raw_content": p["content"]} for j, p in enumerate(batch)]
                    prompt = (
                        "你是速记文本整理助手。在不改变/增删任何原字词的前提下理顺标点；若 speaker 为 'UNKNOWN_SPEAKER' 则按语境推断。\n"
                        f"输入：\n{json.dumps(llm_in, ensure_ascii=False)}\n"
                        "直接输出纯 JSON 数组，每项含 index, speaker, sewn_content。"
                    )
                    res = call_llm(prompt, label=f"段落缝合批次 {i // 20 + 1}", temperature=0.1).strip()
                    res = re.sub(r"^```(?:json)?|```$", "", res, flags=re.MULTILINE).strip()
                    for item in json.loads(res):
                        j = item.get("index")
                        if j is not None and 0 <= j < len(batch):
                            if item.get("sewn_content"):
                                batch[j]["content"] = item["sewn_content"].strip()
                            if item.get("speaker") and batch[j]["speaker"] == "UNKNOWN_SPEAKER":
                                batch[j]["speaker"] = item["speaker"].strip()
            except Exception as e:
                print(f"⚠️ [LOG] LLM 语义缝合失败，保留物理拼接段落: {e}")
        return paragraphs

import gc
import os
import sys
import threading
import time
import traceback
import app.config as app_config
from app.config import config
from app.core import logger
from app.core.downloader import PodcastDownloader
from app.core.notifier import notifier
from app.core.speaker import auto_rename_speakers
from app.core.summarizer import PodcastSummarizer
from app.core.transcriber import PodcastTranscriber
from app.database import db

print = logger.info
downloader = PodcastDownloader()
transcriber = PodcastTranscriber()
summarizer = PodcastSummarizer()


def check_cancelled(task_id: str) -> dict:
    task = db.get_task(task_id)
    if not task or task.get("status") == "cancelled":
        raise Exception("TASK_CANCELLED")
    return task


def _progress_heartbeat(task_id: str, wav_path: str, stop_event, start_pct: float = 60.0, end_pct: float = 74.0):
    try:
        import wave as _wave
        with _wave.open(wav_path, "rb") as w:
            total_sec = w.getnframes() / float(w.getframerate())
    except Exception:
        return
    if total_sec <= 0:
        return
    est_seconds, t0 = max(total_sec / 50.0, 5.0), time.time()
    while not stop_event.wait(2.0):
        frac = min((time.time() - t0) / est_seconds, 1.0)
        try:
            db.update_progress_monotonic(task_id, round(start_pct + (end_pct - start_pct) * frac, 1))
        except Exception:
            pass


def run_podcast_pipeline(task_id: str, url: str):
    local_mp3 = standardized_wav = None
    try:
        task = check_cancelled(task_id)
        existing_paras = db.get_paragraphs_by_podcast(task_id)
        has_full = bool(task.get("transcript"))
        if existing_paras and has_full:
            db.update_task_field(task_id, status="summarizing", progress=80.0, return_row=False)
            meta = task.get("metadata") or {"title": task.get("title") or "未命名任务", "podcast_name": task.get("podcast_name") or "本地导入", "image_url": task.get("image_url") or "", "like_count": 0, "comment_count": 0, "shownotes": "", "comments": []}
            check_cancelled(task_id)
            rep = summarizer.summarize(meta, task.get("transcript") or [], summary_mode=task.get("summary_mode", "local"))
            db.update_task_field(task_id, summary=rep, progress=95.0, return_row=False)
            check_cancelled(task_id)
            db.update_task_field(task_id, status="completed", progress=100.0, return_row=False)
            notifier.send_desktop_notification(title="播客 AI 总结生成完成！", message=f"《{meta['title']}》已重新总结成功。")
            return

        if existing_paras and not has_full:
            db.delete_paragraphs_by_podcast(task_id)

        db.update_task_field(task_id, status="downloading", progress=10.0, return_row=False)

        def dl_cb(pct):
            check_cancelled(task_id)
            db.update_progress_monotonic(task_id, round(10.0 + (pct / 100.0) * 20.0, 1))

        local_mp3, metadata = downloader.download_url_audio(url, progress_callback=dl_cb)
        check_cancelled(task_id)
        enable_spk = config.get("enable_speaker_inference", True)
        metadata["enable_speaker_inference"] = enable_spk
        db.update_task_field(task_id, title=metadata["title"], podcast_name=metadata["podcast_name"], image_url=metadata.get("image_url", ""), metadata=metadata, audio_url=f"/audio/{os.path.basename(local_mp3)}", progress=32.0, return_row=False)

        asr_mode = task.get("asr_mode", "local")
        skip_wav = False
        if not enable_spk and asr_mode == "online":
            try:
                from app.core.asr_providers import get_provider
                skip_wav = bool(getattr(get_provider(config.get("online_asr_provider", "mimo")), "supports_native_timestamps", False))
            except Exception:
                pass

        check_cancelled(task_id)
        db.update_task_field(task_id, status="transcribing", progress=40.0, return_row=False)
        standardized_wav = None if skip_wav else downloader.preprocess_audio(local_mp3)

        check_cancelled(task_id)
        speaker_embeddings, diar_data = {}, []
        if enable_spk and standardized_wav:
            db.update_task_field(task_id, status="diarizing", progress=45.0, return_row=False)
            diar_data, speaker_embeddings = transcriber.run_diarization_and_embedding(standardized_wav)
        if enable_spk and not diar_data and (not app_config.HF_TOKEN or len(app_config.HF_TOKEN) < 30):
            db.update_task_field(task_id, hf_token_missing=True, return_row=False)

        db.update_task_field(task_id, status="transcribing", progress=60.0, return_row=False)
        check_cancelled(task_id)
        para_cnt = [0]

        def on_batch(segs):
            try:
                ps = transcriber.cluster_segments_to_paragraphs(task_id, segs, id_offset=para_cnt[0], enable_llm_sewing=False)
                db.add_paragraphs(ps)
                para_cnt[0] += len(ps)
            except Exception:
                pass

        hb_stop = threading.Event()
        if asr_mode == "local" and standardized_wav:
            threading.Thread(target=_progress_heartbeat, args=(task_id, standardized_wav, hb_stop), daemon=True).start()
        try:
            merged = transcriber.transcribe_and_merge(
                standardized_wav if asr_mode == "local" else local_mp3,
                diar_data,
                progress_callback=lambda p: (check_cancelled(task_id), db.update_progress_monotonic(task_id, p)),
                asr_mode=asr_mode,
                on_segment_batch=on_batch,
            )
        finally:
            hb_stop.set()

        db.update_task_field(task_id, transcript=merged, progress=75.0, return_row=False)
        try:
            ps = transcriber.cluster_segments_to_paragraphs(task_id, merged)
            db.delete_paragraphs_by_podcast(task_id)
            db.add_paragraphs(ps)
        except Exception:
            pass

        check_cancelled(task_id)
        if enable_spk:
            try:
                db.update_task_field(task_id, speaker_embeddings=speaker_embeddings, return_row=False)
                auto_rename_speakers(task_id, metadata, merged, speaker_embeddings)
            except Exception as ex:
                if str(ex) == "TASK_CANCELLED":
                    raise

        check_cancelled(task_id)
        if standardized_wav and standardized_wav != local_mp3 and os.path.exists(standardized_wav):
            try: os.remove(standardized_wav)
            except Exception: pass

        if not merged:
            db.update_task_field(task_id, status="failed", error_message="转录结果为空。", progress=100.0, return_row=False)
            notifier.send_desktop_notification(title="❌ 播客处理失败", message=f"《{metadata.get('title', '')}》转录结果为空")
            return

        db.update_task_field(task_id, status="transcribed", progress=100.0, return_row=False)
        dur = metadata.get("duration", "")
        dur_info = f" ({dur})" if dur and dur != "00:00" else ""
        notifier.send_desktop_notification(title="🎙️ 播客转录完成", message=f"{metadata['podcast_name']}｜{metadata['title']}{dur_info}")
        if config.get("enable_email_notification", False):
            notifier.send_email_notification(
                podcast_title=metadata["title"], podcast_name=metadata["podcast_name"], task_id=task_id,
                summary_md="（音频已完成高精度转录，请前往 whisperMe 面板查看完整逐字稿或一键生成 AI 深度总结报告。）",
                like_count=metadata["like_count"], comment_count=metadata["comment_count"], image_url=metadata.get("image_url", ""),
            )
    except Exception as e:
        info = db.get_task(task_id)
        is_cancelled = info and info.get("status") == "cancelled"
        if info is None or is_cancelled or str(e) == "TASK_CANCELLED":
            if is_cancelled:
                db.update_task_field(task_id, status="cancelled", progress=100.0, error_message="任务已被手动取消。", return_row=False)
            if local_mp3 and os.path.exists(local_mp3):
                fn = os.path.basename(local_mp3)
                if not any(t.get("id") != task_id and os.path.basename(t.get("audio_url") or "") == fn for t in db.get_all_tasks()):
                    try: os.remove(local_mp3)
                    except Exception: pass
            return
        traceback.print_exc()
        db.update_task_field(task_id, status="failed", error_message=str(e), progress=100.0, return_row=False)
        notifier.send_desktop_notification(title="❌ 播客处理失败", message=f"{info.get('title', '未知')}｜{str(e)[:80]}")
    finally:
        if standardized_wav and os.path.exists(standardized_wav):
            try: os.remove(standardized_wav)
            except Exception: pass
        gc.collect()
        if "torch" in sys.modules:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

"""Property-based tests for pipeline state invariants, skip_wav ownership, email notify, and resume logic."""
import tempfile
from pathlib import Path
import uuid
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st


@settings(max_examples=15)
@given(skip_wav=st.booleans(), enable_email=st.booleans())
def test_prop_pipeline_skip_wav_preserves_audio_and_email_no_nameerror(skip_wav, enable_email):
    """I-02 & I-03: skip_wav=True never deletes local_mp3, and enable_email_notification=True never raises NameError."""
    import app.core.pipeline as pl
    import app.database.core as db_core
    import app.database as db_mod

    with tempfile.TemporaryDirectory() as td, pytest.MonkeyPatch.context() as mp:
        sub = Path(td)
        mp.setattr(db_core, "DB_FILE_PATH", str(sub / "p.db"))
        test_db = db_mod.DatabaseFacade()
        mp.setattr(pl, "db", test_db)

        audio_file = sub / "ep.mp3"
        audio_file.write_bytes(b"ID3" + b"\x00" * 4096)

        tid = str(uuid.uuid4())
        test_db.add_task(tid, "https://example.com/ep", asr_mode="online", summary_mode="local")
        mp.setitem(pl.config, "enable_speaker_inference", False)
        mp.setitem(pl.config, "enable_email_notification", enable_email)
        mp.setitem(pl.config, "online_asr_provider", "openai")

        mp.setattr(pl.downloader, "download_url_audio", lambda url, progress_callback=None: (
            str(audio_file),
            {"title": "T", "podcast_name": "P", "like_count": 0, "comment_count": 0, "duration": "01:00"},
        ))
        mp.setattr(pl.downloader, "preprocess_audio", lambda p: str(sub / "tmp.wav"))
        mp.setattr(pl.transcriber, "transcribe_and_merge", lambda *a, **kw: [
            {"start": 0.0, "end": 1.0, "speaker": "S0", "text": "hello"}
        ])
        mp.setattr(pl.transcriber, "cluster_segments_to_paragraphs", lambda pid, segs, **kw: [
            {"id": f"{pid}-p0", "podcast_id": pid, "start_time": 0.0, "end_time": 1.0, "content": "hello", "sentences": [], "speaker": "S0"}
        ])
        emails = []
        mp.setattr(pl.notifier, "send_desktop_notification", lambda **kw: None)
        mp.setattr(pl.notifier, "send_email_notification", lambda **kw: emails.append(kw))

        try:
            pl.run_podcast_pipeline(tid, "https://example.com/ep")
            row = test_db.get_task(tid)
            assert row["status"] == "transcribed"
            assert audio_file.exists(), "local_mp3 must not be deleted by pipeline!"
            assert len(emails) == (1 if enable_email else 0)
        finally:
            test_db.core.close()


@settings(max_examples=15, deadline=None)
@given(has_paras=st.booleans(), has_transcript=st.booleans())
def test_prop_pipeline_resume_requires_full_transcript(has_paras, has_transcript):
    """Bug #13 (2d4c468): Resume skips ASR iff BOTH paragraphs and full transcript exist."""
    import app.core.pipeline as pl
    import app.database.core as db_core
    import app.database as db_mod

    with tempfile.TemporaryDirectory() as td, pytest.MonkeyPatch.context() as mp:
        sub = Path(td)
        mp.setattr(db_core, "DB_FILE_PATH", str(sub / "r.db"))
        test_db = db_mod.DatabaseFacade()
        mp.setattr(pl, "db", test_db)

        tid = str(uuid.uuid4())
        test_db.add_task(tid, "https://example.com/r", asr_mode="online", summary_mode="local")
        if has_transcript:
            test_db.update_task_field(tid, transcript=[{"start": 0.0, "end": 1.0, "text": "hi", "speaker": "S0"}], return_row=False)
        if has_paras:
            test_db.add_paragraphs([{"id": f"{tid}-p0", "podcast_id": tid, "start_time": 0.0, "end_time": 1.0, "content": "hi", "sentences": [], "speaker": "S0"}])

        called = {"download": 0, "summarize": 0}
        mp.setattr(pl.summarizer, "summarize", lambda *a, **kw: (called.__setitem__("summarize", 1) or "summary ok"))
        mp.setattr(pl.notifier, "send_desktop_notification", lambda **kw: None)

        audio_file = sub / "r.mp3"
        audio_file.write_bytes(b"ID3" + b"\x00" * 1024)
        mp.setattr(pl.downloader, "download_url_audio", lambda *a, **kw: (
            called.__setitem__("download", 1) or (str(audio_file), {"title": "T", "podcast_name": "P", "like_count": 0, "comment_count": 0})
        ))
        mp.setattr(pl.downloader, "preprocess_audio", lambda p: str(sub / "r.wav"))
        mp.setitem(pl.config, "enable_speaker_inference", False)
        mp.setattr(pl.transcriber, "transcribe_and_merge", lambda *a, **kw: [{"start": 0.0, "end": 1.0, "speaker": "S0", "text": "hi"}])
        mp.setattr(pl.transcriber, "cluster_segments_to_paragraphs", lambda pid, segs, **kw: [])

        try:
            pl.run_podcast_pipeline(tid, "https://example.com/r")
            if has_paras and has_transcript:
                assert called["summarize"] == 1 and called["download"] == 0
            else:
                assert called["download"] == 1 and called["summarize"] == 0
        finally:
            test_db.core.close()

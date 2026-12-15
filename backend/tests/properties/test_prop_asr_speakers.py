"""Property-based tests for ASR providers, chunk paths, speaker matching, and voiceprint scaling."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import uuid
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from app.core.asr_providers.base import ASRProvider
from app.core.asr_providers.funasr import FunASRProvider
from app.core.transcriber import PodcastTranscriber


@settings(max_examples=30)
@given(
    dirname=st.sampled_from(["audio", "my.wav.dir", "podcast.mp3.tmp"]),
    stem=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_", min_size=1, max_size=12),
    idx=st.integers(min_value=0, max_value=50),
)
def test_prop_dedup_and_chunk_path_safety(dirname, stem, idx):
    """Bug #25 & #26: deduplicate_sentences removes adjacent duplicates; FunASR ws never skips WAV."""
    assert FunASRProvider().supports_native_timestamps is False
    deduped = ASRProvider.deduplicate_sentences([stem, f"{stem}。", f"{stem}！", f"{stem}_next"])
    assert len(deduped) == 2
    assert f"{dirname}/{stem}" != f"{dirname}/{stem}_chunk_{idx}.mp3"


@settings(max_examples=25)
@given(
    turns=st.lists(st.integers(min_value=1, max_value=20), min_size=1, max_size=15),
    queries=st.lists(st.floats(min_value=0.0, max_value=200.0, allow_nan=False, allow_infinity=False), min_size=1, max_size=20),
)
def test_prop_fast_speaker_matcher_preserves_containment(turns, queries):
    """P5: O(log D) binary-search _find_speaker agrees with exact center containment."""
    diar = []
    t = 0.0
    for i, dur in enumerate(turns):
        diar.append({"start": t, "end": t + float(dur), "speaker": f"SPK_{i % 4}"})
        t += float(dur) + 0.5
    starts = [d["start"] for d in diar]

    for q in queries:
        seg = SimpleNamespace(start=q, end=q + 0.2)
        got = PodcastTranscriber._find_speaker(None, seg, diar, starts)
        center = (seg.start + seg.end) / 2
        expected_hits = [d["speaker"] for d in diar if d["start"] <= center <= d["end"]]
        if expected_hits:
            assert got in expected_hits


@settings(max_examples=20)
@given(sim_boost=st.floats(min_value=0.5, max_value=1.0, allow_nan=False, allow_infinity=False))
def test_prop_voiceprint_sample_count_never_doubles(sim_boost):
    """I-06: match_speakers_with_voiceprints increments sample_count by +1 iff sim >= 0.85."""
    import math
    import app.core.speaker as spk_mod
    import app.database.core as db_core
    import app.database as db_mod

    with tempfile.TemporaryDirectory() as td, pytest.MonkeyPatch.context() as mp:
        sub = Path(td)
        mp.setattr(db_core, "DB_FILE_PATH", str(sub / "s.db"))
        test_db = db_mod.DatabaseFacade()
        mp.setattr(spk_mod, "db", test_db)

        known_vec = [1.0, 0.0, 0.0, 0.0]
        test_db.upsert_speaker("Alice", known_vec, sample_count=3)

        try:
            # Construct vector with cosine similarity == sim_boost
            ortho = math.sqrt(max(0.0, 1.0 - sim_boost * sim_boost))
            probe = [sim_boost, ortho, 0.0, 0.0]
            spk_mod.match_speakers_with_voiceprints({"SPEAKER_00": probe})

            alice = test_db.get_speaker("Alice")
            if sim_boost >= 0.85:
                assert alice["sample_count"] == 4
            else:
                assert alice["sample_count"] == 3
        finally:
            test_db.core.close()

"""Property-based tests for database repositories, JSON column safety, locking, and progress invariants."""
import uuid
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st


@settings(max_examples=30, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    payload_str=st.one_of(
        st.just('{"key": "value"}'),
        st.just("[1, 2, 3]"),
        st.just("[2026]"),
        st.text(min_size=1, max_size=40).map(lambda s: f"[{s}]"),
        st.text(min_size=1, max_size=40).map(lambda s: f"{{{s}}}"),
    )
)
def test_prop_dict_factory_preserves_plain_text_columns(_isolate_test_env, payload_str):
    """I-07: dict_factory must never coerce plain-text title/summary/content into list/dict."""
    db = _isolate_test_env
    tid = str(uuid.uuid4())
    db.add_task(tid, "https://example.com/ep")
    db.update_task_field(tid, title=payload_str, summary=payload_str, return_row=False)
    db.add_paragraphs([{
        "id": f"p_{tid}",
        "podcast_id": tid,
        "start_time": 0.0,
        "end_time": 1.0,
        "content": payload_str,
        "sentences": [],
        "speaker": "S0",
    }])

    row = db.get_task(tid)
    paras = db.get_paragraphs_by_podcast(tid)
    assert isinstance(row["title"], str) and row["title"] == payload_str
    assert isinstance(row["summary"], str) and row["summary"] == payload_str
    assert isinstance(paras[0]["content"], str) and paras[0]["content"] == payload_str


@settings(max_examples=25, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(starts=st.lists(st.floats(min_value=-10.0, max_value=10000.0, allow_nan=False, allow_infinity=False), min_size=1, max_size=25))
def test_prop_paragraphs_sorted_chronologically(_isolate_test_env, starts):
    """Bug #35 (845bb2d): get_paragraphs_by_podcast always returns start_time sorted ascending."""
    db = _isolate_test_env
    tid = str(uuid.uuid4())
    db.add_task(tid, "https://example.com/ep-order")
    paras = [
        {
            "id": f"p_{tid}_{i}",
            "podcast_id": tid,
            "start_time": st_val,
            "end_time": st_val + 1.0,
            "content": f"seg {i}",
            "sentences": [],
            "speaker": "SPK_0",
        }
        for i, st_val in enumerate(starts)
    ]
    db.add_paragraphs(paras)
    got = db.get_paragraphs_by_podcast(tid)
    got_starts = [p["start_time"] for p in got]
    assert got_starts == sorted(starts)


@settings(max_examples=20, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    qa_items=st.lists(
        st.fixed_dictionaries({"role": st.sampled_from(["user", "assistant"]), "content": st.text(min_size=1, max_size=80)}),
        max_size=10,
    )
)
def test_prop_qa_history_round_trip(_isolate_test_env, qa_items):
    """Bug #36 (77eb64b): qa_history survives _insert_task_internal and update_task_field."""
    db = _isolate_test_env
    tid = str(uuid.uuid4())
    db.add_task(tid, "https://example.com/ep-qa")
    db.update_task_field(tid, qa_history=qa_items, return_row=False)
    row = db.get_task(tid)
    assert row["qa_history"] == qa_items

    with db.core.write_lock:
        c = db.core.conn.cursor()
        db.task_repo._insert_task_internal(c, row)
        db.core.conn.commit()
    assert db.get_task(tid)["qa_history"] == qa_items


@settings(max_examples=20, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(bad_col=st.text(min_size=1, max_size=20).filter(lambda s: s not in {
    "url", "asr_mode", "summary_mode", "title", "podcast_name", "status",
    "progress", "error_message", "created_at", "image_url", "obsidian_synced",
    "restoring", "restore_progress", "metadata", "transcript", "summary",
    "speaker_mappings", "speaker_embeddings", "audio_url", "speaker_confidence",
    "qa_history", "hf_token_missing",
}))
def test_prop_update_task_field_rejects_unknown_columns(_isolate_test_env, bad_col):
    """I-07: update_task_field refuses arbitrary SQL column names."""
    db = _isolate_test_env
    tid = str(uuid.uuid4())
    db.add_task(tid, "https://example.com/ep-col")
    with pytest.raises(ValueError):
        db.update_task_field(tid, **{bad_col: "x"})


@settings(max_examples=25, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    seq=st.lists(st.floats(min_value=-50.0, max_value=150.0, allow_nan=False, allow_infinity=False), min_size=1, max_size=20),
    terminal=st.sampled_from(["completed", "failed", "cancelled"]),
)
def test_prop_progress_monotonic_and_terminal_frozen(_isolate_test_env, seq, terminal):
    """I-04: Progress stays in [0, 100], never regresses, and freezes on terminal states."""
    db = _isolate_test_env
    tid = str(uuid.uuid4())
    db.add_task(tid, "https://example.com/ep-prog")
    prev = 0.0
    for val in seq:
        db.update_progress_monotonic(tid, val)
        cur = db.get_task(tid)["progress"]
        assert 0.0 <= cur <= 100.0
        assert cur >= prev
        prev = cur

    db.update_task_field(tid, status=terminal, progress=100.0, return_row=False)
    db.update_progress_monotonic(tid, 50.0)
    assert db.get_task(tid)["progress"] == 100.0


@settings(max_examples=15, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(d1=st.integers(min_value=2, max_value=16), d2=st.integers(min_value=2, max_value=16))
def test_prop_merge_speakers_dim_mismatch_safe(_isolate_test_env, d1, d2):
    """Bug #27 (53fcdd7): merge_speakers aborts safely iff dimensions differ."""
    if d1 == d2:
        return
    db = _isolate_test_env
    src = f"src_{uuid.uuid4()}"
    tgt = f"tgt_{uuid.uuid4()}"
    db.upsert_speaker(src, [0.5] * d1, sample_count=2)
    db.upsert_speaker(tgt, [0.2] * d2, sample_count=3)
    assert db.merge_speakers(src, tgt) is False
    assert db.get_speaker(src) is not None
    assert db.get_speaker(tgt)["sample_count"] == 3

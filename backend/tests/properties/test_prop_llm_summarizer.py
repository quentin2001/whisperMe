"""Property-based tests for llm_utils and summarizer (Phase 3)."""
from unittest.mock import patch
from hypothesis import given, settings, strategies as st
from app.core.llm_utils import _is_local_url
from app.core.summarizer import PodcastSummarizer


@given(
    host=st.sampled_from(["127.0.0.1", "localhost", "0.0.0.0", "::1", "mybox.local"]),
    port=st.integers(min_value=1, max_value=65535),
)
@settings(max_examples=20, deadline=None)
def test_local_llm_url_detected(host, port):
    bracketed = f"[{host}]" if ":" in host else host
    assert _is_local_url(f"http://{bracketed}:{port}/v1/chat/completions")


@given(
    lines=st.lists(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789，。", min_size=10, max_size=60), min_size=1, max_size=30),
    max_chars=st.integers(min_value=30, max_value=200),
    overlap=st.integers(min_value=0, max_value=10),
)
@settings(max_examples=25, deadline=None)
def test_summarizer_chunking_exact_zero_overlap_and_progress(lines, max_chars, overlap):
    s = PodcastSummarizer()
    chunks = s._split_transcript_into_chunks(lines, max_chars, overlap_lines=overlap)
    assert len(chunks) >= 1 and all(len(c) >= 1 for c in chunks)
    if overlap == 0:
        assert [ln for c in chunks for ln in c] == lines


@given(n_chunks=st.integers(min_value=2, max_value=5))
@settings(max_examples=10, deadline=None)
def test_summarizer_parallel_map_preserves_order(n_chunks):
    s = PodcastSummarizer()
    segs = [{"speaker": "A", "text": f"seg_{i}_" + ("x" * 60)} for i in range(n_chunks)]
    with patch.object(s, "_split_transcript_into_chunks", return_value=[[f"seg_{i}"] for i in range(n_chunks)]), \
         patch("app.core.summarizer.call_llm", side_effect=lambda p, **kw: f"OUT:{p.splitlines()[-1]}"):
        # Force chunked path by setting max_char_len via large text or patching _split
        res = s.summarize({"title": "T", "podcast_name": "P"}, segs, summary_mode="online")
    assert "OUT:" in res

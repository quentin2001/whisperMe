"""Property-based tests for formatters, pdf_formatter, and docx_formatter (Phase 3)."""
import io
import re
import zipfile
from hypothesis import given, settings, strategies as st
from app.utils.formatters import format_markdown, format_srt, format_vtt
from app.utils.pdf_formatter import _format_seconds, transform_summary_markdown_to_html, transform_transcript_to_html
from app.utils.docx_formatter import generate_summary_docx, generate_transcript_docx


@given(
    items=st.lists(
        st.fixed_dictionaries({
            "start": st.floats(min_value=0, max_value=3600, allow_nan=False, allow_infinity=False),
            "end": st.floats(min_value=0, max_value=3600, allow_nan=False, allow_infinity=False),
            "speaker": st.text(min_size=1, max_size=12),
            "text": st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 ", min_size=1, max_size=40),
        }),
        min_size=1,
        max_size=10,
    )
)
@settings(max_examples=25, deadline=None)
def test_formatters_accept_start_end_keys(items):
    srt = format_srt(items, lambda s: s)
    vtt = format_vtt(items, lambda s: s)
    md = format_markdown({"title": "T"}, items, lambda s: s)
    assert "-->" in srt
    assert vtt.startswith("WEBVTT")
    assert "# T" in md


@given(payload=st.sampled_from(["<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<b>xss</b>"]))
@settings(max_examples=10, deadline=None)
def test_pdf_html_escapes_xss(payload):
    html_sum = transform_summary_markdown_to_html({"title": payload, "podcast_name": payload}, payload)
    html_tr = transform_transcript_to_html({"title": payload, "podcast_name": payload}, [{"start": 0, "end": 1, "speaker": payload, "text": payload}], lambda s: s)
    assert "<script>" not in html_sum and "<script>" not in html_tr
    assert not re.search(r"<[^>]+onerror=", html_sum.split("<body>", 1)[-1], re.I)
    assert not re.search(r"<[^>]+onerror=", html_tr.split("<body>", 1)[-1], re.I)


@given(val=st.one_of(st.none(), st.integers(min_value=-100, max_value=50000), st.text(max_size=12)))
@settings(max_examples=30, deadline=None)
def test_pdf_format_seconds_total(val):
    out = _format_seconds(val)
    assert isinstance(out, str) and ":" in out


@given(
    title=st.text(alphabet="abc123测试 ", min_size=1, max_size=30),
    md=st.sampled_from(["# H1\n\n- item\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", "> quote\n\n```python\nx=1\n```"]),
)
@settings(max_examples=15, deadline=None)
def test_docx_generators_produce_valid_zip(title, md):
    b1 = generate_transcript_docx({"title": title, "podcast_name": "P"}, [{"start": 0, "end": 2, "speaker": "S", "text": "hello"}], lambda s: s)
    b2 = generate_summary_docx({"title": title, "podcast_name": "P", "summary": md})
    for buf in (b1, b2):
        assert isinstance(buf, io.BytesIO) and buf.tell() == 0
        with zipfile.ZipFile(buf) as zf:
            assert "word/document.xml" in zf.namelist()

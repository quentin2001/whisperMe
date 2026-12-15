"""Property-based tests for skill delivery_export and packaging rules (Phase 3)."""
import importlib.util
from pathlib import Path
from hypothesis import given, settings, strategies as st

_ROOT = Path(__file__).resolve().parents[3]
_EXP_PATH = _ROOT / ".agents" / "skills" / "esheep-whisperme-insight" / "scripts" / "delivery_export.py"
_spec = importlib.util.spec_from_file_location("delivery_export", _EXP_PATH)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)


@given(name=st.text(min_size=0, max_size=120))
@settings(max_examples=40, deadline=None)
def test_sanitize_filename_removes_illegal_chars(name):
    clean = _mod.sanitize_filename(name)
    assert len(clean) >= 1 and len(clean) <= 60
    for bad in '<>:"/\\|?*\n\r\t':
        assert bad not in clean


@given(text=st.text(alphabet="嗯啊呃额哦对吧你好世界，。", min_size=0, max_size=80))
@settings(max_examples=40, deadline=None)
def test_denoise_text_idempotent(text):
    once = _mod.denoise_text(text)
    twice = _mod.denoise_text(once)
    assert once == twice

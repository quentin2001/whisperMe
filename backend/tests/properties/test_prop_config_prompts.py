"""Property-based tests for config and prompt_manager (Phase 3)."""
import json
from unittest.mock import patch
from hypothesis import given, settings, strategies as st
from app.core import prompt_manager


@given(
    tpl_id=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-", min_size=1, max_size=24),
    content=st.text(min_size=1, max_size=300),
)
@settings(max_examples=20, deadline=None)
def test_prompt_manager_roundtrip_and_isolation(tmp_path_factory, tpl_id, content):
    pfile = tmp_path_factory.mktemp("pm") / "prompt.json"
    with patch.object(prompt_manager, "PROMPT_FILE", pfile):
        prompt_manager.save_prompt({"custom_templates": {tpl_id: {"name": tpl_id, "prompt": content}}, "default_template_id": tpl_id})
        loaded = prompt_manager.load_prompt()
        assert loaded["custom_templates"][tpl_id]["prompt"] == content
        assert prompt_manager.get_template_prompt(tpl_id) == content


@given(key=st.sampled_from(["standard", "concise", "deep"]))
@settings(max_examples=9, deadline=None)
def test_builtin_templates_nonempty(tmp_path_factory, key):
    pfile = tmp_path_factory.mktemp("pm_bi") / "prompt.json"
    with patch.object(prompt_manager, "PROMPT_FILE", pfile):
        tpl = prompt_manager.get_template_prompt(key)
        assert isinstance(tpl, str) and len(tpl) > 20
        assert json.loads(pfile.read_text(encoding="utf-8"))["default_template_id"] == "standard"

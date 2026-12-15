"""Cross-layer contract, LOC budget, and AGENTS.md packaging invariants."""
import re
from pathlib import Path
from app.config import ACTIVE_TASK_STATUSES, EXPORTABLE_TASK_STATUSES

ROOT = Path(__file__).resolve().parents[3]


def _count_loc(rel_dir: str, exts: set[str], excl: tuple[str, ...] = ()) -> int:
    base = ROOT / rel_dir
    return sum(
        sum(1 for _ in p.open(encoding="utf-8", errors="ignore"))
        for p in base.rglob("*")
        if p.is_file() and p.suffix in exts and not any(x in p.parts for x in excl)
    )


def test_codebase_loc_budget_at_least_50_percent_reduced():
    backend = _count_loc("backend/app", {".py"})
    scripts = _count_loc("scripts", {".py"})
    agents = _count_loc(".agents/skills/esheep-whisperme-insight/scripts", {".py"})
    frontend = _count_loc("frontend/src", {".js", ".jsx", ".css"}, ("tests",))
    total = backend + scripts + agents + frontend

    assert backend <= 6250, f"backend/app LOC {backend} > 6250"
    assert scripts <= 630, f"scripts LOC {scripts} > 630"
    assert agents <= 360, f".agents scripts LOC {agents} > 360"
    assert frontend <= 4000, f"frontend/src LOC {frontend} > 4000"
    assert total <= 11450, f"Total LOC {total} > 11450 (50% of 22,921)"


def test_cross_layer_active_task_statuses_parity():
    val_js = (ROOT / "frontend" / "src" / "utils" / "validation.js").read_text(encoding="utf-8")
    m = re.search(r"ACTIVE_TASK_STATUSES\s*=\s*new Set\(\[(.*?)\]\)", val_js, re.S)
    assert m, "ACTIVE_TASK_STATUSES not found in frontend/src/utils/validation.js"
    fe_statuses = set(re.findall(r'"([a-z_]+)"', m.group(1)))
    assert fe_statuses == set(ACTIVE_TASK_STATUSES)
    assert not (set(ACTIVE_TASK_STATUSES) & {"completed", "failed", "cancelled"})
    assert "completed" in EXPORTABLE_TASK_STATUSES


def test_agents_md_packaging_and_launcher_invariants():
    assert (ROOT / "start.bat").is_file()
    assert (ROOT / "start.sh").is_file()

    build_src = (ROOT / "scripts" / "build_release.py").read_text(encoding="utf-8")
    assert "--extra-index-url" in build_src
    assert "https://download.pytorch.org/whl/cpu" in build_src
    for pruned in ("include", "test", ".lib"):
        assert pruned in build_src

    sys_src = (ROOT / "backend" / "app" / "routers" / "system.py").read_text(encoding="utf-8")
    for preserved in ("config.json", "prompt.json", "data", "downloads", "logs"):
        assert preserved in sys_src

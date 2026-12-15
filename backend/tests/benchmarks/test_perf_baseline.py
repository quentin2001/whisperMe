"""
Baseline & target performance benchmarks for whisperMe.
Measures current hot-path latencies in isolated temporary environments so
100x+ speedups from Phases 1-4 can be verified objectively before/after.
"""
import os
import sys
import time
import tempfile
import subprocess
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def test_benchmark_cold_import_ms():
    """Measure cold Python startup import of app.config + app.routers.tasks."""
    code = (
        "import time, sys; "
        f"sys.path.insert(0, {str(BACKEND_DIR)!r}); "
        "t0 = time.perf_counter(); "
        "import app.config; "
        "t1 = time.perf_counter(); "
        "import app.routers.tasks; "
        "t2 = time.perf_counter(); "
        "print(f'config_ms={(t1-t0)*1000:.2f} tasks_ms={(t2-t1)*1000:.2f} total_ms={(t2-t0)*1000:.2f}')"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    print(res.stdout.strip())
    assert "total_ms=" in res.stdout


def test_benchmark_speaker_matching_scaling():
    """Benchmark _find_speaker on 4,000 transcript segments x 800 diarization turns."""
    from types import SimpleNamespace
    from app.core.transcriber import PodcastTranscriber

    diar = [{"start": float(i * 5), "end": float(i * 5 + 4), "speaker": f"SPK_{i % 5}"} for i in range(800)]
    segs = [SimpleNamespace(start=float(s), end=float(s + 0.5)) for s in range(4000)]
    t0 = time.perf_counter()
    for seg in segs:
        PodcastTranscriber._find_speaker(None, seg, diar)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    print(f"speaker_match_4000x800_ms={elapsed_ms:.2f}")
    assert elapsed_ms >= 0.0


def test_benchmark_db_progress_ticks(tmp_path, monkeypatch):
    """Benchmark 500 progress update ticks on TaskRepository."""
    import app.database.core as db_core
    import app.database as db_mod

    monkeypatch.setattr(db_core, "DB_FILE_PATH", str(tmp_path / "bench.db"))
    db = db_mod.DatabaseFacade()
    db.add_task("bench-1", "https://example.com/1")
    db.update_task_field(
        "bench-1",
        transcript=[{"start": i, "end": i + 1, "text": "word " * 20} for i in range(1500)],
        metadata={"duration": "50:00", "comments": [{"author": "a", "content": "b"}] * 30},
    )

    t0 = time.perf_counter()
    for i in range(500):
        db.update_task_field("bench-1", progress=round(10.0 + (i / 500) * 20.0, 2))
    elapsed_ms = (time.perf_counter() - t0) * 1000
    print(f"db_500_ticks_ms={elapsed_ms:.2f}")
    assert elapsed_ms >= 0.0

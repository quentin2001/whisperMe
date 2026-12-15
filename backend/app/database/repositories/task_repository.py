import json
from datetime import datetime
from app.config import config

ALLOWED_TASK_COLUMNS = frozenset({
    "url", "asr_mode", "summary_mode", "title", "podcast_name", "status",
    "progress", "error_message", "created_at", "image_url", "obsidian_synced",
    "restoring", "restore_progress", "metadata", "transcript", "summary",
    "speaker_mappings", "speaker_embeddings", "audio_url", "speaker_confidence",
    "qa_history", "hf_token_missing",
})

TERMINAL_TASK_STATUSES = frozenset({"completed", "failed", "cancelled"})


def _parse_json_field(val, default):
    if val is None:
        return default
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return default
    return val


def _hydrate_task_row(row: dict | None) -> dict | None:
    if not row:
        return None
    row["obsidian_synced"] = bool(row.get("obsidian_synced"))
    row["restoring"] = bool(row.get("restoring"))
    row["hf_token_missing"] = bool(row.get("hf_token_missing", False))
    meta = _parse_json_field(row.get("metadata"), {})
    if not isinstance(meta, dict):
        meta = {}
    row["metadata"] = meta
    row["duration"] = meta.get("duration", "00:00")
    return row


class TaskRepository:
    def __init__(self, core):
        self.core = core

    def _insert_task_internal(self, c, t: dict):
        c.execute(
            """INSERT OR REPLACE INTO tasks
            (id, url, asr_mode, summary_mode, title, podcast_name, status, progress, error_message, created_at, image_url,
             obsidian_synced, restoring, restore_progress, metadata, transcript, summary, speaker_mappings, speaker_embeddings,
             audio_url, speaker_confidence, qa_history, hf_token_missing)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                t.get("id"), t.get("url"), t.get("asr_mode", "local"), t.get("summary_mode", "local"),
                t.get("title"), t.get("podcast_name"), t.get("status"), t.get("progress"), t.get("error_message"),
                t.get("created_at"), t.get("image_url"), bool(t.get("obsidian_synced")), bool(t.get("restoring")),
                t.get("restore_progress", 0), json.dumps(t.get("metadata", {}), ensure_ascii=False),
                json.dumps(t.get("transcript", []), ensure_ascii=False), t.get("summary", ""),
                json.dumps(t.get("speaker_mappings", {}), ensure_ascii=False),
                json.dumps(t.get("speaker_embeddings", {}), ensure_ascii=False), t.get("audio_url", ""),
                json.dumps(t.get("speaker_confidence", {}), ensure_ascii=False),
                json.dumps(t.get("qa_history") or [], ensure_ascii=False), bool(t.get("hf_token_missing", False)),
            ),
        )

    def get_all_tasks(self) -> list[dict]:
        c = self.core.conn.cursor()
        c.execute("""SELECT id, url, asr_mode, summary_mode, title, podcast_name, status, progress, created_at,
                     error_message, obsidian_synced, image_url, restoring, restore_progress, audio_url, metadata
                     FROM tasks ORDER BY created_at DESC""")
        tasks_list = []
        for r in c.fetchall():
            meta = _parse_json_field(r.get("metadata"), {})
            meta = meta if isinstance(meta, dict) else {}
            r.update({
                "like_count": meta.get("like_count", 0), "comment_count": meta.get("comment_count", 0),
                "obsidian_synced": bool(r.get("obsidian_synced")), "restoring": bool(r.get("restoring")),
                "duration": meta.get("duration", "00:00"),
                "metadata": {"pub_date": meta.get("pub_date", ""), "source": meta.get("source", ""), "duration": meta.get("duration", "00:00")},
            })
            tasks_list.append(r)
        return tasks_list

    def get_task(self, task_id: str) -> dict | None:
        c = self.core.conn.cursor()
        c.execute("SELECT * FROM tasks WHERE id=?", (task_id,))
        return _hydrate_task_row(c.fetchone())

    def get_task_by_url(self, url: str) -> dict | None:
        c = self.core.conn.cursor()
        c.execute("SELECT * FROM tasks WHERE url=? ORDER BY created_at DESC LIMIT 1", (url,))
        return _hydrate_task_row(c.fetchone())

    def get_next_pending_task(self) -> dict | None:
        c = self.core.conn.cursor()
        c.execute("SELECT * FROM tasks WHERE status='pending' ORDER BY created_at ASC LIMIT 1")
        return _hydrate_task_row(c.fetchone())

    def get_task_queue_position(self, task_id: str, current_task_id: str = None) -> int:
        if current_task_id == task_id:
            return 0
        c = self.core.conn.cursor()
        c.execute("SELECT created_at, status FROM tasks WHERE id=?", (task_id,))
        target = c.fetchone()
        if not target or target["status"] != "pending":
            return -1
        c.execute("SELECT COUNT(*) as cnt FROM tasks WHERE status='pending' AND created_at < ?", (target["created_at"],))
        row = c.fetchone()
        return row["cnt"] + 1 if row else -1

    def add_task(self, task_id: str, url: str, asr_mode: str = "local", summary_mode: str = "local") -> dict:
        new_task = {
            "id": task_id, "url": url, "asr_mode": asr_mode, "summary_mode": summary_mode,
            "title": "等待解析中...", "podcast_name": "等待解析...", "status": "pending", "progress": 0.0,
            "error_message": None, "created_at": datetime.now().isoformat(), "image_url": "",
            "obsidian_synced": False, "restoring": False, "restore_progress": 0, "audio_url": "",
            "metadata": {
                "title": "等待解析中...", "podcast_name": "等待解析...", "shownotes": "",
                "like_count": 0, "comment_count": 0, "comments": [], "image_url": "", "source": "unknown",
                "enable_speaker_inference": config.get("enable_speaker_inference", True),
            },
            "transcript": [], "summary": "", "speaker_mappings": {}, "speaker_embeddings": {},
            "speaker_confidence": {}, "qa_history": [], "hf_token_missing": False,
        }
        with self.core.write_lock:
            self._insert_task_internal(self.core.conn.cursor(), new_task)
            self.core.conn.commit()
        return new_task

    def update_task_field(self, task_id: str, return_row: bool = True, **kwargs) -> dict | None:
        if not kwargs:
            return self.get_task(task_id) if return_row else None
        set_clauses, values = [], []
        for key, val in kwargs.items():
            if key not in ALLOWED_TASK_COLUMNS:
                raise ValueError(f"Unsupported task column update: {key}")
            set_clauses.append(f"{key}=?")
            values.append(json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else (int(val) if isinstance(val, bool) else val))
        values.append(task_id)
        with self.core.write_lock:
            self.core.conn.execute(f"UPDATE tasks SET {', '.join(set_clauses)} WHERE id=?", values)
            self.core.conn.commit()
        return self.get_task(task_id) if return_row else None

    def update_progress_monotonic(self, task_id: str, progress: float) -> None:
        """Advance progress monotonically in [0, 100] unless task is already in a terminal state."""
        clamped = max(0.0, min(100.0, float(progress)))
        with self.core.write_lock:
            self.core.conn.execute(
                """UPDATE tasks
                   SET progress = MAX(COALESCE(progress, 0.0), ?)
                   WHERE id = ? AND status NOT IN ('completed', 'failed', 'cancelled')""",
                (clamped, task_id),
            )
            self.core.conn.commit()

    def delete_task(self, task_id: str) -> bool:
        with self.core.write_lock:
            c = self.core.conn.cursor()
            c.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            if c.rowcount > 0:
                c.execute("DELETE FROM paragraphs WHERE podcast_id=?", (task_id,))
                self.core.conn.commit()
                return True
            return False

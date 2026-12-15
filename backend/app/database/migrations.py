import json
import os
from datetime import datetime
from app.config import PROJECT_DIR


def init_schema(core):
    with core.write_lock:
        c = core.conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY, url TEXT, asr_mode TEXT, summary_mode TEXT, title TEXT, podcast_name TEXT,
            status TEXT, progress REAL, error_message TEXT, created_at TEXT, image_url TEXT,
            obsidian_synced BOOLEAN, restoring BOOLEAN, restore_progress REAL, metadata TEXT, transcript TEXT,
            summary TEXT, speaker_mappings TEXT, speaker_embeddings TEXT, audio_url TEXT,
            speaker_confidence TEXT, qa_history TEXT, hf_token_missing BOOLEAN DEFAULT 0
        )""")
        for idx_sql in (
            "CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)",
            "CREATE INDEX IF NOT EXISTS idx_tasks_created_at ON tasks(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_tasks_url ON tasks(url)",
        ):
            c.execute(idx_sql)

        c.execute("""CREATE TABLE IF NOT EXISTS paragraphs (
            id TEXT PRIMARY KEY, podcast_id TEXT, start_time REAL, end_time REAL, content TEXT,
            sentences TEXT, speaker TEXT, FOREIGN KEY(podcast_id) REFERENCES tasks(id) ON DELETE CASCADE
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_paragraphs_podcast_id ON paragraphs(podcast_id)")
        c.execute("""CREATE TABLE IF NOT EXISTS speakers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, embedding TEXT NOT NULL,
            sample_count INTEGER DEFAULT 1, last_seen_at TEXT,
            created_at TEXT DEFAULT (datetime('now')), updated_at TEXT DEFAULT (datetime('now'))
        )""")
        core.conn.commit()


def run_migrations(core, facade):
    """Run incremental schema migrations & one-time legacy JSON imports."""
    old_json_path = os.path.join(PROJECT_DIR, "tasks_db.json")
    with core.write_lock:
        c = core.conn.cursor()
        c.execute("SELECT COUNT(*) as count FROM tasks")
        if c.fetchone()["count"] == 0 and os.path.exists(old_json_path):
            try:
                with open(old_json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for t in data.get("tasks", []):
                    facade.task_repo._insert_task_internal(c, t)
                for p in data.get("paragraphs", []):
                    facade.paragraph_repo._insert_paragraph_internal(c, p)
                core.conn.commit()
                os.rename(old_json_path, old_json_path + ".bak")
            except Exception as e:
                print(f"❌ [MIGRATION] 迁移失败: {e}")
                core.conn.rollback()

        c.execute("PRAGMA table_info(tasks)")
        existing_cols = {info["name"] for info in c.fetchall()}
        for col, col_type in (
            ("audio_url", "TEXT"),
            ("speaker_confidence", "TEXT"),
            ("qa_history", "TEXT"),
            ("hf_token_missing", "BOOLEAN"),
        ):
            if col not in existing_cols:
                try:
                    c.execute(f"ALTER TABLE tasks ADD COLUMN {col} {col_type}")
                    core.conn.commit()
                except Exception as e:
                    print(f"❌ [MIGRATION] Add column {col} failed: {e}")
                    core.conn.rollback()

        fingerprints_json = os.path.join(PROJECT_DIR, "speaker_fingerprints.json")
        if os.path.exists(fingerprints_json):
            c.execute("SELECT COUNT(*) as cnt FROM speakers")
            if c.fetchone()["cnt"] == 0:
                try:
                    with open(fingerprints_json, "r", encoding="utf-8") as f:
                        fingerprints = json.load(f)
                    now_iso = datetime.now().isoformat()
                    for name, emb in fingerprints.items():
                        c.execute(
                            "INSERT OR IGNORE INTO speakers (name, embedding, sample_count, last_seen_at) VALUES (?, ?, 1, ?)",
                            (name, json.dumps(emb, ensure_ascii=False), now_iso),
                        )
                    core.conn.commit()
                    os.rename(fingerprints_json, fingerprints_json + ".bak")
                except Exception:
                    core.conn.rollback()

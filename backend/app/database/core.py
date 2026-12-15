import json
import os
import sqlite3
import threading
from app.config import STORAGE_BASE

DB_FILE_PATH = os.path.join(STORAGE_BASE, "whisperMe.db")

JSON_COLUMNS = frozenset({
    "metadata",
    "transcript",
    "speaker_mappings",
    "speaker_embeddings",
    "speaker_confidence",
    "qa_history",
    "sentences",
})


def dict_factory(cursor, row):
    d = {}
    for idx, col in enumerate(cursor.description):
        col_name = col[0]
        val = row[idx]
        if col_name in JSON_COLUMNS and isinstance(val, str):
            if (val.startswith("{") and val.endswith("}")) or (val.startswith("[") and val.endswith("]")):
                try:
                    val = json.loads(val)
                except Exception:
                    pass
        d[col_name] = val
    return d


class DatabaseCore:
    def __init__(self):
        self._local = threading.local()
        self.write_lock = threading.Lock()

    @property
    def conn(self):
        if not hasattr(self._local, "conn"):
            conn = sqlite3.connect(DB_FILE_PATH, check_same_thread=False, timeout=30.0)
            conn.row_factory = dict_factory
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=30000;")
            self._local.conn = conn
        return self._local.conn

    def close(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            finally:
                delattr(self._local, "conn")

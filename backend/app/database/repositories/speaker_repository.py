import json
from datetime import datetime


def _parse_emb(val) -> list:
    if isinstance(val, str):
        try:
            val = json.loads(val)
        except Exception:
            return []
    return val if isinstance(val, list) else []


class SpeakerRepository:
    def __init__(self, core):
        self.core = core

    def get_all_speakers(self) -> list[dict]:
        c = self.core.conn.cursor()
        c.execute("SELECT id, name, sample_count, last_seen_at, created_at, updated_at FROM speakers ORDER BY sample_count DESC, name ASC")
        return c.fetchall()

    def get_speaker(self, name: str) -> dict | None:
        c = self.core.conn.cursor()
        c.execute("SELECT * FROM speakers WHERE name=?", (name,))
        return c.fetchone()

    def get_all_speakers_with_embeddings(self) -> dict:
        c = self.core.conn.cursor()
        c.execute("SELECT name, embedding, sample_count FROM speakers")
        return {
            r["name"]: {"embedding": emb, "sample_count": r.get("sample_count", 1)}
            for r in c.fetchall()
            if (emb := _parse_emb(r["embedding"]))
        }

    def upsert_speaker(self, name: str, embedding: list[float], sample_count: int = 1) -> bool:
        inc = max(1, int(sample_count))
        with self.core.write_lock:
            c = self.core.conn.cursor()
            c.execute("SELECT * FROM speakers WHERE name=?", (name,))
            existing = c.fetchone()
            now = datetime.now().isoformat()
            if existing:
                old_emb = _parse_emb(existing["embedding"])
                if len(old_emb) != len(embedding) or not embedding:
                    return False
                old_count = max(1, int(existing.get("sample_count", 1)))
                new_count = old_count + inc
                weighted = [(old_emb[i] * old_count + embedding[i] * inc) / new_count for i in range(len(embedding))]
                c.execute("UPDATE speakers SET embedding=?, sample_count=?, last_seen_at=?, updated_at=? WHERE name=?", (json.dumps(weighted, ensure_ascii=False), new_count, now, now, name))
            else:
                c.execute("INSERT INTO speakers (name, embedding, sample_count, last_seen_at, created_at, updated_at) VALUES (?,?,?,?,?,?)", (name, json.dumps(embedding, ensure_ascii=False), inc, now, now, now))
            self.core.conn.commit()
            return True

    def merge_speakers(self, source_name: str, target_name: str) -> bool:
        with self.core.write_lock:
            c = self.core.conn.cursor()
            c.execute("SELECT * FROM speakers WHERE name=?", (source_name,))
            source = c.fetchone()
            c.execute("SELECT * FROM speakers WHERE name=?", (target_name,))
            target = c.fetchone()
            if not source or not target:
                return False
            s_emb, t_emb = _parse_emb(source["embedding"]), _parse_emb(target["embedding"])
            if len(s_emb) != len(t_emb) or not s_emb:
                return False
            s_count, t_count = max(1, int(source.get("sample_count", 1))), max(1, int(target.get("sample_count", 1)))
            new_count = s_count + t_count
            weighted = [(s_emb[i] * s_count + t_emb[i] * t_count) / new_count for i in range(len(t_emb))]
            c.execute("UPDATE speakers SET embedding=?, sample_count=?, updated_at=? WHERE name=?", (json.dumps(weighted, ensure_ascii=False), new_count, datetime.now().isoformat(), target_name))
            c.execute("DELETE FROM speakers WHERE name=?", (source_name,))
            self.core.conn.commit()
            return True

    def delete_speaker(self, name: str) -> bool:
        """从声纹库原子删除指定说话人"""
        with self.core.write_lock:
            c = self.core.conn.cursor()
            c.execute("DELETE FROM speakers WHERE name=?", (name,))
            deleted = c.rowcount > 0
            if deleted:
                self.core.conn.commit()
            return deleted

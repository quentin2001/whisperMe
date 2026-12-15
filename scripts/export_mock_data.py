import json
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8")
db_path = next((p for p in (os.path.join("data", "whisperMe.db"), "whisperMe.db", os.path.join("..", "data", "whisperMe.db"), os.path.join("..", "whisperMe.db")) if os.path.exists(p)), None)
if not db_path:
    sys.exit("Database not found.")

conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cur = conn.cursor()
cur.execute("SELECT * FROM tasks WHERE status = 'completed' AND image_url IS NOT NULL AND image_url != '' ORDER BY created_at DESC")
rows = cur.fetchall()

def _parse(val, default):
    if not val:
        return default
    try:
        return json.loads(val)
    except Exception:
        return default

mock_tasks = []
for row in rows:
    t = dict(row)
    cur.execute("SELECT * FROM paragraphs WHERE podcast_id = ? ORDER BY start_time", (t["id"],))
    paragraphs = [dict(p) for p in cur.fetchall()]
    for p in paragraphs:
        if isinstance(p.get("sentences"), str):
            p["sentences"] = _parse(p["sentences"], [])
    meta = _parse(t.get("metadata"), {})
    audio_url = next((u for u in (meta.get("audio_url"), t.get("audio_url")) if isinstance(u, str) and u.startswith(("http://", "https://"))), "https://www.w3schools.com/html/horse.mp3")
    mock_tasks.append({
        "id": t["id"], "url": t["url"], "asr_mode": t.get("asr_mode", "online"), "summary_mode": t.get("summary_mode", "online"),
        "title": t["title"], "podcast_name": t["podcast_name"], "status": t["status"], "progress": t["progress"],
        "created_at": t["created_at"], "image_url": t["image_url"], "summary": t["summary"], "audio_url": audio_url,
        "metadata": meta, "speaker_mappings": _parse(t.get("speaker_mappings"), {}), "paragraphs": paragraphs, "cards": [],
        "qa_history": _parse(t.get("qa_history"), []),
    })

out_path = os.path.join("frontend" if os.path.exists("frontend") else os.path.join("..", "frontend"), "public", "mockData.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump({"MOCK_TASKS": mock_tasks}, f, ensure_ascii=False)
conn.close()
print(f"✅ Exported {len(mock_tasks)} tasks to {out_path}")

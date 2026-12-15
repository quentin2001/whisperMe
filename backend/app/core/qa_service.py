"""Shared Podcast Q&A service used by both REST API (/api/tasks/{id}/qa) and MCP server."""
from concurrent.futures import ThreadPoolExecutor
from app.config import config
from app.core.llm_utils import call_llm


def build_qa_transcript_lines(task: dict, paragraphs: list[dict]) -> list[str]:
    speaker_mappings = task.get("speaker_mappings") or {}
    lines: list[str] = []
    if paragraphs:
        for p in paragraphs:
            raw_sp = p.get("speaker", "")
            sp = speaker_mappings.get(raw_sp, raw_sp) or "发言人"
            txt = (p.get("content") or p.get("text") or "").strip()
            if txt:
                lines.append(f"[{sp}]: {txt}")
    else:
        for seg in task.get("transcript") or []:
            raw_sp = seg.get("speaker", "")
            sp = speaker_mappings.get(raw_sp, raw_sp) or "发言人"
            txt = (seg.get("text") or "").strip()
            if txt:
                lines.append(f"[{sp}]: {txt}")
    return lines


def answer_podcast_question(task: dict, paragraphs: list[dict], question: str, history: list[dict] | None = None) -> str:
    """Answer a question grounded strictly in the podcast transcript (concurrent online chunking)."""
    lines = build_qa_transcript_lines(task, paragraphs)
    if not lines:
        raise ValueError("该播客暂无转录文本，无法进行问答")

    title = task.get("title") or "未命名播客"
    podcast_name = task.get("podcast_name") or ""
    summary_mode = task.get("summary_mode") or config.get("summary_mode", "local")
    full_text = "\n".join(lines)
    max_chars = 60000 if summary_mode == "online" else 18000

    history_block = ""
    if history:
        recent = history[-6:]
        hist_lines = [f"{'用户' if h.get('role') == 'user' else '助手'}: {h.get('content', '')}" for h in recent if h.get("content")]
        if hist_lines:
            history_block = "\n\n近期对话上下文:\n" + "\n".join(hist_lines)

    if len(full_text) <= max_chars:
        prompt = (
            f"请严格基于以下播客转录内容回答用户问题。若文中未提及，请如实说明。\n\n"
            f"播客: 《{title}》({podcast_name}){history_block}\n\n"
            f"转录正文:\n---\n{full_text}\n---\n\n"
            f"用户问题: {question}"
        )
        return call_llm(prompt, summary_mode=summary_mode, label="播客问答", timeout=180.0)

    # Chunked Map-Reduce for long transcripts
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for line in lines:
        if cur_len + len(line) + 1 > max_chars and cur:
            chunks.append("\n".join(cur))
            cur = cur[-5:] if len(cur) > 5 else []
            cur_len = sum(len(x) + 1 for x in cur)
        cur.append(line)
        cur_len += len(line) + 1
    if cur:
        chunks.append("\n".join(cur))

    def _ask_chunk(args):
        idx, chunk_txt = args
        p = (
            f"请严格基于以下第 {idx+1}/{len(chunks)} 段播客转录内容回答问题。"
            f"若本段完全未涉及该问题，请只回复「此部分无相关信息」。\n\n"
            f"播客: 《{title}》\n片段:\n{chunk_txt}\n\n问题: {question}"
        )
        return call_llm(p, summary_mode=summary_mode, label=f"播客问答分片{idx+1}", timeout=180.0)

    if summary_mode == "online" and len(chunks) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(chunks))) as pool:
            raw_answers = list(pool.map(_ask_chunk, enumerate(chunks)))
    else:
        raw_answers = [_ask_chunk((i, ch)) for i, ch in enumerate(chunks)]

    relevant = [a for a in raw_answers if a and "此部分无相关信息" not in a]
    if not relevant:
        return "抱歉，整期播客的转录内容中均未找到与该问题直接相关的讨论。"
    if len(relevant) == 1:
        return relevant[0]

    merge_prompt = (
        f"请综合以下播客各分段提取的回答，为用户问题输出一份连贯、准确、无重复的最终答复。\n\n"
        f"播客: 《{title}》({podcast_name}){history_block}\n问题: {question}\n\n"
        + "\n\n".join(f"【片段 {i+1}】\n{ans}" for i, ans in enumerate(relevant))
    )
    return call_llm(merge_prompt, summary_mode=summary_mode, label="播客问答合并", timeout=180.0)

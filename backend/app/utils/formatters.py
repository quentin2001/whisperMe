import yaml


def _seg_times(p: dict) -> tuple[float, float]:
    """Read segment/paragraph timestamps uniformly across both paragraphs (start_time) and transcript (start)."""
    start = float(p.get("start_time") if p.get("start_time") is not None else (p.get("start") or 0.0))
    end = float(p.get("end_time") if p.get("end_time") is not None else (p.get("end") or 0.0))
    return max(0.0, start), max(0.0, end)


def _fmt_ts(secs: float, sep: str = ".") -> str:
    h, rem = divmod(max(0.0, secs), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}".replace(".", sep)


def _fmt_mmss(secs: float | None) -> str:
    if secs is None or secs < 0:
        return "00:00"
    h, rem = divmod(int(secs), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def format_srt(items, resolve_speaker):
    lines = []
    for i, p in enumerate(items):
        start, end = _seg_times(p)
        speaker = resolve_speaker(p.get("speaker", ""))
        text = p.get("content", "") or p.get("text", "")
        lines.append(f"{i + 1}\n{_fmt_ts(start, ',')} --> {_fmt_ts(end, ',')}\n{speaker}: {text}")
    return "\n\n".join(lines)


def format_vtt(items, resolve_speaker):
    lines = ["WEBVTT", ""]
    for i, p in enumerate(items):
        start, end = _seg_times(p)
        speaker = resolve_speaker(p.get("speaker", ""))
        text = p.get("content", "") or p.get("text", "")
        lines.append(f"{i + 1}\n{_fmt_ts(start, '.')} --> {_fmt_ts(end, '.')}\n{speaker}: {text}")
    return "\n\n".join(lines)


def format_markdown(task, items=None, resolve_speaker=None):
    title = task.get("title", "未知标题")
    podcast = task.get("podcast_name", "")
    meta = task.get("metadata", {}) or {}
    pub_date = meta.get("pub_date", "")
    duration = meta.get("duration", "")
    url = task.get("url", "")
    summary = task.get("summary", "")

    frontmatter = {"title": title}
    for k, v in (("podcast", podcast), ("date", pub_date), ("duration", duration), ("url", url)):
        if v:
            frontmatter[k] = v

    fm_str = yaml.dump(frontmatter, allow_unicode=True, default_flow_style=False, sort_keys=False)
    doc = f"---\n{fm_str}---\n\n# {title}\n\n"
    if podcast:
        meta_parts = [f"**播客**：{podcast}"]
        if pub_date:
            meta_parts.append(f"**日期**：{pub_date}")
        if duration:
            meta_parts.append(f"**时长**：{duration}")
        if items:
            meta_parts.append(f"**段落数**：{len(items)}")
        doc += f"> {' · '.join(meta_parts)}\n\n"

    if items:
        doc += "---\n\n## 完整逐字稿\n\n"
        blocks = []
        for p in items:
            st, en = _seg_times(p)
            raw_speaker = p.get("speaker", "")
            speaker = resolve_speaker(raw_speaker) if resolve_speaker else raw_speaker
            if not speaker or speaker == "UNKNOWN_SPEAKER":
                speaker = "发言人"
            text = (p.get("content", "") or p.get("text", "")).strip()
            blocks.append(f"**[{_fmt_mmss(st)} - {_fmt_mmss(en)}] {speaker}**\n\n{text}")
        doc += "\n\n".join(blocks) + "\n"
    elif summary:
        doc += f"## AI Summary\n\n{summary}\n"
    else:
        doc += "*暂无转录内容*\n"
    return doc


def format_text(items, resolve_speaker):
    lines = []
    for p in items:
        start, _ = _seg_times(p)
        speaker = resolve_speaker(p.get("speaker", ""))
        text = p.get("content", "") or p.get("text", "")
        mm, ss = int(start // 60), int(start % 60)
        lines.append(f"[{mm:02d}:{ss:02d}] {speaker}: {text}")
    return "\n".join(lines)

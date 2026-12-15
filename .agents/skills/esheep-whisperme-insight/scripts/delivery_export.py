#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""delivery_export.py - 一键交付流格式打包导出工具"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "backend"))

FILLER_INLINE = re.compile(
    r"(?:^|(?<=[。，、！？.,!?\s]))(?:嗯+|啊+|呃+|额+|哦+|就是说|那个|然后嘛|对吧|你知道吗|怎么说呢)(?=[。，、！？.,!?\s]|$)"
)
FILLER_LINE = re.compile(
    r"^[\s]*(嗯+|啊+|呃+|额+|哦+|唉+|哎+|诶+|对对对|是是是|好好好|对的对的|没错没错|就是就是|然后然后)[\s。，、！？.,!?]*$"
)


def denoise_text(text: str) -> str:
    if not text or FILLER_LINE.match(text):
        return ""
    return FILLER_INLINE.sub("", text).strip()


def sanitize_filename(name: str, max_len: int = 60) -> str:
    return re.sub(r'[<>:"/\\|?*\n\r\t]', "_", name).strip()[:max_len] or "podcast"


def main():
    p = argparse.ArgumentParser(description="whisperMe 交付件自动化导出工具")
    p.add_argument("--task-id")
    p.add_argument("--task-json")
    p.add_argument("--summary-file")
    p.add_argument("--summary-text")
    p.add_argument("--output-dir")
    p.add_argument("--formats", default="all")
    p.add_argument("--denoise", action="store_true", default=True)
    p.add_argument("--no-denoise", action="store_false", dest="denoise")
    args = p.parse_args()

    task, paragraphs, speaker_mappings = {}, [], {}
    if args.task_id:
        from app.database import db
        task = db.get_task(args.task_id)
        if not task:
            sys.exit(f"[ERROR] 未找到任务 ID: {args.task_id}")
        paragraphs = db.get_paragraphs_by_podcast(args.task_id)
        speaker_mappings = task.get("speaker_mappings") or {}
    elif args.task_json:
        data = json.loads(Path(args.task_json).read_text(encoding="utf-8"))
        task = data.get("task") or data
        paragraphs = data.get("paragraphs") or task.get("transcript") or []
        speaker_mappings = task.get("speaker_mappings") or {}
    elif args.summary_file and os.path.exists(args.summary_file):
        clean_stem = re.sub(r"_(?:AI深度总结报告|总结|summary)$", "", Path(args.summary_file).stem)
        m = re.match(r"^(?:【(.*?)】)?(.*)$", clean_stem)
        task = {"title": (m.group(2) if m and m.group(2) else clean_stem), "podcast_name": (m.group(1) if m and m.group(1) else "精选播客")}
    else:
        sys.exit("[ERROR] 必须提供 --task-id 或 --task-json（或有效 --summary-file）")

    summary = (
        Path(args.summary_file).read_text(encoding="utf-8")
        if args.summary_file and os.path.exists(args.summary_file)
        else (args.summary_text or task.get("summary") or "")
    )
    if args.denoise and paragraphs:
        paragraphs = [
            {**para, "content": c, "text": c}
            for para in paragraphs
            if (c := denoise_text(para.get("content") or para.get("text") or ""))
        ]

    title, podcast = task.get("title", "未知标题"), task.get("podcast_name", "精选播客")
    clean_title, clean_podcast = sanitize_filename(title, 80), sanitize_filename(podcast, 40)
    target_dir = Path(args.output_dir) if args.output_dir else PROJECT_ROOT / "deliveries" / (f"【{clean_podcast}】{clean_title}" if clean_podcast else clean_title)
    target_dir.mkdir(parents=True, exist_ok=True)

    raw_fmt = args.formats.lower().strip()
    fmt_map = {"docx": "docx", "word": "docx", "md": "md", "markdown": "md", "srt": "srt", "vtt": "vtt", "pdf": "pdf"}
    req_formats = {"pdf", "docx", "md", "srt"} if raw_fmt == "all" else {fmt_map[f.strip()] for f in raw_fmt.split(",") if f.strip() in fmt_map}
    resolve_speaker = lambda spk: speaker_mappings.get(spk, spk) if speaker_mappings else spk
    exported = []

    from app.utils.docx_formatter import generate_summary_docx, generate_transcript_docx
    from app.utils.formatters import format_markdown, format_srt
    from app.utils.pdf_formatter import generate_summary_pdf, generate_transcript_pdf

    def _emit(kind: str, path: Path, content=None, is_bytes=False):
        if content is not None:
            path.write_bytes(content) if is_bytes else path.write_text(content, encoding="utf-8")
        exported.append({"type": kind, "path": str(path), "size": path.stat().st_size})

    if paragraphs:
        if "pdf" in req_formats:
            p_out = target_dir / f"{clean_title}_逐字稿.pdf"
            generate_transcript_pdf(task, paragraphs, resolve_speaker, output_path=p_out)
            _emit("transcript_pdf", p_out)
        if "docx" in req_formats:
            _emit("transcript_docx", target_dir / f"{clean_title}_逐字稿.docx", generate_transcript_docx(task, paragraphs, resolve_speaker).getvalue(), is_bytes=True)
        if "md" in req_formats:
            _emit("transcript_md", target_dir / f"{clean_title}_逐字稿.md", format_markdown(task, paragraphs, resolve_speaker))
        if "srt" in req_formats:
            _emit("transcript_srt", target_dir / f"{clean_title}_逐字稿.srt", format_srt(paragraphs, resolve_speaker))

    if summary:
        task_sum = {**task, "summary": summary}
        if "pdf" in req_formats:
            p_out = target_dir / f"{clean_title}_AI深度总结报告.pdf"
            generate_summary_pdf(task_sum, output_path=p_out)
            _emit("summary_pdf", p_out)
        if "docx" in req_formats:
            _emit("summary_docx", target_dir / f"{clean_title}_AI深度总结报告.docx", generate_summary_docx(task_sum).getvalue(), is_bytes=True)
        if "md" in req_formats:
            _emit("summary_md", target_dir / f"{clean_title}_AI深度总结报告.md", summary)

    print(json.dumps({"success": True, "title": title, "podcast": podcast, "delivery_directory": str(target_dir), "total_paragraphs": len(paragraphs), "exported_files": exported}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

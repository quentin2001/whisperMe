"""Word (.docx) export engine for transcripts and AI summary reports."""
import io
import re
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from app.utils.formatters import _fmt_mmss, _seg_times

_NAVY = RGBColor(31, 56, 100)
_BLUE = RGBColor(46, 117, 182)
_TEXT = RGBColor(38, 38, 38)
_MUTED = RGBColor(89, 89, 89)
_WHITE = RGBColor(255, 255, 255)
_CODE = RGBColor(199, 37, 78)
_INLINE_RE = re.compile(r"(\*\*.*?\*\*|\*.*?\*|`.*?`)")


def _new_doc() -> Document:
    doc = Document()
    for s in doc.sections:
        s.top_margin = s.bottom_margin = s.left_margin = s.right_margin = Inches(1)
    return doc


def _apply_font(run, font_name="Microsoft YaHei", size_pt=10.5, color_rgb=None, bold=False, italic=False):
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color_rgb:
        run.font.color.rgb = color_rgb
    rPr = run._r.get_or_add_rPr()
    rPr.append(parse_xml(f'<w:rFonts {nsdecls("w")} w:ascii="{font_name}" w:hAnsi="{font_name}" w:eastAsia="{font_name}"/>'))


def _set_cell_style(cell, bg_hex: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{bg_hex}"/>'))
    tc_pr.append(parse_xml(
        f'<w:tcMar {nsdecls("w")}><w:top w:w="120" w:type="dxa"/><w:bottom w:w="120" w:type="dxa"/>'
        f'<w:left w:w="150" w:type="dxa"/><w:right w:w="150" w:type="dxa"/></w:tcMar>'
    ))


def _p_deco(p, border_xml: str = "", fill_hex: str = ""):
    pPr = p._p.get_or_add_pPr()
    if border_xml:
        pPr.append(parse_xml(f"<w:pBdr {nsdecls('w')}>{border_xml}</w:pBdr>"))
    if fill_hex:
        pPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _add_p(doc, before=3, after=5, left=0.0, right=0.0, spacing=1.25):
    p = doc.add_paragraph()
    fmt = p.paragraph_format
    fmt.space_before, fmt.space_after = Pt(before), Pt(after)
    if left:
        fmt.left_indent = Inches(left)
    if right:
        fmt.right_indent = Inches(right)
    if spacing:
        fmt.line_spacing = spacing
    return p


def _add_formatted_runs(paragraph, text, is_header=False, default_color=None):
    size = 10.5 if is_header else 10
    base_color = _WHITE if is_header else (default_color or _TEXT)
    for tok in _INLINE_RE.split(text):
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**"):
            _apply_font(paragraph.add_run(tok[2:-2]), size_pt=size, color_rgb=_WHITE if is_header else (default_color or _NAVY), bold=True)
        elif tok.startswith("*") and tok.endswith("*"):
            _apply_font(paragraph.add_run(tok[1:-1]), size_pt=size, color_rgb=_WHITE if is_header else (default_color or _MUTED), italic=True)
        elif tok.startswith("`") and tok.endswith("`"):
            _apply_font(paragraph.add_run(f" {tok[1:-1]} "), font_name="Consolas", size_pt=9.5, color_rgb=_WHITE if is_header else _CODE, bold=True)
        else:
            _apply_font(paragraph.add_run(tok), size_pt=size, color_rgb=base_color)


def _to_bytes(doc: Document) -> io.BytesIO:
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


def generate_transcript_docx(task: dict, items: list, resolve_speaker) -> io.BytesIO:
    """Render a timestamped, speaker-labelled transcript as a Word document."""
    doc = _new_doc()
    title = task.get("title", "转录文本")
    podcast = task.get("podcast_name", "未知播客")

    tp = _add_p(doc, before=12, after=4, spacing=None)
    _apply_font(tp.add_run(f"【{podcast}】\n"), size_pt=14, color_rgb=_BLUE, bold=True)
    _apply_font(tp.add_run(title), size_pt=20, color_rgb=_NAVY, bold=True)

    total_secs = _seg_times(items[-1])[1] if items else 0
    total_chars = sum(len(p.get("content", "") or p.get("text", "")) for p in items)
    created_at = (task.get("created_at") or "")[:10]
    mp = _add_p(doc, before=8, after=16, spacing=None)
    _apply_font(
        mp.add_run(f"🎙️ 播客节目：{podcast}  |  ⏱️ 节目时长：{_fmt_mmss(total_secs)}\n📊 文本统计：共 {len(items)} 个段落，约 {total_chars:,} 字符  |  📅 创建时间：{created_at}"),
        size_pt=9.5, color_rgb=_MUTED,
    )
    _p_deco(_add_p(doc, before=2, after=12, spacing=None), '<w:bottom w:val="single" w:sz="6" w:space="1" w:color="D0D7DE"/>')

    for p in items:
        s_t, e_t = _seg_times(p)
        raw_spk = p.get("speaker", "")
        speaker = resolve_speaker(raw_spk) if resolve_speaker else raw_spk
        if not speaker or speaker == "UNKNOWN_SPEAKER":
            speaker = "发言人"
        content = (p.get("content", "") or p.get("text", "")).strip()
        para = _add_p(doc, before=4, after=8)
        _apply_font(para.add_run(f"[{_fmt_mmss(s_t)} - {_fmt_mmss(e_t)}] "), size_pt=9, color_rgb=_BLUE, bold=True)
        _apply_font(para.add_run(f"{speaker}："), size_pt=10, color_rgb=_NAVY, bold=True)
        _apply_font(para.add_run(content), size_pt=10.5, color_rgb=_TEXT)
    return _to_bytes(doc)


def generate_summary_docx(task: dict) -> io.BytesIO:
    """Render a Markdown AI summary report as a formatted Word document."""
    doc = _new_doc()
    summary = task.get("summary", "") or "*暂无 AI 总结内容*"
    in_code, code_lines, in_table, table_lines = False, [], False, []

    def flush_code():
        if not code_lines:
            return
        code_text = "".join(code_lines).strip()
        code_lines.clear()
        first = code_text.splitlines()[0].strip().lower() if code_text else ""
        if any(first.startswith(px) for px in ("mermaid", "graph ", "flowchart", "mindmap", "sequence")):
            for cl in (l.strip() for l in code_text.splitlines() if l.strip()):
                if any(cl.lower().startswith(px) for px in ("mermaid", "graph ", "flowchart", "mindmap", "sequence", "subgraph", "end")):
                    continue
                p = _add_p(doc, before=2, after=2, left=0.25, spacing=1.2)
                _apply_font(p.add_run("▪  "), size_pt=8, color_rgb=_BLUE, bold=True)
                _add_formatted_runs(p, re.sub(r"[\[\]{}()]", "", re.sub(r"[-=]+>+", " ➔ ", cl)).strip())
            return
        p = _add_p(doc, before=6, after=8, left=0.2, right=0.2, spacing=None)
        _apply_font(p.add_run(code_text), font_name="Consolas", size_pt=9, color_rgb=RGBColor(64, 64, 64))
        _p_deco(p, '<w:left w:val="single" w:sz="24" w:space="8" w:color="2E75B6"/>', fill_hex="F4F6F9")

    def flush_table():
        if not table_lines:
            return
        rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in table_lines if not re.match(r"^\s*\|?\s*:?-+:?\s*\|", ln)]
        table_lines.clear()
        if not rows:
            return
        ncols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=ncols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table._tbl.tblPr.append(parse_xml(
            f'<w:tblBorders {nsdecls("w")}><w:top w:val="single" w:sz="4" w:space="0" w:color="D0D7DE"/><w:left w:val="none"/>'
            f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="D0D7DE"/><w:right w:val="none"/>'
            f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="D0D7DE"/><w:insideV w:val="none"/></w:tblBorders>'
        ))
        for i, row in enumerate(rows):
            bg = "2E75B6" if i == 0 else ("F9FAFB" if i % 2 == 1 else "FFFFFF")
            for j, cell_text in enumerate(row + [""] * (ncols - len(row))):
                cell = table.rows[i].cells[j]
                _set_cell_style(cell, bg)
                cp = cell.paragraphs[0]
                cp.paragraph_format.space_before, cp.paragraph_format.space_after, cp.paragraph_format.line_spacing = Pt(2), Pt(2), 1.15
                _add_formatted_runs(cp, cell_text, is_header=(i == 0))
        _add_p(doc, before=4, after=6, spacing=None)

    _HEADINGS = (
        ("# ", 20, _NAVY, 16, 8, ""),
        ("## ", 15, _BLUE, 14, 6, '<w:bottom w:val="single" w:sz="6" w:space="4" w:color="D0D7DE"/>'),
        ("### ", 12.5, _NAVY, 10, 4, ""),
        ("#### ", 11, _BLUE, 8, 2, ""),
    )

    for line in summary.splitlines():
        raw = line.rstrip("\r\n")
        if raw.startswith("```"):
            in_code = not in_code
            if not in_code:
                flush_code()
            continue
        if in_code:
            code_lines.append(line + "\n")
            continue
        if "|" in raw and (raw.strip().startswith("|") or raw.strip().endswith("|")):
            in_table = True
            table_lines.append(raw)
            continue
        if in_table:
            in_table = False
            flush_table()
        s = raw.strip()
        if not s:
            continue
        if re.match(r"^(-{3,}|\*{3,})$", s):
            _p_deco(_add_p(doc, before=6, after=8, spacing=None), '<w:bottom w:val="single" w:sz="6" w:space="1" w:color="E0E0E0"/>')
            continue
        matched_h = next(((px, sz, col, b, a, bdr) for px, sz, col, b, a, bdr in _HEADINGS if s.startswith(px)), None)
        if matched_h:
            px, sz, col, b, a, bdr = matched_h
            p = _add_p(doc, before=b, after=a, spacing=None)
            _apply_font(p.add_run(s[len(px):].strip()), size_pt=sz, color_rgb=col, bold=True)
            if bdr:
                _p_deco(p, bdr)
        elif s.startswith("> "):
            p = _add_p(doc, before=4, after=6, left=0.25, right=0.2, spacing=None)
            _p_deco(p, '<w:left w:val="single" w:sz="24" w:space="8" w:color="2E75B6"/>', fill_hex="F9FBFD")
            _add_formatted_runs(p, s[2:].strip(), default_color=_MUTED)
        elif re.match(r"^[-*+]\s+", s):
            p = _add_p(doc, before=2, after=3, left=0.25)
            _apply_font(p.add_run("▪  "), size_pt=8, color_rgb=_BLUE, bold=True)
            _add_formatted_runs(p, re.sub(r"^[-*+]\s+", "", s))
        elif m := re.match(r"^(\d+\.)\s+(.*)", s):
            p = _add_p(doc, before=2, after=3, left=0.25)
            _apply_font(p.add_run(f"{m.group(1)} "), size_pt=10, color_rgb=_NAVY, bold=True)
            _add_formatted_runs(p, m.group(2))
        else:
            _add_formatted_runs(_add_p(doc), s)

    if in_table:
        flush_table()
    if in_code:
        flush_code()
    return _to_bytes(doc)

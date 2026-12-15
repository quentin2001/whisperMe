"""PDF export engine using HTML5+CSS3 Paged Media and Microsoft Edge Headless CLI."""
import html as _html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Union
from bs4 import BeautifulSoup, NavigableString
from markdown_it import MarkdownIt
from app.utils.formatters import _seg_times

DEFAULT_EDGE_PATH = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
FALLBACK_EDGE_PATHS = [
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge Beta\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge Beta\Application\msedge.exe",
]
CSS_PAGED_MEDIA = (Path(__file__).resolve().parents[1] / "assets" / "pdf_report.css").read_text(encoding="utf-8")
_TIER_10_40 = re.compile(r"(?:第[一二三四1-4]档|年薪\s*[1-4]0万|[1-4]0[万w]|10[-~]40[万w])")
_TIER_50_70 = re.compile(r"(?:第[五六七5-7]档|年薪\s*[5-7]0万|[5-7]0[万w]|50[-~]70[万w])")
_TIER_80_100 = re.compile(r"(?:第[八九十8-9]|第十档|年薪\s*(?:[89]0|100)万\+?|[89]0[万w]|100万\+?|80[-~]100[万w])")
_TIME_PAT = re.compile(r"(\b\d{1,2}:\d{2}(?::\d{2})?\b|\d+\s*分\s*\d+\s*秒)")


def find_edge_executable(custom_path: Optional[str] = None) -> str:
    candidates = [
        custom_path,
        os.environ.get("EDGE_PATH"),
        DEFAULT_EDGE_PATH,
        *FALLBACK_EDGE_PATHS,
        *(shutil.which(b) for b in ("msedge", "edge", "google-chrome", "chromium", "chromium-browser")),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return DEFAULT_EDGE_PATH


def parse_duration_seconds(val: Any) -> float:
    if isinstance(val, (int, float)):
        return max(0.0, float(val))
    if isinstance(val, str) and (s := val.strip()):
        if ":" in s:
            parts = s.split(":")
            try:
                if len(parts) == 2:
                    return int(parts[0]) * 60 + float(parts[1])
                if len(parts) == 3:
                    return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            except (ValueError, TypeError):
                return 0.0
        try:
            return max(0.0, float(s))
        except (ValueError, TypeError):
            pass
    return 0.0


def _format_seconds(secs: Any) -> str:
    if isinstance(secs, str):
        if ":" in secs.strip():
            return secs.strip()
        secs = parse_duration_seconds(secs)
    elif secs is None:
        return "00:00"
    else:
        try:
            secs = float(secs)
        except (ValueError, TypeError):
            return "00:00"
    if secs < 0:
        return "00:00"
    hrs, rem = divmod(int(secs), 3600)
    mins, s = divmod(rem, 60)
    return f"{hrs:02d}:{mins:02d}:{s:02d}" if hrs > 0 else f"{mins:02d}:{s:02d}"


def parse_box_diagram(code_text: str) -> Optional[Dict[str, Any]]:
    content_lines = [l.strip() for l in code_text.strip().splitlines() if "│" in l]
    if not content_lines:
        return None
    rows = [[p.strip() for p in cl.strip("│").split("│")] for cl in content_lines]
    if len(rows) < 2:
        return None
    header = rows[0][0] if len(rows[0]) == 1 else ""
    col_rows = rows[1:] if len(rows[0]) == 1 else rows
    ncols = len(col_rows[0])
    if ncols == 3:
        return {"type": "insight_3col", "header": header, "cards": [{"title": col_rows[0][i] if len(col_rows[0]) > i else f"核心维度 {i+1}", "body": col_rows[1][i] if len(col_rows) > 1 and len(col_rows[1]) > i else ""} for i in range(3)]}
    if ncols == 4:
        return {"type": "package_4col", "header": header, "cards": [{"title": col_rows[0][i] if len(col_rows[0]) > i else f"构成 {i+1}", "desc": col_rows[1][i] if len(col_rows) > 1 and len(col_rows[1]) > i else "", "tag": col_rows[2][i] if len(col_rows) > 2 and len(col_rows[2]) > i else ""} for i in range(4)]}
    return None


def enhance_table(soup: BeautifulSoup, table_soup) -> None:
    table_soup["class"] = table_soup.get("class", []) + ["zebra-table"]
    for tr in table_soup.find_all("tr"):
        tds = tr.find_all("td")
        if not tds:
            continue
        txt = tds[0].get_text().strip()
        badge = "tier-badge tier-badge-red" if _TIER_80_100.search(txt) else ("tier-badge tier-badge-amber" if _TIER_50_70.search(txt) else ("tier-badge tier-badge-blue" if _TIER_10_40.search(txt) else None))
        if badge:
            tds[0].clear()
            sp = soup.new_tag("span", **{"class": badge})
            sp.string = re.sub(r"[*_`]", "", txt)
            tds[0].append(sp)
        for td in tds:
            new_c, changed = [], False
            for c in list(td.contents):
                if isinstance(c, NavigableString) and _TIME_PAT.search(c):
                    changed = True
                    for part in _TIME_PAT.split(c):
                        if _TIME_PAT.match(part):
                            sp = soup.new_tag("span", **{"class": "timestamp"})
                            sp.string = part
                            new_c.append(sp)
                        elif part:
                            new_c.append(NavigableString(part))
                else:
                    new_c.append(c)
            if changed:
                td.clear()
                for c in new_c:
                    td.append(c)


def _collect_until(heading, stop_tags: tuple, target_div) -> None:
    curr, nodes = heading.next_sibling, []
    while curr and getattr(curr, "name", None) not in stop_tags:
        nodes.append(curr)
        curr = curr.next_sibling
    for el in nodes:
        target_div.append(el)


def _wrap_html(title_text: str, css_title: str, body_html: str) -> str:
    css = CSS_PAGED_MEDIA.replace("__DOC_TITLE__", css_title.replace('"', '\\"'))
    return f'<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n  <meta charset="utf-8">\n  <title>{title_text}</title>\n  <style>\n{css}\n  </style>\n</head>\n<body>\n{body_html}\n</body>\n</html>\n'


def transform_summary_markdown_to_html(task: dict, markdown_text: str) -> str:
    soup = BeautifulSoup(MarkdownIt("commonmark").enable("table").enable("strikethrough").render(markdown_text), "html.parser")
    doc_title = task.get("title", "")
    if h1 := soup.find("h1"):
        doc_title = doc_title or h1.get_text().strip()
        h1.decompose()
    clean_title = re.sub(r'^[《<"\']+|[》>"\']+$', "", doc_title or "AI 深度总结与战略分析报告").strip()
    podcast = task.get("podcast_name", "") or "精选播客"
    raw_dur = task.get("duration")
    if isinstance(raw_dur, str) and ":" in raw_dur:
        dur_str = raw_dur
    elif raw_dur:
        ds = parse_duration_seconds(raw_dur)
        dur_str = f"{int(ds // 60)} 分钟" if ds >= 60 else (f"{int(ds)} 秒" if ds > 0 else "13 分钟")
    else:
        dur_str = "13 分 23 秒"
    created_at = (task.get("created_at") or "")[:10] or "2026-11-23"
    esc_t, esc_p = _html.escape(clean_title), _html.escape(podcast)
    banner_html = (
        f'<div class="hero-banner"><div class="category-pill">【{esc_p}】· 深度商业战略研报</div>'
        f'<h1 class="hero-title">{esc_t}</h1><div class="metadata-row">'
        f'<span class="meta-item">🎙️ 播客：{esc_p}</span><span class="divider">|</span>'
        f'<span class="meta-item">⏱️ 时长：{_html.escape(str(dur_str))}</span><span class="divider">|</span>'
        f'<span class="meta-item">📅 生成日期：{_html.escape(str(created_at))}</span><span class="divider">|</span>'
        f'<span class="meta-item">🏷️ 评级：A+ (卓越)</span></div></div>'
    )
    for bad in soup.find_all(["script", "iframe", "object", "embed"]):
        bad.decompose()
    for tag in soup.find_all(True):
        for attr in [k for k in list(tag.attrs) if str(k).lower().startswith("on")]:
            del tag.attrs[attr]
    for h2 in soup.find_all("h2"):
        h2["class"] = h2.get("class", []) + ["section-title"]
    for pre in soup.find_all("pre"):
        code = pre.find("code")
        parsed = parse_box_diagram(code.get_text() if code else pre.get_text())
        if not parsed:
            continue
        if parsed["type"] == "insight_3col":
            hdr = f'<div class="insight-block-header">💡 {parsed["header"]}</div>' if parsed["header"] else ""
            cards = "".join(f'<div class="insight-card"><div class="insight-card-title">{c["title"]}</div><div class="insight-card-body">{c["body"]}</div></div>' for c in parsed["cards"])
            pre.replace_with(BeautifulSoup(f'<div class="insight-block">{hdr}<div class="insight-grid">{cards}</div></div>', "html.parser"))
        else:
            hdr = f'<div class="package-block-header">📊 {parsed["header"]}</div>' if parsed["header"] else ""
            cards = "".join(f'<div class="package-card"><div class="package-card-title">{c["title"]}</div><div class="package-card-desc">{c["desc"]}</div><div class="package-card-tag">{c["tag"]}</div></div>' for c in parsed["cards"])
            pre.replace_with(BeautifulSoup(f'<div class="package-block">{hdr}<div class="package-grid">{cards}</div></div>', "html.parser"))
    for tbl in soup.find_all("table"):
        enhance_table(soup, tbl)
    for h4 in list(soup.find_all("h4")):
        txt = h4.get_text().strip()
        if any(k in txt for k in ("【第", "档：", "档至第")):
            acc, bcls = ("accent-red", "tier-badge tier-badge-red") if _TIER_80_100.search(txt) else (("accent-amber", "tier-badge tier-badge-amber") if _TIER_50_70.search(txt) else ("accent-blue", "tier-badge tier-badge-blue"))
            card, tdiv, bdiv = soup.new_tag("div", **{"class": f"progression-card {acc}"}), soup.new_tag("div", **{"class": "progression-card-title"}), soup.new_tag("div", **{"class": "progression-card-body"})
            sp1, sp2 = soup.new_tag("span"), soup.new_tag("span", **{"class": bcls})
            sp1.string, sp2.string = re.sub(r"^[【\s]+|[】\s]+$", "", txt), ("重点梯队" if "100" in txt else "推荐梯队")
            tdiv.extend([sp1, sp2])
            _collect_until(h4, ("h2", "h3", "h4", "hr"), bdiv)
            card.extend([tdiv, bdiv])
            h4.replace_with(card)
    for h3 in soup.find_all("h3"):
        txt = h3.get_text().strip()
        if any(kw in txt for kw in ("避坑指南", "文字游戏", "陷阱", "局限性说明")):
            cbox, tdiv, bdiv = soup.new_tag("div", **{"class": "callout-box callout-warning"}), soup.new_tag("div", **{"class": "callout-title"}), soup.new_tag("div", **{"class": "callout-body"})
            tdiv.string = f"⚠️ {txt}"
            _collect_until(h3, ("h2", "h3", "hr"), bdiv)
            cbox.extend([tdiv, bdiv])
            h3.replace_with(cbox)
    h3_ov = [h3 for h3 in soup.find_all("h3") if any(k in h3.get_text() for k in ("1.1", "1.2", "1.3"))]
    if len(h3_ov) == 3:
        grid = soup.new_tag("div", **{"class": "insight-grid"})
        for h3 in h3_ov:
            card, ct, cb = soup.new_tag("div", **{"class": "insight-card"}), soup.new_tag("div", **{"class": "insight-card-title"}), soup.new_tag("div", **{"class": "insight-card-body"})
            ct.string = h3.get_text().strip()
            _collect_until(h3, ("h2", "h3", "hr"), cb)
            card.extend([ct, cb])
            grid.append(card)
            h3.decompose()
        if s1 := soup.find(lambda tag: tag.name == "h2" and "概要与价值评级" in tag.get_text()):
            s1.insert_after(grid)
    return _wrap_html(esc_t, clean_title, f"{banner_html}\n{soup}")


def transform_transcript_to_html(task: dict, items: list, resolve_speaker: Optional[Callable[[str], str]] = None) -> str:
    clean_title = re.sub(r'^[《<"\']+|[》>"\']+$', "", task.get("title", "转录逐字稿")).strip()
    podcast = task.get("podcast_name", "精选播客")
    created_at = (task.get("created_at") or "")[:10] or "2026-11-23"
    dur_str = _format_seconds(_seg_times(items[-1])[1] if items else task.get("duration", 0))
    total_chars = sum(len(p.get("content", "") or p.get("text", "")) for p in items)
    rows = []
    for p in items:
        s_sec, e_sec = _seg_times(p)
        raw_spk = p.get("speaker", "")
        spk = (resolve_speaker(raw_spk) if resolve_speaker else raw_spk) or "发言人"
        if spk == "UNKNOWN_SPEAKER":
            spk = "发言人"
        txt = (p.get("content", "") or p.get("text", "")).strip()
        rows.append(f'<div class="transcript-item"><div class="transcript-meta"><span class="timestamp">[{_format_seconds(s_sec)} - {_format_seconds(e_sec)}]</span><span class="speaker-name">{_html.escape(str(spk))}：</span></div><div class="transcript-text">{_html.escape(txt)}</div></div>')
    esc_t, esc_p = _html.escape(clean_title), _html.escape(podcast)
    body = (
        f'<div class="hero-banner"><div class="category-pill">【{esc_p}】逐字稿</div><h1 class="hero-title">{esc_t}</h1>'
        f'<div class="metadata-row"><span class="meta-item">🎙️ 播客：{esc_p}</span><span class="divider">|</span>'
        f'<span class="meta-item">⏱️ 时长：{_html.escape(str(dur_str))}</span><span class="divider">|</span>'
        f'<span class="meta-item">📊 段落数：{len(items)} 段（约 {total_chars:,} 字）</span><span class="divider">|</span>'
        f'<span class="meta-item">📅 生成日期：{_html.escape(str(created_at))}</span></div></div>'
        f'<div class="transcript-container">{"".join(rows)}</div>'
    )
    return _wrap_html(f"{esc_t} - 逐字稿", f"{clean_title} - 逐字稿", body)


def render_html_to_pdf(html_content: str, output_pdf_path: Union[str, Path], edge_path: Optional[str] = None) -> str:
    pdf_abs = os.path.abspath(str(output_pdf_path))
    os.makedirs(os.path.dirname(pdf_abs), exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".html", mode="w", encoding="utf-8", delete=False) as f:
        f.write(html_content)
        html_abs = os.path.abspath(f.name)
    try:
        subprocess.run([find_edge_executable(edge_path), "--headless=new", "--disable-gpu", f"--print-to-pdf={pdf_abs}", f"file:///{html_abs}"], check=True, capture_output=True, timeout=120)
    finally:
        try: os.remove(html_abs)
        except OSError: pass
    if not os.path.isfile(pdf_abs):
        raise RuntimeError(f"Edge headless CLI failed to create PDF at {pdf_abs}")
    return pdf_abs


def _emit_pdf(html_content: str, output_path: Optional[Union[str, Path]]) -> Union[bytes, str]:
    if output_path:
        render_html_to_pdf(html_content, output_path)
        return str(output_path)
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp_pdf = tmp.name
    try:
        render_html_to_pdf(html_content, tmp_pdf)
        return open(tmp_pdf, "rb").read()
    finally:
        try: os.remove(tmp_pdf)
        except OSError: pass


def generate_summary_pdf(task: dict, output_path: Optional[Union[str, Path]] = None) -> Union[bytes, str]:
    return _emit_pdf(transform_summary_markdown_to_html(task, task.get("summary", "") or "*暂无 AI 总结内容*"), output_path)


def generate_transcript_pdf(task: dict, items: list, resolve_speaker: Optional[Callable[[str], str]] = None, output_path: Optional[Union[str, Path]] = None) -> Union[bytes, str]:
    return _emit_pdf(transform_transcript_to_html(task, items, resolve_speaker), output_path)

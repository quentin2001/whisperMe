import React from "react";
import { useTranslation } from "../../contexts/I18nContext";
import { parseTimestampToSeconds } from "../../utils/format.js";

function renderInline(text) {
  if (!text) return "";
  return String(text)
    .split(/(\*\*[^*]+\*\*)/g)
    .map((part, i) =>
      part.startsWith("**") && part.endsWith("**") ? (
        <strong key={i} className="text-[var(--text-primary)] font-bold">{part.slice(2, -2)}</strong>
      ) : (
        part
      )
    );
}

function renderWithTimestamps(text, onTimeJump) {
  if (!text) return null;
  const re = /(\b\d{1,2}:\d{2}(?::\d{2})?\b)/g;
  return String(text).split(re).map((part, i) =>
    /^\d{1,2}:\d{2}(?::\d{2})?$/.test(part) ? (
      <button
        key={i}
        type="button"
        onClick={() => onTimeJump?.(parseTimestampToSeconds(part))}
        className="font-mono text-xs font-bold text-[var(--accent-red)] hover:underline bg-[var(--accent-red)]/10 px-1.5 py-0.5 rounded mx-0.5 border-0 cursor-pointer"
      >
        {part}
      </button>
    ) : (
      <React.Fragment key={i}>{renderInline(part)}</React.Fragment>
    )
  );
}

const ALERT_STYLES = {
  IMPORTANT: "bg-red-50 border-[#f62440] text-red-900",
  WARNING: "bg-yellow-50 border-yellow-500 text-yellow-900",
  CAUTION: "bg-red-100 border-red-600 text-red-950",
  TIP: "bg-green-50 border-green-500 text-green-900",
  NOTE: "bg-[var(--bg-hover)]/40 border-[#926e6d] text-[var(--text-secondary)]",
};

export default function MarkdownRenderer({ text }) {
  const { t } = useTranslation();
  if (!text) return <p className="text-[var(--text-muted)] text-xs">{t("暂无总结内容", "No summary content available")}</p>;

  const lines = text.replace(/\\n/g, "\n").split("\n");
  const elements = [];
  let listItems = [];
  let bqLines = [];
  let bqType = null;
  let inCode = false;
  let codeLines = [];

  const flushList = (k) => {
    if (!listItems.length) return;
    elements.push(<ul key={`ul-${k}`} className="list-disc pl-5 mb-4 space-y-1.5">{listItems}</ul>);
    listItems = [];
  };

  const flushBq = (k) => {
    if (!bqLines.length) return;
    const cls = ALERT_STYLES[bqType] || ALERT_STYLES.NOTE;
    elements.push(
      <div key={`bq-${k}`} className={`border-l-4 p-4 rounded-r-lg my-4 text-xs ${cls}`}>
        {bqType && <div className="font-bold uppercase tracking-wider mb-1 text-[10px] opacity-75">{bqType}</div>}
        <div className="space-y-1">{bqLines.map((l, i) => <p key={i}>{renderInline(l)}</p>)}</div>
      </div>
    );
    bqLines = [];
    bqType = null;
  };

  lines.forEach((raw, idx) => {
    const line = raw.trimEnd();
    if (line.startsWith("```")) {
      flushList(idx); flushBq(idx);
      if (inCode) {
        elements.push(<pre key={`code-${idx}`} className="p-3 rounded-lg bg-[var(--bg-secondary)] text-xs font-mono overflow-x-auto my-3">{codeLines.join("\n")}</pre>);
        codeLines = [];
      }
      inCode = !inCode;
      return;
    }
    if (inCode) { codeLines.push(raw); return; }

    const s = line.trim();
    if (!s) { flushList(idx); flushBq(idx); return; }

    if (s.startsWith(">")) {
      flushList(idx);
      const inner = s.slice(1).trim();
      const alertMatch = inner.match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]$/i);
      if (alertMatch) bqType = alertMatch[1].toUpperCase();
      else if (inner) bqLines.push(inner);
      return;
    }
    flushBq(idx);

    if (/^[-*+]\s+/.test(s) || /^\d+\.\s+/.test(s)) {
      listItems.push(<li key={`li-${idx}`} className="text-[13px] leading-relaxed text-[var(--text-secondary)]">{renderInline(s.replace(/^([-*+]|\d+\.)\s+/, ""))}</li>);
      return;
    }
    flushList(idx);

    if (/^#{1,4}\s+/.test(s)) {
      const level = s.match(/^(#+)/)[1].length;
      const headingText = s.slice(level).trim();
      const cls = level === 1 ? "text-xl font-extrabold mt-4 mb-2" : level === 2 ? "text-base font-extrabold mt-5 mb-2 border-b border-[var(--border-primary)]/30 pb-1.5" : "text-sm font-bold mt-4 mb-1.5";
      elements.push(<div key={`h-${idx}`} className={`text-[var(--text-primary)] font-display ${cls}`}>{renderInline(headingText)}</div>);
    } else if (/^-{3,}$/.test(s)) {
      elements.push(<hr key={`hr-${idx}`} className="border-[var(--border-primary)]/30 my-4" />);
    } else {
      elements.push(<p key={`p-${idx}`} className="text-[13px] leading-relaxed text-[var(--text-secondary)] mb-2">{renderInline(s)}</p>);
    }
  });

  flushList("end");
  flushBq("end");
  return <div className="space-y-1">{elements}</div>;
}

export function ShownotesRenderer({ text, onTimeJump }) {
  const { t } = useTranslation();
  if (!text) return <p className="text-xs text-[var(--text-muted)]">{t("暂无节目大纲", "No shownotes available")}</p>;
  return (
    <div className="space-y-2 text-[13px] leading-relaxed text-[var(--text-secondary)] whitespace-pre-wrap">
      {text.split("\n").map((line, i) => <div key={i}>{renderWithTimestamps(line, onTimeJump)}</div>)}
    </div>
  );
}

export function CommentItemRenderer({ comment, onTimeJump }) {
  return (
    <div className="p-4 rounded-xl border border-[var(--border-primary)]/30 bg-[var(--bg-secondary)]/30 flex flex-col gap-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="font-bold text-[var(--text-primary)]">{comment.author || "Anonymous"}</span>
        {comment.likes != null && <span className="text-[var(--text-muted)] font-mono">👍 {comment.likes}</span>}
      </div>
      <div className="text-[13px] leading-relaxed text-[var(--text-secondary)]">{renderWithTimestamps(comment.content, onTimeJump)}</div>
    </div>
  );
}

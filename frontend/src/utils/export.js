import { API_BASE } from "../constants.js";
import { formatTime } from "./format.js";

function fmtSubTs(seconds, sep) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  const ms = Math.floor((seconds % 1) * 1000);
  const pad = (n, w = 2) => String(n).padStart(w, "0");
  return `${pad(h)}:${pad(m)}:${pad(s)}${sep}${pad(ms, 3)}`;
}

function downloadBlob(content, filename, mimeType) {
  const url = URL.createObjectURL(new Blob([content], { type: `${mimeType};charset=utf-8` }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function exportTranscript(task, paragraphs, format) {
  const title = task.title || "transcript";
  const safeName = title.replace(/[<>:"/\\|?*]/g, "_").slice(0, 60);
  if (format === "srt" || format === "vtt") {
    const sep = format === "srt" ? "," : ".";
    const body = paragraphs
      .map((p, i) => `${i + 1}\n${fmtSubTs(p.start_time, sep)} --> ${fmtSubTs(p.end_time, sep)}\n${p.speaker ? `${p.speaker}: ` : ""}${p.text}`)
      .join("\n\n");
    const content = format === "vtt" ? `WEBVTT\n\n${body}` : body;
    return downloadBlob(content, `${safeName}.${format}`, format === "vtt" ? "text/vtt" : "text/plain");
  }
  const meta = task.metadata || {};
  const podcast = task.podcast_name || "";
  const dur = meta.duration || (paragraphs.length ? formatTime(paragraphs[paragraphs.length - 1].end_time) : "");
  const fm = ["---", `title: "${title}"`, podcast && `podcast: "${podcast}"`, meta.pub_date && `date: ${meta.pub_date}`, dur && `duration: "${dur}"`, task.url && `url: "${task.url}"`, "---", ""].filter(Boolean).join("\n");
  const body = paragraphs.map((p) => `**[${formatTime(p.start_time)} - ${formatTime(p.end_time)}] ${p.speaker || "Speaker"}**\n\n${(p.text || "").trim()}`).join("\n\n");
  downloadBlob(`${fm}\n# ${title}\n\n## Full Transcript\n\n${body}\n`, `${safeName}_逐字稿.md`, "text/markdown");
}

export function exportSummaryMarkdown(task) {
  const title = task.title || "transcript";
  const safeName = title.replace(/[<>:"/\\|?*]/g, "_").slice(0, 60);
  const meta = task.metadata || {};
  const fm = ["---", `title: "${title}"`, `podcast: "${task.podcast_name || ""}"`, meta.pub_date && `date: ${meta.pub_date}`, meta.duration && `duration: "${meta.duration}"`, task.url && `url: "${task.url}"`, "---", ""].filter(Boolean).join("\n");
  const doc = `${fm}\n# ${title}\n\n${task.summary ? `## AI Summary\n\n${task.summary}\n` : "*暂无 AI 总结*\n"}`;
  downloadBlob(doc, `${safeName}.md`, "text/markdown");
}

export function triggerBackendExport(taskId, docKind, ext) {
  const endpoint = docKind === "summary"
    ? `${API_BASE}/api/tasks/${taskId}/export/${ext}?type=summary`
    : `${API_BASE}/api/tasks/${taskId}/transcript?format=${ext}`;
  const a = document.createElement("a");
  a.href = endpoint;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

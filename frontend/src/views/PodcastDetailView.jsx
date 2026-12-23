import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, Search, Sparkles, RefreshCw, MessageSquare, FileText, Users, Compass, Download, Trash2, Save, Loader2, ChevronDown, Check } from "lucide-react";
import { API_BASE } from "../constants.js";
import { alert, confirm } from "../components/Dialog.jsx";
import AudioPlayerControl from "../components/podcast/AudioPlayerControl.jsx";
import TranscriptList from "../components/podcast/TranscriptList.jsx";
import SpeakerManagerModal from "../components/podcast/SpeakerManagerModal.jsx";
import QAChatPanel from "../components/podcast/QAChatPanel.jsx";
import MarkdownRenderer, { ShownotesRenderer, CommentItemRenderer } from "../components/podcast/MarkdownRenderer.jsx";
import { usePlayerStore } from "../store/playerStore.js";
import { useTaskStore } from "../store/taskStore.js";
import { useTranslation } from "../contexts/I18nContext";
import { formatTime } from "../utils/format.js";
import { exportSummaryMarkdown, exportTranscript, triggerBackendExport } from "../utils/export.js";

function TemplateDropdown({ value, options, onChange }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);
  const selected = options.find((o) => o.value === value) || options[0];
  return (
    <div className="relative w-full" ref={ref}>
      <button type="button" onClick={() => setOpen(!open)} className="w-full bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-lg px-3 py-2 text-xs font-bold text-[var(--text-primary)] flex justify-between items-center cursor-pointer">
        <span className="truncate">{selected?.label || "..."}</span>
        <ChevronDown size={14} className={`text-[var(--text-muted)] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <div className="absolute z-50 w-full mt-1 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-lg shadow-lg max-h-56 overflow-y-auto py-1">
          {options.map((opt) => (
            <button key={opt.value} type="button" onClick={() => { onChange(opt.value); setOpen(false); }} className="w-full px-3 py-2 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] flex items-center justify-between text-left font-bold border-0 bg-transparent cursor-pointer">
              <span className="truncate">{opt.label}</span>
              {opt.value === value && <Check size={13} className="text-[var(--accent-red)] shrink-0" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const getNetworkErrorHint = (errorMsg, t) => {
  if (!errorMsg) return null;
  const m = errorMsg.toLowerCase();
  if (m.includes("timeout") || m.includes("超时")) return t("网络请求超时，请检查网络连接是否稳定。", "Network request timed out.");
  if (m.includes("dns") || m.includes("resolve")) return t("DNS 解析失败，请检查网络或尝试切换 DNS。", "DNS resolution failed.");
  if (m.includes("connection refused") || m.includes("connect") || m.includes("网络")) return t("网络连接失败，请检查代理设置。", "Connection failed.");
  if (m.includes("ssl") || m.includes("cert")) return t("SSL 证书错误，请检查系统时间或代理配置。", "SSL certificate error.");
  if (m.includes("403") || m.includes("forbidden")) return t("访问被拒绝（403），请尝试使用代理。", "Access denied (403).");
  if (m.includes("429") || m.includes("rate limit")) return t("请求过于频繁（429），请稍后再试。", "Rate limited (429).");
  return null;
};

export default function PodcastDetailView({ audioPlayerRef, togglePlay, handleProgressChange, getSummaryValidationMessage, onJumpToSettings, onRefreshTask, onBack }) {
  const { t } = useTranslation();
  const activeTask = useTaskStore((s) => s.activeTask);
  const { isPlaying, duration, playbackRate, playingTask, setPlaybackRate, setCurrentTime } = usePlayerStore();
  const isThisPlayingTask = Boolean(activeTask?.id && playingTask?.id === activeTask.id);

  const [detailSubTab, setDetailSubTab] = useState("summary");
  const [searchWord, setSearchWord] = useState("");
  const [leftWidth, setLeftWidth] = useState(50);
  const [isDragging, setIsDragging] = useState(false);
  const [isUserScrolling, setIsUserScrolling] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [volume, setVolume] = useState(1);
  const [analyzing, setAnalyzing] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isTriggeringRestore, setIsTriggeringRestore] = useState(false);
  const [isRefreshingComments, setIsRefreshingComments] = useState(false);
  const [showSpeakerModal, setShowSpeakerModal] = useState(false);
  const [showPromptModal, setShowPromptModal] = useState(false);
  const [promptTemplates, setPromptTemplates] = useState([]);
  const [selectedTemplate, setSelectedTemplate] = useState("standard");
  const [customPrompt, setCustomPrompt] = useState("");
  const [loadingTemplate, setLoadingTemplate] = useState(false);
  const [savingTpl, setSavingTpl] = useState(false);
  const [showSaveAsNewDialog, setShowSaveAsNewDialog] = useState(false);
  const [newTplName, setNewTplName] = useState("");
  const [newTplDesc, setNewTplDesc] = useState("");

  const containerRef = useRef(null);
  const activeBubbleRef = useRef(null);
  const scrollTimeoutRef = useRef(null);

  useEffect(() => {
    if (!isDragging) return;
    const onMove = (e) => {
      if (!containerRef.current) return;
      const rect = containerRef.current.getBoundingClientRect();
      setLeftWidth(Math.max(25, Math.min(75, ((e.clientX - rect.left) / rect.width) * 100)));
    };
    const onUp = () => setIsDragging(false);
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => { window.removeEventListener("mousemove", onMove); window.removeEventListener("mouseup", onUp); };
  }, [isDragging]);

  const loadTemplates = async () => {
    try {
      const data = await fetch(`${API_BASE}/api/prompt/templates`).then((r) => r.json());
      if (data && typeof data === "object") {
        const list = Object.entries(data).map(([id, info]) => ({ id, ...info }));
        setPromptTemplates(list);
        return list;
      }
    } catch { /* ignore */ }
    return [];
  };

  const handleTemplateSelect = (id) => {
    if (!id) return;
    setSelectedTemplate(id);
    setLoadingTemplate(true);
    fetch(`${API_BASE}/api/prompt/template/${id}`)
      .then((r) => r.json())
      .then((d) => { if (d.prompt) setCustomPrompt(d.prompt); })
      .catch(() => {})
      .finally(() => setLoadingTemplate(false));
  };

  useEffect(() => {
    if (!showPromptModal) return;
    let active = true;
    (async () => {
      const list = await loadTemplates();
      if (!active) return;
      const targetId = list.find((x) => x.is_default)?.id || "standard";
      setSelectedTemplate(targetId);
      const d = await fetch(`${API_BASE}/api/prompt/template/${targetId}`).then((r) => r.json()).catch(() => ({}));
      if (active && d.prompt) setCustomPrompt(d.prompt);
    })();
    return () => { active = false; };
  }, [showPromptModal]);

  const rawParagraphs = activeTask?.paragraphs;
  const speakerMappings = activeTask?.speaker_mappings;
  const paragraphs = useMemo(() => (rawParagraphs || []).map((p, idx) => {
    const rawSpk = p.speaker || `Speaker ${idx + 1}`;
    let sents = Array.isArray(p.sentences) ? p.sentences : [];
    if (typeof p.sentences === "string") { try { sents = JSON.parse(p.sentences); } catch { sents = []; } }
    if (!sents.length) {
      sents = [{ start: p.start_time ?? 0, end: p.end_time ?? 0, text: p.content || "" }];
    } else {
      const parsed = sents.map((s) => ({ start: s.start ?? s.start_time ?? p.start_time ?? 0, end: s.end ?? s.end_time ?? p.end_time ?? 0, text: s.text || s.content || "" }));
      const merged = [];
      let tmp = null;
      parsed.forEach((s, i) => {
        tmp = tmp ? { ...tmp, text: tmp.text + s.text, end: s.end } : { ...s };
        const last = tmp.text.trim().slice(-1);
        if (/[。？！.?!;；]/.test(last) || (tmp.text.length > 55 && /[，,]/.test(last)) || i === parsed.length - 1) {
          merged.push(tmp);
          tmp = null;
        }
      });
      sents = merged;
    }
    return {
      id: p.id || `p-${idx}`,
      speaker: speakerMappings?.[rawSpk] || rawSpk,
      timeStart: formatTime(p.start_time),
      timeEnd: formatTime(p.end_time),
      text: p.content || "",
      start_time: p.start_time,
      end_time: p.end_time,
      sentences: sents,
    };
  }), [rawParagraphs, speakerMappings]);

  const isTranscriptReady = Boolean(activeTask && ["completed", "transcribed", "summarizing"].includes(activeTask.status) && paragraphs.length);
  const ensureTranscriptReady = () => {
    if (isTranscriptReady) return true;
    alert(t("转录尚未完成，请等待完成后再导出。", "Transcription is still in progress."));
    return false;
  };

  const jumpToTimeSeconds = (secs) => {
    if (!isThisPlayingTask || !audioPlayerRef.current) return;
    audioPlayerRef.current.currentTime = secs;
    setCurrentTime(secs);
    if (!isPlaying) audioPlayerRef.current.play().catch(() => {});
  };

  const triggerAIAnalysis = async () => {
    const err = getSummaryValidationMessage?.();
    if (err) {
      if (await confirm(`${err}\n\n${t("是否立即前往设置页面配置？", "Go to Settings now?")}`, { confirmText: t("前往设置", "Settings") })) onJumpToSettings?.();
      return;
    }
    setShowPromptModal(true);
  };

  const selectedTplObj = promptTemplates.find((x) => x.id === selectedTemplate);
  const isCustom = Boolean(selectedTplObj && !selectedTplObj.is_builtin);
  const statusMap = { completed: "Completed", failed: "Failed", cancelled: "Cancelled", pending: "Queued", downloading: "Downloading", diarizing: "Diarizing", transcribing: "Transcribing", summarizing: "Summarizing", transcribed: "Transcribed" };
  const commentsList = activeTask.metadata?.comments || [];
  const hint = activeTask.status === "failed" ? getNetworkErrorHint(activeTask.error_message, t) : null;

  return (
    <div id="session-detail-view" ref={containerRef} className="flex-1 flex flex-col h-screen font-sans bg-[var(--bg-primary)] relative">
      {isDragging && <div className="fixed inset-0 cursor-col-resize z-[9999]" />}

      <header className="px-10 py-5 border-b border-[var(--border-primary)]/40 bg-[var(--bg-primary)] flex items-center justify-between shrink-0">
        <div className="flex items-center gap-4 min-w-0">
          <button id="btn-back-to-library" onClick={onBack} className="p-2 hover:bg-[var(--bg-hover)] rounded-lg text-[var(--accent-red)] cursor-pointer border-0 bg-transparent"><ChevronLeft size={20} /></button>
          <div className="min-w-0">
            <div className="flex items-center gap-3 flex-wrap">
              <h1 className="text-xl font-extrabold tracking-tight text-[var(--text-primary)] font-display truncate">{activeTask.title || "Untitled Session"}</h1>
              <span className={`${activeTask.status === "failed" ? "bg-red-500/20 text-red-400" : activeTask.status === "cancelled" ? "bg-gray-500/20 text-gray-400" : "bg-[var(--accent-gold)] text-[var(--text-secondary)]"} text-[10px] font-extrabold tracking-widest px-2.5 py-0.5 rounded-sm uppercase`}>
                {statusMap[activeTask.status] || "In Progress"}
              </span>
              {(activeTask.status === "failed" || activeTask.status === "cancelled") && (
                <button onClick={async () => { setIsRetrying(true); try { const r = await fetch(`${API_BASE}/api/tasks/${activeTask.id}/retry`, { method: "POST" }); if (r.ok) onRefreshTask?.(); } finally { setIsRetrying(false); } }} disabled={isRetrying} className="flex items-center gap-1 text-xs text-[var(--accent-gold)] bg-transparent border-0 cursor-pointer">
                  <RefreshCw size={12} className={isRetrying ? "animate-spin" : ""} />{isRetrying ? t("重试中...", "Retrying...") : t("重试", "Retry")}
                </button>
              )}
              {activeTask.url && <a href={activeTask.url} target="_blank" rel="noopener noreferrer" title={t("打开原始播客链接", "Open original podcast link")} className="p-1.5 hover:bg-[var(--bg-hover)] rounded-lg text-[var(--text-muted)]"><Compass size={15} /></a>}
            </div>
            {activeTask.status === "failed" && activeTask.error_message && (
              <div className="text-xs text-red-400 truncate max-w-xl mt-0.5" title={activeTask.error_message}>{activeTask.error_message}{hint ? ` · 💡 ${hint}` : ""}</div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {paragraphs.length > 0 && (
            <button onClick={() => setShowSpeakerModal(true)} title={t("发言人管理", "Manage Speakers")} className="flex items-center gap-1.5 px-3 py-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] text-xs font-bold rounded-lg cursor-pointer">
              <Users size={14} className="text-[var(--accent-red)]" /><span>{t("发言人", "Speakers")}</span>
            </button>
          )}
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)] w-4 h-4" />
            <input type="text" placeholder={t("搜索转录文本...", "Search transcript...")} value={searchWord} onChange={(e) => setSearchWord(e.target.value)} className="pl-9 pr-4 py-1.5 bg-[var(--bg-card)] text-[var(--text-primary)] border border-[var(--border-primary)]/40 rounded-lg text-xs w-52 focus:outline-none focus:ring-1 focus:ring-[#f62440]" />
          </div>
        </div>
      </header>

      <div className="flex-1 flex overflow-hidden min-h-0">
        <div
          className="overflow-y-auto px-10 py-8 border-r border-[var(--border-primary)]/30 h-full shrink-0 custom-scrollbar"
          style={{ width: `${leftWidth}%` }}
          onWheel={() => { setIsUserScrolling(true); clearTimeout(scrollTimeoutRef.current); scrollTimeoutRef.current = setTimeout(() => setIsUserScrolling(false), 4000); }}
        >
          <div className="flex items-center justify-between mb-6 flex-wrap gap-2">
            <h2 className="text-3xl font-extrabold tracking-tight text-[var(--text-primary)] font-display">{t("完整转录文本", "Full Transcript")}</h2>
            <div className="flex items-center gap-1.5">
              {["srt", "vtt", "md"].map((fmt) => (
                <button key={fmt} onClick={() => ensureTranscriptReady() && exportTranscript(activeTask, paragraphs, fmt)} className="flex items-center gap-1 px-2.5 py-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] text-xs font-bold rounded-lg cursor-pointer">
                  <Download size={12} className="text-[var(--accent-red)]" /><span>{fmt.toUpperCase()}</span>
                </button>
              ))}
              {["docx", "pdf"].map((ext) => (
                <button key={ext} onClick={() => ensureTranscriptReady() && triggerBackendExport(activeTask.id, "transcript", ext)} className="flex items-center gap-1 px-2.5 py-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] text-xs font-bold rounded-lg cursor-pointer">
                  <Download size={12} className="text-[var(--accent-red)]" /><span>{ext.toUpperCase()}</span>
                </button>
              ))}
            </div>
          </div>
          <TranscriptList activeTask={activeTask} paragraphs={paragraphs} searchWord={searchWord} activeBubbleRef={activeBubbleRef} isUserScrolling={isUserScrolling} jumpToTimeSeconds={jumpToTimeSeconds} />
        </div>

        <div onMouseDown={() => setIsDragging(true)} className="w-1 cursor-col-resize shrink-0 bg-[#e7bcbb]/40 hover:bg-[var(--accent-red)] transition-colors z-20" />

        <div className="bg-[var(--bg-secondary)]/20 shrink-0 flex flex-col h-full overflow-hidden" style={{ width: `calc(${100 - leftWidth}% - 4px)` }}>
          <div className="flex border-b border-[var(--border-primary)]/30 bg-[var(--bg-primary)]/90 shrink-0 h-12">
            {[["shownotes", t("节目简介", "Shownotes")], ["comments", t("听众热评", "Listener Comments")], ["summary", t("AI 总结", "AI Summary")], ["qa", t("问答", "Q&A")]].map(([k, lbl]) => (
              <button key={k} onClick={() => setDetailSubTab(k)} className={`flex-1 font-sans text-xs uppercase tracking-wider font-bold border-b-2 cursor-pointer bg-transparent ${detailSubTab === k ? "border-[#f62440] text-[var(--accent-red)] bg-[var(--bg-secondary)]/35" : "border-transparent text-[var(--text-tertiary)] hover:text-[var(--accent-red)]"}`}>{lbl}</button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto px-8 py-8 flex flex-col gap-6 custom-scrollbar">
            {detailSubTab === "shownotes" && (
              <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-xl p-6 shadow-xs select-text">
                <div className="flex items-center gap-2 pb-4 border-b border-[var(--border-primary)]/30 mb-5"><FileText size={18} className="text-[var(--accent-red)]" /><h3 className="text-[13px] font-extrabold uppercase tracking-widest text-[var(--text-primary)] font-display">{t("节目大纲时间线", "Shownotes Timeline")}</h3></div>
                <ShownotesRenderer text={activeTask.metadata?.shownotes} onTimeJump={jumpToTimeSeconds} />
              </div>
            )}

            {detailSubTab === "comments" && (
              <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-xl p-6 shadow-xs select-text">
                <div className="flex items-center justify-between pb-4 border-b border-[var(--border-primary)]/30 mb-5">
                  <div className="flex items-center gap-2"><MessageSquare size={18} className="text-[var(--accent-red)]" /><h3 className="text-[13px] font-extrabold uppercase tracking-widest text-[var(--text-primary)] font-display">{t("听众热门评论", "Hot Listener Comments")}</h3></div>
                  <button onClick={async () => { if (!activeTask.url?.startsWith("http")) return alert(t("本地任务无法刷新在线评论", "Local task cannot fetch online comments")); setIsRefreshingComments(true); try { const r = await fetch(`${API_BASE}/api/tasks/${activeTask.id}/metadata/refresh`, { method: "POST" }); if (r.ok) await onRefreshTask?.(); } finally { setIsRefreshingComments(false); } }} disabled={isRefreshingComments} className="flex items-center gap-1.5 px-3 py-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-lg text-xs font-bold cursor-pointer">
                    <RefreshCw size={13} className={isRefreshingComments ? "animate-spin text-[var(--accent-red)]" : "text-[var(--accent-red)]"} /><span>{t("刷新最新评论", "Refresh Comments")}</span>
                  </button>
                </div>
                <div className="flex flex-col gap-4">
                  {commentsList.length ? commentsList.map((c, i) => <CommentItemRenderer key={i} comment={c} onTimeJump={jumpToTimeSeconds} />) : <div className="border-2 border-dashed border-[var(--border-primary)]/40 p-8 text-center rounded-xl text-xs text-[var(--text-muted)] font-bold">{t("暂无被索引的评论", "No comments indexed")}</div>}
                </div>
              </div>
            )}

            {detailSubTab === "summary" && (
              <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-xl p-6 shadow-xs select-text">
                <div className="flex items-center justify-between pb-4 border-b border-[var(--border-primary)]/30 mb-5 flex-wrap gap-2">
                  <div className="flex items-center gap-2"><Sparkles size={18} className="text-[var(--accent-red)]" /><h3 className="text-[13px] font-extrabold uppercase tracking-widest text-[var(--text-primary)] font-display">{t("AI 价值分析报告", "AI VALUE ANALYSIS REPORT")}</h3></div>
                  {activeTask.summary && (
                    <div className="flex items-center gap-1.5">
                      <button onClick={triggerAIAnalysis} disabled={analyzing || activeTask.status === "summarizing"} className="flex items-center gap-1 px-2.5 py-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 text-xs font-bold rounded-lg cursor-pointer"><RefreshCw size={12} /><span>{t("重新生成总结", "Regenerate")}</span></button>
                      <button onClick={() => exportSummaryMarkdown(activeTask)} className="flex items-center gap-1 px-2.5 py-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 text-xs font-bold rounded-lg cursor-pointer"><Download size={12} className="text-[var(--accent-red)]" /><span>MD</span></button>
                      {["docx", "pdf"].map((ext) => <button key={ext} onClick={() => triggerBackendExport(activeTask.id, "summary", ext)} className="flex items-center gap-1 px-2.5 py-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 text-xs font-bold rounded-lg cursor-pointer"><Download size={12} className="text-[var(--accent-red)]" /><span>{ext.toUpperCase()}</span></button>)}
                    </div>
                  )}
                </div>
                {activeTask.status === "summarizing" ? (
                  <div className="flex flex-col items-center py-12 gap-4"><div className="w-10 h-10 border-3 border-[var(--accent-red)] border-t-transparent rounded-full animate-spin" /><p className="text-sm text-[var(--text-muted)] font-semibold">{t("AI 正在深度分析转录文本...", "AI is analyzing the transcript...")}</p></div>
                ) : activeTask.summary ? (
                  <MarkdownRenderer text={activeTask.summary} />
                ) : (
                  <div className="border-2 border-dashed border-[var(--border-primary)]/40 p-8 text-center rounded-xl flex flex-col items-center gap-4">
                    <span className="text-xs text-[var(--text-muted)] font-bold">{t("暂无总结内容", "No summary available")}</span>
                    <button onClick={triggerAIAnalysis} disabled={!["completed", "transcribed", "failed"].includes(activeTask.status) || analyzing} className="flex items-center gap-1.5 px-4 py-2 bg-[var(--accent-red)] disabled:bg-neutral-400 text-white text-xs font-bold rounded-lg border-0 cursor-pointer">
                      <Sparkles size={13} /><span>{t("运行 AI 深度总结", "Run AI Summary")}</span>
                    </button>
                  </div>
                )}
              </div>
            )}

            {detailSubTab === "qa" && <QAChatPanel activeTask={activeTask} MarkdownRenderer={MarkdownRenderer} />}
          </div>
        </div>
      </div>

      <AudioPlayerControl
        activeTask={activeTask}
        isPlaying={isThisPlayingTask ? isPlaying : false}
        togglePlay={() => togglePlay(false)}
        currentTime={isThisPlayingTask ? undefined : 0}
        duration={isThisPlayingTask ? duration : 0}
        playbackRate={playbackRate}
        handleProgressChange={handleProgressChange}
        handleJump={(d) => { if (!isThisPlayingTask || !audioPlayerRef.current) return; const nxt = Math.max(0, Math.min(duration || Infinity, audioPlayerRef.current.currentTime + d)); audioPlayerRef.current.currentTime = nxt; setCurrentTime(nxt); }}
        handleSpeedChange={(r) => { setPlaybackRate(r); if (audioPlayerRef.current) audioPlayerRef.current.playbackRate = r; }}
        isMuted={isMuted} volume={volume}
        handleVolumeInput={(e) => { const v = parseFloat(e.target.value); setVolume(v); setIsMuted(v === 0); if (audioPlayerRef.current) { audioPlayerRef.current.volume = v; audioPlayerRef.current.muted = v === 0; } }}
        toggleMute={() => { const m = !isMuted; setIsMuted(m); if (audioPlayerRef.current) audioPlayerRef.current.muted = m; }}
        formatTime={formatTime} isTriggeringRestore={isTriggeringRestore}
        handleRedownloadAudio={async () => { setIsTriggeringRestore(true); try { const r = await fetch(`${API_BASE}/api/tasks/${activeTask.id}/redownload`, { method: "POST" }); if (r.ok) onRefreshTask?.(); } finally { setIsTriggeringRestore(false); } }}
      />

      <SpeakerManagerModal activeTask={activeTask} showSpeakerModal={showSpeakerModal} setShowSpeakerModal={setShowSpeakerModal} onRefreshTask={onRefreshTask} />

      {showPromptModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center z-50 p-4">
          <div className="bg-[var(--bg-secondary)] border border-[var(--border-primary)]/40 rounded-2xl w-full max-w-[640px] shadow-2xl flex flex-col overflow-hidden max-h-[85vh]">
            <div className="flex items-center justify-between p-5 border-b border-[var(--border-primary)]/20">
              <div className="flex items-center gap-2 text-[var(--accent-red)]"><Sparkles size={18} /><h3 className="text-base font-bold text-[var(--text-primary)]">{t("选用并定制 AI 总结 Prompt", "Select & Customize AI Prompt")}</h3></div>
              <button onClick={() => setShowPromptModal(false)} className="text-[var(--text-muted)] bg-transparent border-0 cursor-pointer text-lg font-bold">×</button>
            </div>
            <div className="flex-1 overflow-y-auto p-5 flex flex-col gap-4">
              <div className="flex gap-2 items-center">
                <div className="flex-1"><TemplateDropdown value={selectedTemplate} onChange={handleTemplateSelect} options={promptTemplates.map((tpl) => ({ value: tpl.id, label: tpl.is_default ? `${tpl.name} [${t("默认", "Default")}]` : tpl.name }))} /></div>
                {isCustom && (
                  <>
                    <button type="button" onClick={async () => { setSavingTpl(true); try { const r = await fetch(`${API_BASE}/api/prompt/template`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: selectedTemplate, name: selectedTplObj.name, description: selectedTplObj.description || "", prompt: customPrompt }) }); if (r.ok) await loadTemplates(); } finally { setSavingTpl(false); } }} disabled={savingTpl} className="px-2.5 py-2 rounded-lg text-xs font-bold border border-[var(--border-primary)]/40 bg-transparent cursor-pointer flex items-center gap-1"><Save size={13} />{t("保存", "Save")}</button>
                    <button type="button" onClick={async () => { if (!await confirm(t(`确定删除模板 "${selectedTplObj.name}" 吗？`, `Delete "${selectedTplObj.name}"?`))) return; const r = await fetch(`${API_BASE}/api/prompt/template/${selectedTemplate}`, { method: "DELETE" }); if (r.ok) { await loadTemplates(); handleTemplateSelect("standard"); } }} className="px-2.5 py-2 rounded-lg text-xs font-bold border border-[var(--border-primary)]/40 text-[var(--accent-red)] bg-transparent cursor-pointer flex items-center gap-1"><Trash2 size={13} />{t("删除", "Delete")}</button>
                  </>
                )}
                <button type="button" onClick={() => { setNewTplName(""); setNewTplDesc(""); setShowSaveAsNewDialog(true); }} className="px-2.5 py-2 rounded-lg text-xs font-bold border border-[var(--border-primary)]/40 bg-transparent cursor-pointer">{t("另存为新模板", "Save as New")}</button>
              </div>
              {loadingTemplate && <div className="text-[10px] text-[var(--text-muted)]">{t("正在载入模版...", "Loading...")}</div>}
              <textarea value={customPrompt} onChange={(e) => setCustomPrompt(e.target.value)} rows={16} className="w-full bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-lg p-3 text-xs font-mono text-[var(--text-primary)] outline-none resize-none" />
            </div>
            <div className="p-5 border-t border-[var(--border-primary)]/20 flex justify-between items-center">
              <button type="button" onClick={async () => { const r = await fetch(`${API_BASE}/api/prompt`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt: customPrompt, default_template_id: selectedTemplate }) }); if (r.ok) { await alert(t("已设为默认模板！", "Saved as default!"), { variant: "success" }); loadTemplates(); } }} className="px-3 py-2 bg-[var(--bg-hover)] text-xs font-bold rounded-lg border-0 cursor-pointer">{t("设为系统默认", "Set Default")}</button>
              <button type="button" onClick={async () => { setShowPromptModal(false); setAnalyzing(true); try { const r = await fetch(`${API_BASE}/api/tasks/${activeTask.id}/summary/start`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt_text: customPrompt }) }); if (r.ok) onRefreshTask?.(); } finally { setAnalyzing(false); } }} className="px-5 py-2 bg-[var(--accent-red)] text-white text-xs font-bold rounded-lg border-0 cursor-pointer flex items-center gap-1.5"><Loader2 size={13} className={analyzing ? "animate-spin" : "hidden"} />{t("开始生成 AI 总结", "Start AI Summary")}</button>
            </div>
          </div>
        </div>
      )}

      {showSaveAsNewDialog && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-[60] p-4">
          <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-xl max-w-md w-full p-5 flex flex-col gap-3">
            <h3 className="text-sm font-bold text-[var(--text-primary)]">{t("另存为新模板", "Save as New Template")}</h3>
            <input type="text" value={newTplName} onChange={(e) => setNewTplName(e.target.value)} placeholder={t("模板名称", "Name")} className="w-full bg-[var(--bg-secondary)] border border-[var(--border-primary)]/40 rounded-lg p-2 text-xs text-[var(--text-primary)]" />
            <input type="text" value={newTplDesc} onChange={(e) => setNewTplDesc(e.target.value)} placeholder={t("模板描述", "Description")} className="w-full bg-[var(--bg-secondary)] border border-[var(--border-primary)]/40 rounded-lg p-2 text-xs text-[var(--text-primary)]" />
            <div className="flex justify-end gap-2">
              <button onClick={() => setShowSaveAsNewDialog(false)} className="px-3 py-1.5 bg-[var(--bg-hover)] text-xs font-bold rounded-lg border-0 cursor-pointer">{t("取消", "Cancel")}</button>
              <button onClick={async () => { if (!newTplName.trim()) return; const r = await fetch(`${API_BASE}/api/prompt/template`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: "", name: newTplName.trim(), description: newTplDesc.trim(), prompt: customPrompt }) }); if (r.ok) { const d = await r.json(); setShowSaveAsNewDialog(false); await loadTemplates(); if (d.id) setSelectedTemplate(d.id); } }} className="px-3 py-1.5 bg-[var(--accent-red)] text-white text-xs font-bold rounded-lg border-0 cursor-pointer">{t("保存", "Save")}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

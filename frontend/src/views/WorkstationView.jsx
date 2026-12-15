import { useEffect, useMemo, useRef, useState } from "react";
import { List, LayoutGrid, Calendar, Play, ChevronDown, Trash2, RefreshCw } from "lucide-react";
import { confirm } from "../components/Dialog.jsx";
import { proxyImage, API_BASE } from "../constants.js";
import { useTaskStore } from "../store/taskStore.js";
import { useTranslation } from "../contexts/I18nContext";
import { formatRelativeDate } from "../utils/format.js";

const parseDurationToMinutes = (str) => {
  if (!str || typeof str !== "string") return 0;
  const parts = str.split(":").map(Number);
  if (parts.some(Number.isNaN)) return 0;
  if (parts.length === 3) return parts[0] * 60 + parts[1] + parts[2] / 60;
  if (parts.length === 2) return parts[0] + parts[1] / 60;
  return 0;
};

const isWithinDays = (dateInput, days) => {
  if (!dateInput) return false;
  const d = new Date(dateInput);
  return !Number.isNaN(d.getTime()) && (Date.now() - d.getTime()) / 86400000 <= days;
};

const DEFAULT_THUMBS = [
  "https://images.unsplash.com/photo-1598488035139-bdbb2231ce04?q=80&w=600&auto=format&fit=crop",
  "https://images.unsplash.com/photo-1516280440614-37939bbacd6a?q=80&w=600&auto=format&fit=crop",
  "https://images.unsplash.com/photo-1507838153414-b4b713384a76?q=80&w=600&auto=format&fit=crop",
  "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?q=80&w=600&auto=format&fit=crop",
];

function CustomDropdown({ label, value, options, onChange }) {
  const [isOpen, setIsOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) setIsOpen(false); };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);

  const selected = options.find((o) => o.value === value) || options[0];
  return (
    <div className="flex items-center gap-2" ref={ref}>
      <span className="text-[11px] font-extrabold text-[var(--text-muted)] uppercase tracking-widest">{label}</span>
      <div className="relative">
        <button
          type="button"
          onClick={() => setIsOpen(!isOpen)}
          className={`w-36 flex items-center justify-between bg-[var(--bg-hover)] border px-3 py-1.5 rounded-lg text-xs font-bold text-[var(--text-secondary)] transition-all text-left outline-none cursor-pointer ${
            isOpen ? "border-[var(--accent-red)] ring-1 ring-[var(--accent-red)]" : "border-[var(--border-primary)]/20 hover:border-[var(--accent-red)]/50"
          }`}
        >
          <span className="truncate">{selected.label}</span>
          <ChevronDown size={14} className={`text-[var(--text-muted)] transition-transform duration-200 ${isOpen ? "rotate-180 text-[var(--accent-red)]" : ""}`} />
        </button>
        {isOpen && (
          <div className="absolute left-0 mt-1 w-36 bg-[var(--bg-hover)] border border-[var(--border-primary)]/40 rounded-lg shadow-lg z-50 overflow-hidden animate-fade-in">
            {options.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => { onChange(opt.value); setIsOpen(false); }}
                className={`w-full text-left px-4 py-2.5 text-xs font-bold transition-all cursor-pointer border-0 outline-none block ${
                  opt.value === value ? "bg-[var(--accent-red)] text-white" : "text-[var(--text-secondary)] bg-transparent hover:bg-[var(--accent-red-light)]/40 hover:text-[var(--accent-red)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default function WorkstationView({ onOpenSession, onDeleteTask }) {
  const { t } = useTranslation();
  const tasks = useTaskStore((s) => s.tasks);
  const [importedDateFilter, setImportedDateFilter] = useState("All Time");
  const [publishedDateFilter, setPublishedDateFilter] = useState("All Time");
  const [durationFilter, setDurationFilter] = useState("All");
  const [viewMode, setViewMode] = useState("grid");
  const [retryingId, setRetryingId] = useState(null);

  const handleRetry = async (e, taskId) => {
    e.stopPropagation();
    setRetryingId(taskId);
    try {
      await fetch(`${API_BASE}/api/tasks/${taskId}/retry`, { method: "POST" });
    } catch (err) {
      console.error("Error retrying task:", err);
    } finally {
      setRetryingId(null);
    }
  };

  const handleDelete = async (e, session) => {
    e.stopPropagation();
    if (typeof onDeleteTask === "function" && await confirm(t(`确定要删除任务 "${session.title}" 并擦除音频缓存吗？`, `Determine to delete this task "${session.title}" and wipe audio cache?`))) {
      onDeleteTask(session.id);
    }
  };

  const sessions = useMemo(() => tasks.map((task, idx) => ({
    id: task.id,
    title: task.title || `Session ${idx + 1}`,
    date: task.date || formatRelativeDate(task.created_at) || "TODAY",
    duration: task.duration || "00:00",
    thumbnail: proxyImage(task.image_url || task.thumbnail) || DEFAULT_THUMBS[idx % DEFAULT_THUMBS.length],
    rawTask: task,
  })), [tasks]);

  const filtered = useMemo(() => sessions.filter((s) => {
    if (durationFilter !== "All") {
      const m = parseDurationToMinutes(s.duration);
      if ((durationFilter === "< 30m" && m >= 30) || (durationFilter === "> 30m" && m < 30)) return false;
    }
    if (importedDateFilter !== "All Time" && !isWithinDays(s.rawTask.created_at, importedDateFilter === "Last 7 Days" ? 7 : 30)) return false;
    if (publishedDateFilter !== "All Time" && !isWithinDays(s.rawTask.metadata?.pub_date, publishedDateFilter === "Last 7 Days" ? 7 : 30)) return false;
    return true;
  }), [sessions, durationFilter, importedDateFilter, publishedDateFilter]);

  const dateOpts = [
    { value: "All Time", label: t("全部时间", "All Time") },
    { value: "Last 7 Days", label: t("最近7天", "Last 7 Days") },
    { value: "Last 30 Days", label: t("最近30天", "Last 30 Days") },
  ];

  return (
    <div id="workstation-view-section" className="flex-1 overflow-y-auto w-full">
      <div className="max-w-[1280px] mx-auto p-10 font-sans w-full">
        <div className="mb-8">
          <h2 className="text-4xl font-extrabold tracking-tight text-[var(--text-primary)] font-display">{t("工作台", "Workstation")}</h2>
          <p className="text-sm text-[var(--text-muted)] mt-1 font-medium">{t("在多轨可视化工作台中选择并解析您的音频档案。", "Select and parse any acoustic trace inside the advanced multi-track visualizer.")}</p>
        </div>

        <div className="bg-[var(--bg-secondary)]/50 border border-[var(--border-primary)]/30 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-8">
          <div className="flex flex-wrap items-center gap-4">
            <CustomDropdown label={t("导入日期：", "Imported:")} value={importedDateFilter} onChange={setImportedDateFilter} options={dateOpts} />
            <div className="h-4 w-[1px] bg-[var(--border-primary)]/30 hidden sm:block" />
            <CustomDropdown label={t("发布日期：", "Published:")} value={publishedDateFilter} onChange={setPublishedDateFilter} options={dateOpts} />
            <div className="h-4 w-[1px] bg-[var(--border-primary)]/30 hidden sm:block" />
            <CustomDropdown
              label={t("时长：", "Duration:")} value={durationFilter} onChange={setDurationFilter}
              options={[{ value: "All", label: t("全部", "All") }, { value: "< 30m", label: t("30分钟以内", "Under 30 mins") }, { value: "> 30m", label: t("30分钟以上", "Over 30 mins") }]}
            />
          </div>
          <div className="flex items-center bg-[var(--bg-hover)] p-0.5 rounded-lg border border-[var(--border-primary)]/20 self-end sm:self-auto">
            {[["grid", LayoutGrid], ["list", List]].map(([mode, Icon]) => (
              <button
                key={mode}
                onClick={() => setViewMode(mode)}
                className={`p-1.5 rounded-md transition-all cursor-pointer border-0 outline-none ${viewMode === mode ? "bg-[var(--bg-card)] text-[var(--accent-red)]" : "text-[var(--text-muted)] bg-transparent"}`}
              >
                <Icon size={14} />
              </button>
            ))}
          </div>
        </div>

        {viewMode === "grid" ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
            {filtered.map((s) => (
              <div key={s.id} onClick={() => onOpenSession(s.rawTask)} className="bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-xl overflow-hidden hover:border-[var(--accent-red)]/50 hover:shadow-sm transition-all flex flex-col group cursor-pointer">
                <div className="aspect-[4/3] bg-neutral-900 relative overflow-hidden shrink-0">
                  <div className="absolute inset-0 bg-gradient-to-br from-neutral-800 to-neutral-950 flex flex-col items-center justify-center text-white/50 p-4 text-center select-none">
                    <span className="text-2xl font-bold uppercase font-mono tracking-widest text-[var(--accent-red)]/70">{(s.rawTask.podcast_name || s.title || "WM").slice(0, 2)}</span>
                    <span className="text-[10px] mt-1 text-[var(--text-muted)] line-clamp-1 max-w-[80%]">{s.rawTask.podcast_name || s.title}</span>
                  </div>
                  {s.thumbnail && <img src={s.thumbnail} alt={s.title} referrerPolicy="no-referrer" className="w-full h-full object-cover transition-transform group-hover:scale-103 duration-500 opacity-95 relative z-1" onError={(e) => { e.target.style.display = "none"; }} />}
                  <span className="absolute top-3 right-3 bg-black/75 backdrop-blur-xs text-white text-[11px] font-mono font-extrabold px-2.5 py-1 rounded-sm">{s.duration}</span>
                  <button type="button" onClick={(e) => handleDelete(e, s)} className="absolute top-3 left-3 bg-black/75 hover:bg-[var(--accent-red)] text-white/80 hover:text-white p-1.5 rounded-full border-0 cursor-pointer z-10" title={t("删除任务", "Delete Task")}><Trash2 size={13} /></button>
                  <div className="absolute inset-0 bg-gradient-to-t from-black/50 via-transparent to-transparent opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
                    <div className="w-12 h-12 bg-[var(--accent-red)] text-white flex items-center justify-center rounded-full shadow-lg"><Play size={18} fill="white" className="ml-0.5" /></div>
                  </div>
                </div>
                <div className="p-5 flex-1 flex flex-col justify-between min-w-0">
                  <div className="min-w-0">
                    {s.rawTask.podcast_name && <span className="text-[10px] font-extrabold text-[var(--accent-red)] uppercase tracking-wider truncate block">{s.rawTask.podcast_name}</span>}
                    <h3 className="font-bold text-base text-[var(--text-primary)] font-display leading-snug group-hover:text-[var(--accent-red)] transition-colors line-clamp-2" title={s.title}>{s.title}</h3>
                    {(s.rawTask.status === "failed" || s.rawTask.status === "cancelled") && (
                      <div className="flex items-center gap-2 mt-1">
                        <span className={`text-[10px] font-extrabold px-2 py-0.5 rounded-sm uppercase ${s.rawTask.status === "failed" ? "bg-red-500/20 text-red-400" : "bg-gray-500/20 text-gray-400"}`}>
                          {s.rawTask.status === "failed" ? t("失败", "Failed") : t("已取消", "Cancelled")}
                        </span>
                        <button onClick={(e) => handleRetry(e, s.id)} disabled={retryingId === s.id} className="flex items-center gap-1 text-[10px] font-bold text-[var(--accent-gold)] bg-transparent border-0 cursor-pointer p-0">
                          <RefreshCw size={11} className={retryingId === s.id ? "animate-spin" : ""} />{retryingId === s.id ? t("重试中", "Retrying") : t("重试", "Retry")}
                        </button>
                      </div>
                    )}
                    <div className="flex flex-col gap-1 text-[11px] text-[var(--text-muted)] mt-2 font-semibold select-none">
                      <div className="flex items-center gap-1.5"><Calendar size={12} className="text-[var(--accent-red)]" /><span>{t("导入于: ", "Imported: ")}{s.date}</span></div>
                      {s.rawTask.metadata?.pub_date && <div className="flex items-center gap-1.5 text-[var(--accent-red)]"><Calendar size={12} /><span>{t("发布于: ", "Published: ")}{formatRelativeDate(s.rawTask.metadata.pub_date)}</span></div>}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            {filtered.map((s) => (
              <div key={s.id} onClick={() => onOpenSession(s.rawTask)} className="flex items-center justify-between p-4 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 hover:border-[var(--accent-red)]/55 rounded-xl cursor-pointer transition-all">
                <div className="flex items-center gap-4 min-w-0 flex-1">
                  <img src={s.thumbnail} alt="" referrerPolicy="no-referrer" className="w-14 h-11 object-cover rounded-md border border-[var(--border-primary)]/20 shrink-0" onError={(e) => { e.target.style.display = "none"; }} />
                  <div className="min-w-0 flex-1">
                    {s.rawTask.podcast_name && <span className="text-[10px] font-extrabold text-[var(--accent-red)] uppercase tracking-wider truncate block max-w-md">{s.rawTask.podcast_name}</span>}
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-display truncate" title={s.title}>{s.title}</h3>
                    <div className="flex flex-wrap items-center gap-x-3 mt-1 text-[11px] font-semibold text-[var(--text-muted)]">
                      <span>{t("时长：", "Duration: ")}{s.duration}</span>
                      <span>• {t("导入于: ", "Imported: ")}{s.date}</span>
                      {s.rawTask.metadata?.pub_date && <span className="text-[var(--accent-red)]">• {t("发布于: ", "Published: ")}{formatRelativeDate(s.rawTask.metadata.pub_date)}</span>}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button onClick={(e) => { e.stopPropagation(); onOpenSession(s.rawTask); }} className="bg-[var(--accent-red)] text-white text-xs font-semibold px-4 py-2 rounded-lg border-0 cursor-pointer">{t("打开", "Open")}</button>
                  {(s.rawTask.status === "failed" || s.rawTask.status === "cancelled") && (
                    <button onClick={(e) => handleRetry(e, s.id)} disabled={retryingId === s.id} className="flex items-center gap-1 bg-[var(--accent-gold)]/10 text-[var(--accent-gold)] text-xs font-semibold px-3 py-2 rounded-lg border-0 cursor-pointer">
                      <RefreshCw size={13} className={retryingId === s.id ? "animate-spin" : ""} />{retryingId === s.id ? t("重试中...", "Retrying...") : t("重试", "Retry")}
                    </button>
                  )}
                  <button type="button" onClick={(e) => handleDelete(e, s)} className="p-1.5 hover:bg-[var(--accent-red-light)]/50 text-[var(--text-muted)] hover:text-[var(--accent-red)] rounded-full border-0 bg-transparent cursor-pointer" title={t("删除任务", "Delete Task")}><Trash2 size={15} /></button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

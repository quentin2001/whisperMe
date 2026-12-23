import { useEffect, useMemo, useRef, useState, useCallback } from "react";
import { Play, Trash2, BarChart3, Plus, Calendar, Compass, Sun, Moon, Monitor } from "lucide-react";
import { proxyImage } from "../constants.js";
import { useTheme } from "../contexts/ThemeContext.jsx";
import { alert, confirm } from "../components/Dialog.jsx";
import { useTranslation } from "../contexts/I18nContext";
import { formatRelativeDate } from "../utils/format.js";
import { isTaskActive } from "../utils/validation.js";

const STEP_HEIGHTS = ["h-7","h-3","h-5","h-2","h-6","h-4","h-3","h-2","h-6","h-3","h-5","h-4","h-7","h-4","h-6","h-3"];
const DEFAULT_THUMBS = [
  "https://images.unsplash.com/photo-1598488035139-bdbb2231ce04?q=80&w=600&auto=format&fit=crop",
  "https://images.unsplash.com/photo-1516280440614-37939bbacd6a?q=80&w=600&auto=format&fit=crop",
  "https://images.unsplash.com/photo-1507838153414-b4b713384a76?q=80&w=600&auto=format&fit=crop",
  "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?q=80&w=600&auto=format&fit=crop",
];

export const AmenBreakWidget = () => {
  const [isHovered, setIsHovered] = useState(false);
  const [isPressing, setIsPressing] = useState(false);
  const [activeStep, setActiveStep] = useState(-1);

  const audioCtxRef = useRef(null);
  const masterGainRef = useRef(null);
  const audioBufferRef = useRef(null);
  const loadPromiseRef = useRef(null);
  const sourceNodeRef = useRef(null);
  const isPressingRef = useRef(false);
  const bpmRef = useRef(102.85);
  const nextNoteTimeRef = useRef(0);
  const currentStepRef = useRef(0);
  const timerIDRef = useRef(null);
  const rafRef = useRef(null);
  const pressStartRef = useRef(0);

  useEffect(() => () => {
    if (timerIDRef.current) clearTimeout(timerIDRef.current);
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
  }, []);

  const getAudioContext = useCallback(() => {
    if (!audioCtxRef.current) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      const ctx = new Ctx();
      const gain = ctx.createGain();
      gain.gain.value = 0;
      gain.connect(ctx.destination);
      audioCtxRef.current = ctx;
      masterGainRef.current = gain;
    }
    if (audioCtxRef.current.state === "suspended") audioCtxRef.current.resume();
    return { ctx: audioCtxRef.current, masterGain: masterGainRef.current };
  }, []);

  const ensureAudioBuffer = useCallback(async (ctx) => {
    if (audioBufferRef.current) return audioBufferRef.current;
    if (!loadPromiseRef.current) {
      loadPromiseRef.current = fetch("./amen_break_sliced.wav")
        .then((r) => r.arrayBuffer())
        .then((buf) => ctx.decodeAudioData(buf))
        .then((decoded) => { audioBufferRef.current = decoded; return decoded; })
        .catch(() => null);
    }
    return loadPromiseRef.current;
  }, []);

  const startLoop = useCallback(async () => {
    const { ctx, masterGain } = getAudioContext();
    const buf = await ensureAudioBuffer(ctx);
    if (!ctx || !buf || !isPressingRef.current) return;
    if (sourceNodeRef.current) { try { sourceNodeRef.current.stop(); } catch { /* noop */ } }
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.loop = true;
    src.loopStart = 0;
    src.loopEnd = 7.0;
    src.playbackRate.value = bpmRef.current / 137.14;
    src.connect(masterGain);
    src.start(0);
    sourceNodeRef.current = src;
  }, [getAudioContext, ensureAudioBuffer]);

  const startScheduleLoop = useCallback(() => {
    const step = () => {
      const { ctx } = getAudioContext();
      if (!ctx) return;
      while (nextNoteTimeRef.current < ctx.currentTime + 0.1) {
        const s = currentStepRef.current;
        setActiveStep(s);
        nextNoteTimeRef.current += 0.25 * (60.0 / bpmRef.current);
        currentStepRef.current = (s + 1) % 16;
      }
      timerIDRef.current = setTimeout(step, 25);
    };
    step();
  }, [getAudioContext]);

  const startBpmLoop = useCallback(() => {
    const tick = () => {
      if (isPressingRef.current) {
        const dt = Date.now() - pressStartRef.current;
        bpmRef.current = dt < 1200 ? 102.85 : dt < 2400 ? 102.85 + (34.29 * (dt - 1200)) / 1200 : dt < 3600 ? 137.14 : Math.min(bpmRef.current + 0.025, 220);
      } else {
        bpmRef.current = Math.max(bpmRef.current - 1.2, 102.85);
      }
      if (sourceNodeRef.current) sourceNodeRef.current.playbackRate.value = bpmRef.current / 137.14;
      if (isPressingRef.current || bpmRef.current > 102.86) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        rafRef.current = null;
      }
    };
    if (!rafRef.current) rafRef.current = requestAnimationFrame(tick);
  }, []);

  const handlePointerDown = (e) => {
    e.preventDefault();
    setIsPressing(true);
    isPressingRef.current = true;
    pressStartRef.current = Date.now();
    const { ctx, masterGain } = getAudioContext();
    if (!ctx) return;
    startLoop();
    masterGain.gain.cancelScheduledValues(ctx.currentTime);
    masterGain.gain.setValueAtTime(masterGain.gain.value, ctx.currentTime);
    masterGain.gain.linearRampToValueAtTime(1, ctx.currentTime + 0.15);
    if (timerIDRef.current === null) {
      currentStepRef.current = 0;
      nextNoteTimeRef.current = ctx.currentTime;
      startScheduleLoop();
    }
    startBpmLoop();
  };

  const handlePointerUp = () => {
    setIsPressing(false);
    isPressingRef.current = false;
    if (audioCtxRef.current && masterGainRef.current) {
      const ctx = audioCtxRef.current;
      const g = masterGainRef.current.gain;
      g.cancelScheduledValues(ctx.currentTime);
      g.setValueAtTime(g.value, ctx.currentTime);
      g.linearRampToValueAtTime(0, ctx.currentTime + 1);
    }
    if (sourceNodeRef.current) {
      const src = sourceNodeRef.current;
      setTimeout(() => { try { src.stop(); } catch { /* noop */ } }, 1000);
      sourceNodeRef.current = null;
    }
    setTimeout(() => {
      if (!isPressingRef.current) {
        clearTimeout(timerIDRef.current);
        timerIDRef.current = null;
        setActiveStep(-1);
      }
    }, 1000);
  };

  return (
    <div
      className={`relative overflow-hidden bg-transparent w-full transition-all duration-300 select-none cursor-pointer ${isPressing ? "scale-[0.98]" : "scale-100"}`}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => { setIsHovered(false); if (isPressing) handlePointerUp(); }}
      onPointerDown={handlePointerDown}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      onContextMenu={(e) => e.preventDefault()}
    >
      <div className="py-2 px-0.5 relative z-10 flex flex-col h-full justify-center min-h-[40px]">
        <div className="flex justify-between items-center h-8 w-full gap-1">
          {STEP_HEIGHTS.map((hCls, idx) => {
            const isActive = activeStep === idx;
            return (
              <div
                key={idx}
                className={`w-1.5 rounded-full transition-all duration-[70ms] origin-center ${hCls} ${
                  !isHovered && !isPressing ? "bg-[var(--border-primary)]/60" : ""
                } ${isHovered && !isPressing ? "bg-[var(--text-secondary)]/40" : ""} ${
                  isPressing && isActive ? "bg-[var(--accent-red)] shadow-[0_0_8px_rgba(246,36,64,0.6)] scale-y-110 z-10" : ""
                } ${isPressing && !isActive ? "bg-[var(--accent-red-light)] animate-audio-wave" : ""}`}
                style={isPressing && !isActive ? { animationDelay: `${(idx % 6) * 0.12}s` } : {}}
              />
            );
          })}
        </div>
      </div>
      <div className={`absolute inset-0 bg-[var(--accent-red)]/3 transition-opacity duration-500 pointer-events-none ${isPressing ? "opacity-100" : "opacity-0"}`} />
    </div>
  );
};

export default function LibraryView({ tasks, configData, onOpenSession, onJumpToWorkstation, onNewSessionTrigger, onDeleteTask }) {
  const { t } = useTranslation();
  const { themeMode, cycleTheme } = useTheme();

  const isConfigured = useMemo(() => {
    if (!configData) return false;
    if (configData.asr_mode === "online") {
      const p = configData.online_asr_provider || "mimo";
      if (p === "custom" && !configData.custom_asr_endpoint) return false;
      if (p === "funasr" && !configData.online_base_url) return false;
      if (p !== "custom" && p !== "funasr" && (!configData.online_base_url || !configData.online_model || !configData.online_api_key)) return false;
    } else if (!configData.local_whisper_model_path) {
      return false;
    }
    if (configData.summary_mode === "online") {
      return Boolean(configData.online_summary_base_url && configData.online_summary_model && configData.online_summary_api_key);
    }
    return Boolean(configData.ollama_url && configData.ollama_model);
  }, [configData]);

  const activeEngineName = useMemo(() => {
    if (!isConfigured) return "NONE";
    if (configData.asr_mode === "online") return configData.online_model || "V3-NOIR";
    const name = (configData.local_whisper_model_path || "").split(/[\\/]/).pop() || "V3-NOIR";
    return name.includes("paraformer") || name.toLowerCase() === "funasr" ? "FunASR Paraformer" : name;
  }, [isConfigured, configData]);

  const sessions = useMemo(() => tasks.map((task, idx) => {
    const uiStatus = isTaskActive(task.status) ? "IN_PROGRESS" : task.status === "failed" ? "FAILED" : task.status === "cancelled" ? "CANCELLED" : "COMPLETED";
    const d = task.created_at ? new Date(task.created_at) : null;
    const validD = d && !Number.isNaN(d.getTime());
    return {
      id: task.id,
      title: task.title || `Session ${idx + 1}`,
      date: task.date || (validD ? formatRelativeDate(task.created_at) : "TODAY"),
      time: task.time || (validD ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""),
      duration: task.duration || "--:--",
      status: uiStatus,
      thumbnail: proxyImage(task.image_url || task.thumbnail) || DEFAULT_THUMBS[idx % DEFAULT_THUMBS.length],
      progress: task.progress ?? 0,
      rawTask: task,
    };
  }), [tasks]);

  const totalHoursFormatted = useMemo(() => {
    const totalSec = tasks.reduce((acc, task) => {
      if (typeof task.duration === "number") return acc + task.duration;
      if (typeof task.duration !== "string") return acc;
      const parts = task.duration.split(":").map(Number);
      if (parts.some(Number.isNaN)) return acc;
      return acc + (parts.length === 3 ? parts[0] * 3600 + parts[1] * 60 + parts[2] : parts.length === 2 ? parts[0] * 60 + parts[1] : 0);
    }, 0);
    return totalSec < 3600 ? `${Math.round(totalSec / 60)}m` : `${(totalSec / 3600).toFixed(1)}h`;
  }, [tasks]);

  const heatmapCells = useMemo(() => {
    const msInDay = 86400000;
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const start = new Date(today.getTime() - 111 * msInDay);
    const dayMap = {};
    for (let i = 0; i < 112; i++) {
      const dt = new Date(start.getTime() + i * msInDay);
      dayMap[dt.toLocaleDateString()] = { count: 0, date: dt };
    }
    tasks.forEach((task) => {
      const td = task.created_at ? new Date(task.created_at) : task.date === "TODAY" ? new Date() : task.date ? new Date(task.date) : null;
      if (td && !Number.isNaN(td.getTime())) {
        const key = new Date(td.getFullYear(), td.getMonth(), td.getDate()).toLocaleDateString();
        if (dayMap[key]) dayMap[key].count += 1;
      }
    });
    return Object.values(dayMap).map((item, id) => ({
      id,
      date: item.date,
      count: item.count,
      level: item.count === 0 ? 0 : item.count === 1 ? 1 : item.count === 2 ? 2 : 3,
    }));
  }, [tasks]);

  return (
    <div id="library-view-section" className="flex-1 overflow-y-auto w-full">
      <div className="max-w-[1280px] mx-auto p-10 font-sans w-full">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-8">
          <div>
            <h2 className="text-4xl font-extrabold tracking-tight text-[var(--text-primary)] font-display">{t("媒体库", "Library")}</h2>
            <p className="text-sm text-[var(--text-muted)] mt-1 font-medium">{t("管理您的音频档案与 AI 转录内容。", "Manage your acoustic archives and AI-powered transcriptions.")}</p>
          </div>
          <div className="shrink-0 self-start sm:self-center flex items-center gap-2">
            <button onClick={cycleTheme} title={themeMode === "light" ? t("浅色模式", "Light mode") : themeMode === "dark" ? t("深色模式", "Dark mode") : t("跟随系统", "Follow system")} className="w-8 h-8 rounded-full flex items-center justify-center bg-[var(--bg-hover)] hover:bg-[var(--border-primary)]/40 text-[var(--text-secondary)] cursor-pointer border-0">
              {themeMode === "light" && <Sun size={15} />}
              {themeMode === "dark" && <Moon size={15} />}
              {themeMode === "system" && <Monitor size={15} />}
            </button>
            <div className={`inline-flex items-center gap-2 text-[11px] font-bold px-3 py-1.5 rounded-full uppercase tracking-wider border ${isConfigured ? "bg-[var(--accent-red-light)]/40 text-[var(--accent-red)] border-[var(--accent-red-light)]/30" : "bg-[var(--bg-hover)] text-[var(--text-secondary)] border-[var(--border-primary)]"}`}>
              <span className={`w-1.5 h-1.5 rounded-full ${isConfigured ? "bg-[var(--accent-red)]" : "bg-[var(--text-secondary)]"}`} />
              <span>{t("当前引擎：", "Active Engine: ")}{isConfigured ? activeEngineName : t("无", "None")}</span>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6 mb-10">
          <div id="block-begin-session" className="lg:col-span-2 bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-6 shadow-xs flex flex-col justify-between relative overflow-hidden">
            <div>
              <h3 className="text-3xl font-bold tracking-tight text-[var(--text-primary)] font-display">{t("解析播客链接", "Parse Podcast Link")}</h3>
              <p className="text-[var(--text-muted)] text-sm mt-2 max-w-lg leading-relaxed">{t("输入单集播客链接或上传本地音频文件，系统将自动进行抓取、转录与大语言模型总结。", "Enter a podcast link or upload a local audio file to automatically extract, transcribe, and summarize.")}</p>
            </div>
            <div className="mt-8 flex items-center gap-4 relative z-10">
              <button id="btn-add-link-hero" onClick={onNewSessionTrigger} className="bg-[var(--accent-red)] hover:bg-[var(--accent-red-dark)] text-white font-semibold px-6 py-3 rounded-lg flex items-center gap-2.5 shadow-sm cursor-pointer border-0">
                <Plus size={18} /><span>{t("新建任务", "Add New Link")}</span>
              </button>
            </div>
          </div>

          <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-6 shadow-xs flex flex-col justify-between">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--accent-red)] mb-4 flex items-center gap-1.5"><BarChart3 size={15} />{t("库活跃统计", "Library Pulse")}</h4>
              <div className="flex flex-col gap-4">
                <div className="flex items-center justify-between border-b border-[var(--border-primary)]/20 pb-3">
                  <span className="text-[13px] font-semibold text-[var(--text-muted)]">{t("录音总数", "Total Recordings")}</span>
                  <span className="text-lg font-extrabold text-[var(--text-primary)] font-mono">{sessions.length}</span>
                </div>
                <div className="flex items-center justify-between pb-1">
                  <span className="text-[13px] font-semibold text-[var(--text-muted)]">{t("已转录时长", "Hours Transcribed")}</span>
                  <span className="text-lg font-extrabold text-[var(--text-primary)] font-mono">{totalHoursFormatted}</span>
                </div>
              </div>
            </div>
            <div className="mt-4"><AmenBreakWidget /></div>
          </div>

          <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-6 shadow-xs flex flex-col justify-between overflow-hidden min-w-0">
            <div className="flex flex-col flex-1">
              <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--accent-red)] mb-2 flex items-center gap-1.5"><span className="w-1.5 h-1.5 rounded-full bg-[var(--accent-red)] animate-pulse" />{t("声音活力值", "Acoustic Energy")}</h4>
              <p className="text-[10px] text-[var(--text-muted)] font-semibold mb-4">{t("周度声音处理热力分布", "Weekly voice processing density")}</p>
              <div className="flex-1 flex items-center w-full">
                <div className="w-full grid grid-rows-7 grid-flow-col auto-cols-fr gap-[3px]">
                  {heatmapCells.map((c) => <div key={c.id} className={`w-full aspect-square rounded-[2.5px] heatmap-${c.level} hover:scale-110 transition-transform cursor-pointer`} title={`${c.date.toLocaleDateString()}: ${c.count}`} />)}
                </div>
              </div>
            </div>
            <div className="flex items-center justify-between text-[9px] text-[var(--text-muted)] font-bold tracking-wider mt-4">
              <span>{t("较少", "LESS")}</span>
              <div className="flex gap-1.5">{[0, 1, 2, 3].map((lvl) => <div key={lvl} className={`w-[10px] h-[10px] heatmap-legend-${lvl} rounded-[2px]`} />)}</div>
              <span>{t("较多", "MORE")}</span>
            </div>
          </div>
        </div>

        <section className="mb-10">
          <h3 className="text-2xl font-bold tracking-tight text-[var(--text-primary)] font-display mb-4">{t("最近录音列表", "Recent Recordings")}</h3>
          <div className="flex flex-col gap-3">
            {sessions.slice(0, 5).map((s) => (
              <div key={s.id} id={`session-row-${s.id}`} onClick={() => onOpenSession(s.rawTask)} className="flex flex-col md:flex-row md:items-center justify-between p-4 bg-[var(--bg-card)] rounded-lg border border-[var(--border-primary)]/30 cursor-pointer hover:border-[var(--accent-red)]/65 transition-all">
                <div className="flex items-center gap-3.5">
                  <div className="w-12 h-12 rounded-lg overflow-hidden shrink-0 border border-[var(--border-primary)]/30 bg-[var(--bg-hover)]/50 relative">
                    <div className="w-full h-full flex items-center justify-center text-[var(--text-muted)] font-bold text-xs absolute inset-0">{(s.title || "?").charAt(0)}</div>
                    {s.thumbnail && <img src={s.thumbnail} alt="" referrerPolicy="no-referrer" className="w-full h-full object-cover absolute inset-0 z-1" onError={(e) => { e.target.style.display = "none"; }} />}
                  </div>
                  <div className="min-w-0 flex-1">
                    {s.rawTask.podcast_name && <span className="text-[10px] font-extrabold text-[var(--accent-red)] uppercase tracking-wider truncate block max-w-md">{s.rawTask.podcast_name}</span>}
                    <h4 className="font-bold text-sm text-[var(--text-primary)] font-display truncate" title={s.title}>{s.title}</h4>
                    <div className="flex flex-wrap items-center gap-x-3 mt-1 text-[11px] font-semibold text-[var(--text-tertiary)]">
                      <span>{t("时长：", "Duration: ")}{s.duration}</span>
                      <span>• <Calendar size={11} className="inline text-[var(--accent-red)]" /> {t("导入于: ", "Imported: ")}{s.date} {s.time}</span>
                      {s.rawTask.metadata?.pub_date && <span className="text-[var(--accent-red)]">• {t("发布于: ", "Published: ")}{formatRelativeDate(s.rawTask.metadata.pub_date)}</span>}
                      <span>• {s.status === "IN_PROGRESS" ? `${t("处理中", "In Progress")} (${Math.round(s.progress)}%)` : s.status === "FAILED" ? t("失败", "Failed") : s.status === "CANCELLED" ? t("已取消", "Cancelled") : t("已完成", "Completed")}</span>
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-1 text-[var(--text-muted)] mt-3 md:mt-0">
                  <button className="p-1.5 hover:bg-[var(--bg-hover)]/50 hover:text-[var(--text-primary)] rounded-full border-0 bg-transparent cursor-pointer" onClick={(e) => { e.stopPropagation(); onOpenSession(s.rawTask); }}><Play size={14} /></button>
                  <a href={s.rawTask.url} target="_blank" rel="noopener noreferrer" title={t("打开原始播客链接", "Open original podcast link")} className="p-1.5 hover:bg-[var(--bg-hover)]/50 rounded-full text-[var(--text-muted)] hover:text-[var(--text-primary)]" onClick={(e) => e.stopPropagation()}><Compass size={14} /></a>
                  <button className="p-1.5 hover:bg-[var(--accent-red-light)]/50 hover:text-[var(--accent-red)] rounded-full border-0 bg-transparent cursor-pointer" onClick={async (e) => {
                    e.stopPropagation();
                    if (typeof onDeleteTask === "function" && await confirm(t(`确定要删除任务 "${s.title}" 并擦除音频缓存吗？`, `Determine to delete this task "${s.title}" and wipe audio cache?`))) onDeleteTask(s.id);
                    else if (typeof onDeleteTask !== "function") await alert("Delete unavailable");
                  }}><Trash2 size={14} /></button>
                </div>
              </div>
            ))}
          </div>
          <button id="btn-jump-to-workstation" onClick={onJumpToWorkstation} className="w-full mt-4 py-3 bg-transparent border border-dashed border-[var(--border-primary)] hover:border-[var(--accent-red)] rounded-lg text-[var(--accent-red)] font-semibold text-sm cursor-pointer">
            {t("在工作台中查看全部", "View All in Workstation")} →
          </button>
        </section>
      </div>
    </div>
  );
}

import { Library, Sliders, Settings, Cpu, Bell, Play, Pause, X } from "lucide-react";
import { useConfigStore } from "../store/configStore.js";
import { usePlayerStore } from "../store/playerStore.js";
import { useTranslation } from "../contexts/I18nContext";
import { proxyImage } from "../constants.js";
import { formatTime } from "../utils/format.js";

export default function Sidebar({
  currentTab,
  onTabChange,
  versionInfo,
  isConfigInvalid,
  onTogglePlay,
  onSeek,
  onCloseMiniPlayer,
  onOpenPlayingTask
}) {
  const { t } = useTranslation();
  const perfData = useConfigStore(state => state.perfData);
  const playingTask = usePlayerStore(state => state.playingTask);
  const isPlaying = usePlayerStore(state => state.isPlaying);
  const currentTime = usePlayerStore(state => state.currentTime);
  const duration = usePlayerStore(state => state.duration);
  const pct = duration > 0 ? Math.min(100, (currentTime / duration) * 100) : 0;

  const displayCpu = perfData && typeof perfData.cpu === 'number' ? Math.round(perfData.cpu) : "--";
  const displayRam = perfData && perfData.ram && typeof perfData.ram.used === 'number'
    ? parseFloat(perfData.ram.used.toFixed(1))
    : "--";

  return (
    <aside
      id="sidebar-container"
      className="w-64 bg-[var(--bg-secondary)] border-r border-[var(--border-primary)]/50 h-screen font-sans flex flex-col justify-between shrink-0 p-6 transition-colors duration-300"
    >
      <div className="flex flex-col gap-6">
        {/* Brand Header with Logo */}
        <div
          id="brand-header"
          onClick={() => onTabChange("library")}
          className="flex items-center gap-2 mb-2 cursor-pointer hover:opacity-80 transition-opacity select-none"
        >
          <div className="w-8 h-8 shrink-0">
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" className="w-full h-full">
              <defs>
                <linearGradient id="wmGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stopColor="#8a2387" />
                  <stop offset="50%" stopColor="#e94057" />
                  <stop offset="100%" stopColor="#f27121" />
                </linearGradient>
              </defs>
              <path d="M 25 135 C 35 135, 40 65, 50 65 C 60 65, 65 135, 75 135 C 85 135, 90 80, 100 80 C 110 80, 115 135, 125 135 C 135 135, 140 65, 150 65 C 160 65, 165 135, 175 135"
                     fill="none" stroke="url(#wmGrad)" strokeWidth="22" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)] font-display">whisperMe</h1>
            {versionInfo?.has_update && (
              <span className="text-[9px] font-extrabold bg-[var(--accent-red)] text-white px-1.5 py-0.5 rounded-full select-none tracking-normal leading-none animate-pulse">
                NEW
              </span>
            )}
          </div>
        </div>

        {/* Top Divider */}
        <div className="border-t border-[var(--border-primary)]/40 -mt-4" />

        {/* Main Tabs Navigation */}
        <nav id="sidebar-navigation" className="flex flex-col gap-1.5 -mt-2">
          <button
            id="tab-btn-library"
            onClick={() => onTabChange("library")}
            className={`w-full py-2.5 px-3.5 rounded-lg flex items-center gap-3 font-semibold transition-all cursor-pointer border-0 outline-none text-left ${
              currentTab === "library"
                ? "bg-[var(--bg-hover)] text-[var(--text-primary)]"
                : "text-[var(--text-tertiary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] bg-transparent"
            }`}
          >
            <Library size={18} className="text-[var(--accent-red)]" />
            <span className="text-[15px]">{t("媒体库", "Library")}</span>
          </button>

          <button
            id="tab-btn-workstation"
            onClick={() => onTabChange("workstation")}
            className={`w-full py-2.5 px-3.5 rounded-lg flex items-center gap-3 font-semibold transition-all cursor-pointer border-0 outline-none text-left ${
              currentTab === "workstation"
                ? "bg-[var(--bg-hover)] text-[var(--text-primary)]"
                : "text-[var(--text-tertiary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] bg-transparent"
            }`}
          >
            <Sliders size={18} className="text-[var(--accent-red)]" />
            <span className="text-[15px]">{t("工作台", "Workstation")}</span>
          </button>

          <button
            id="tab-btn-settings"
            onClick={() => onTabChange("settings")}
            className={`w-full py-2.5 px-3.5 rounded-lg flex items-center justify-between font-semibold transition-all cursor-pointer border-0 outline-none text-left ${
              currentTab === "settings"
                ? "bg-[var(--bg-hover)] text-[var(--text-primary)]"
                : "text-[var(--text-tertiary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] bg-transparent"
            }`}
          >
            <div className="flex items-center gap-3">
              <Settings size={18} className="text-[var(--accent-red)]" />
              <span className="text-[15px]">{t("系统设置", "Settings")}</span>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {isConfigInvalid && (
                <Bell size={14} className="text-[var(--accent-red)] animate-bell-shake fill-[var(--accent-red)]" />
              )}
              {versionInfo?.has_update && (
                <span className="w-2.5 h-2.5 rounded-full bg-[var(--accent-red)] border border-white animate-pulse" />
              )}
            </div>
          </button>

        </nav>
      </div>

      {/* Footer Mini Player & System Status */}
      <div className="border-t border-[var(--border-primary)]/40 pt-4 flex flex-col gap-3">
        <div id="sidebar-mini-player" className="bg-[var(--bg-card)]/90 border border-[var(--border-primary)]/35 rounded-xl p-2.5 shadow-xs flex flex-col gap-2">
          <div className="flex items-center gap-2 min-w-0">
            {playingTask ? (
              <button
                type="button"
                onClick={() => onOpenPlayingTask?.(playingTask)}
                title={playingTask.title}
                className="flex items-center gap-2 min-w-0 flex-1 bg-transparent border-0 p-0 text-left cursor-pointer"
              >
                <div className="w-8 h-8 rounded-md overflow-hidden shrink-0 bg-[var(--bg-hover)] border border-[var(--border-primary)]/20 flex items-center justify-center">
                  {playingTask.image_url ? (
                    <img src={proxyImage(playingTask.image_url)} alt="" referrerPolicy="no-referrer" className="w-full h-full object-cover" />
                  ) : (
                    <Play size={12} className="text-[var(--accent-red)]" />
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-[11px] font-bold text-[var(--text-primary)] truncate leading-tight">{playingTask.title}</div>
                  <div className="text-[9px] text-[var(--text-muted)] truncate mt-0.5">{formatTime(currentTime)} / {formatTime(duration)}</div>
                </div>
              </button>
            ) : (
              <div className="flex items-center gap-2 min-w-0 flex-1 opacity-60">
                <div className="w-8 h-8 rounded-md shrink-0 bg-[var(--bg-hover)] border border-[var(--border-primary)]/20 flex items-center justify-center">
                  <Play size={12} className="text-[var(--text-muted)]" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-[11px] font-semibold text-[var(--text-muted)] truncate leading-tight">{t("暂无播放", "Nothing playing")}</div>
                  <div className="text-[9px] text-[var(--text-muted)] truncate mt-0.5">00:00 / 00:00</div>
                </div>
              </div>
            )}
            <button
              type="button"
              disabled={!playingTask}
              onClick={onTogglePlay}
              title={isPlaying ? t("暂停", "Pause") : t("播放", "Play")}
              className="w-7 h-7 rounded-full bg-[var(--accent-red)] text-white flex items-center justify-center shrink-0 cursor-pointer border-0 hover:opacity-90 disabled:opacity-35 disabled:cursor-not-allowed"
            >
              {isPlaying ? <Pause size={12} /> : <Play size={12} className="ml-0.5" />}
            </button>
            {playingTask && (
              <button
                type="button"
                onClick={onCloseMiniPlayer}
                title={t("关闭播放器", "Close player")}
                className="w-5 h-5 rounded-full text-[var(--text-muted)] hover:text-[var(--text-primary)] flex items-center justify-center shrink-0 cursor-pointer border-0 bg-transparent p-0"
              >
                <X size={12} />
              </button>
            )}
          </div>
          <div
            onClick={(e) => {
              if (!playingTask || !duration) return;
              const r = e.currentTarget.getBoundingClientRect();
              onSeek?.(((e.clientX - r.left) / r.width) * duration);
            }}
            className={`w-full h-1 bg-[var(--bg-hover)] rounded-full overflow-hidden ${playingTask && duration ? "cursor-pointer" : ""}`}
          >
            <div className="h-full bg-[var(--accent-red)] transition-all duration-100" style={{ width: `${playingTask ? pct : 0}%` }} />
          </div>
        </div>
        {/* Dynamic System Status */}
        <div id="telemetry-info" className="flex flex-col gap-1 bg-[var(--bg-hover)]/40 p-3 rounded-lg border border-[var(--border-primary)]/20">
          <p className="text-[10px] text-[var(--text-muted)] font-bold uppercase tracking-wider flex items-center gap-1.5">
            <Cpu size={12} className="text-[var(--accent-red)]" />
            {t("系统状态", "System Status")}
          </p>
          <p className="text-xs font-mono font-medium text-[var(--text-primary)] mt-0.5">
            CPU: {displayCpu}% | RAM: {displayRam}GB
          </p>
        </div>
      </div>
    </aside>
  );
}

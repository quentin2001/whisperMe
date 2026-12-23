import { useCallback, useEffect, useRef } from "react";
import { Loader2 } from "lucide-react";
import Sidebar from "./components/Sidebar";
import LibraryView from "./views/LibraryView";
import WorkstationView from "./views/WorkstationView";
import PodcastDetailView from "./views/PodcastDetailView";
import SettingsView from "./views/SettingsView";
import DialogRenderer, { alert, confirm } from "./components/Dialog.jsx";
import { API_BASE } from "./constants.js";
import { usePlayerStore } from "./store/playerStore.js";
import { useConfigStore } from "./store/configStore.js";
import { useTaskStore } from "./store/taskStore.js";
import { useUIStore } from "./store/uiStore.js";
import { useTranslation } from "./contexts/I18nContext.jsx";
import { isTaskActive, validatePodcastUrl } from "./utils/validation.js";

const isPlaceholder = (val) => {
  if (!val || typeof val !== "string") return false;
  const c = val.trim().toLowerCase();
  return !c || c.includes("your_api_key") || c.includes("your_base_url") || c.includes("your_model") || c.includes("placeholder");
};

export default function App() {
  const { activeTab, setActiveTab, detailSourceTab, setDetailSourceTab, loading, setLoading, setDetailLoading, uploading, setUploading, isIngestModalOpen, setIsIngestModalOpen, setIsAudioMissing } = useUIStore();
  const { activeTaskId, setActiveTaskId, activeTask, setActiveTask, tasks, setTasks, newUrl, setNewUrl, audioSource, setAudioSource } = useTaskStore();
  const { isPlaying, duration, setCurrentTime, setIsPlaying, setDuration, playbackRate, volume, playingTask, setPlayingTask } = usePlayerStore();
  const versionInfo = useConfigStore((s) => s.versionInfo);
  const setVersionInfo = useConfigStore((s) => s.setVersionInfo);
  const configData = useConfigStore((s) => s.configData);
  const setConfigData = useConfigStore((s) => s.setConfigData);
  const updateConfigData = useConfigStore((s) => s.updateConfigData);
  const promptData = useConfigStore((s) => s.promptData);
  const setPromptData = useConfigStore((s) => s.setPromptData);
  const setPromptSaveStatus = useConfigStore((s) => s.setPromptSaveStatus);
  const setPerfData = useConfigStore((s) => s.setPerfData);
  const setCheckingVersion = useConfigStore((s) => s.setCheckingVersion);
  const setLogs = useConfigStore((s) => s.setLogs);
  const { t } = useTranslation();
  const tRef = useRef(t);
  useEffect(() => { tRef.current = t; }, [t]);

  const fileInputRef = useRef(null);
  const audioPlayerRef = useRef(null);
  const activeTaskRef = useRef(null);
  const tasksRef = useRef([]);
  const playbackPositions = useRef({});
  const pendingPlayRef = useRef(false);

  useEffect(() => { activeTaskRef.current = activeTask; }, [activeTask]);
  useEffect(() => { tasksRef.current = tasks; }, [tasks]);

  const fetchVersion = useCallback(async (force = false) => {
    setCheckingVersion(true);
    try {
      const res = await fetch(`${API_BASE}/api/version/check${force ? "?force=true" : ""}`);
      if (res.ok) {
        const data = await res.json();
        if (data?.current_version) {
          setVersionInfo(data);
          if (force) {
            await alert(
              data.has_update
                ? tRef.current(`发现新版本 v${data.latest_version}！已为您在设置页面顶部载入更新日志。`, `New version v${data.latest_version} found! Changelog has been loaded at the top of Settings.`)
                : tRef.current("当前已是最新版本！", "You are already on the latest version!"),
              { variant: data.has_update ? "info" : "success", confirmText: tRef.current("好的", "OK") }
            );
          }
        }
      }
    } catch {
      if (force) await alert(tRef.current("检测更新失败，请稍后重试（可能触发了 GitHub API 速率限制）。", "Failed to check updates, please try again later."));
    } finally {
      setCheckingVersion(false);
    }
  }, [setCheckingVersion, setVersionInfo]);

  const fetchTasks = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/tasks`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data)) setTasks(data.filter((x) => x?.id));
      }
    } catch { /* ignore */ }
  }, [setTasks]);

  const fetchPerformance = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/performance`);
      if (res.ok) setPerfData(await res.json());
    } catch { /* ignore */ }
  }, [setPerfData]);

  const fetchTaskDetail = useCallback(async (id, isSilent = false) => {
    if (!id) return;
    if (!isSilent) setDetailLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/tasks/${id}`);
      if (res.ok) setActiveTask(await res.json());
    } catch { /* ignore */ } finally {
      if (!isSilent) setDetailLoading(false);
    }
  }, [setActiveTask, setDetailLoading]);

  useEffect(() => {
    fetchTasks();
    fetch(`${API_BASE}/api/config`).then((r) => r.json()).then((d) => d && setConfigData(d)).catch(() => {});
    fetch(`${API_BASE}/api/prompt`).then((r) => (r.ok ? r.json() : null)).then((d) => d && setPromptData(d)).catch(() => {});
    fetchVersion();
    fetchPerformance();
  }, [fetchTasks, fetchVersion, fetchPerformance, setConfigData, setPromptData]);

  useEffect(() => {
    let taskTimer = null;
    const schedule = () => {
      const hasActive = tasksRef.current.some((x) => isTaskActive(x.status));
      taskTimer = setTimeout(async () => {
        if (!document.hidden) await fetchTasks();
        schedule();
      }, hasActive ? 3000 : 15000);
    };
    schedule();
    const perfTimer = setInterval(() => {
      if (!document.hidden && (activeTab === "config" || activeTab === "dashboard")) fetchPerformance();
    }, 5000);
    const onVis = () => { if (!document.hidden) fetchTasks(); };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      clearTimeout(taskTimer);
      clearInterval(perfTimer);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [activeTab, fetchTasks, fetchPerformance]);

  useEffect(() => {
    setIsAudioMissing(false);
    if (!activeTaskId) return void setActiveTask(null);
    fetchTaskDetail(activeTaskId);
    const id = setInterval(() => {
      const cur = activeTaskRef.current;
      if (!document.hidden && cur && (isTaskActive(cur.status) || cur.restoring)) fetchTaskDetail(activeTaskId, true);
    }, 3000);
    return () => clearInterval(id);
  }, [activeTaskId, fetchTaskDetail, setActiveTask, setIsAudioMissing]);

  useEffect(() => {
    if (audioPlayerRef.current) {
      audioPlayerRef.current.volume = typeof volume === "number" ? volume : 1.0;
    }
  }, [volume, playingTask?.id]);

  useEffect(() => {
    if (activeTask?.audio_url && !usePlayerStore.getState().playingTask) {
      setPlayingTask(activeTask);
    }
  }, [activeTask, setPlayingTask]);

  useEffect(() => {
    if (pendingPlayRef.current && playingTask?.audio_url && audioPlayerRef.current) {
      pendingPlayRef.current = false;
      audioPlayerRef.current.volume = typeof volume === "number" ? volume : 1.0;
      audioPlayerRef.current.muted = false;
      audioPlayerRef.current.play().catch((err) => console.warn("Audio playback failed:", err));
    }
  }, [playingTask?.id, playingTask?.audio_url, volume]);

  const getAsrValidationMessage = () => {
    if (!configData) return t("无法读取系统配置数据！", "Failed to load system config!");
    if (configData.asr_mode === "local") {
      if (!configData.local_whisper_model_path || isPlaceholder(configData.local_whisper_model_path)) {
        return t("您启用了本地转录，但未在系统设置中配置正确的本地 Whisper 模型路径！", "Local ASR is active, but the Whisper model path is missing or invalid in settings!");
      }
      return null;
    }
    const p = configData.online_asr_provider || "mimo";
    if (p === "custom") {
      if (!configData.custom_asr_endpoint || isPlaceholder(configData.custom_asr_endpoint)) return t("您启用了自定义在线转录，但未配置自定义接口地址 (Endpoint)！", "Custom ASR is active, but the Endpoint URL is missing in settings!");
    } else if (p === "funasr") {
      if (!configData.online_base_url || isPlaceholder(configData.online_base_url)) return t("您启用了在线 FunASR，但未在设置中配置 API 地址 (Base URL)！", "FunASR is active, but the ASR Base URL is missing in settings!");
    } else {
      if (!configData.online_api_key) return t("您启用了在线转录，但未在设置中配置 ASR API 密钥 (API Key)！", "Online ASR is active, but the ASR API Key is missing in settings!");
      if (isPlaceholder(configData.online_api_key)) return t("当前 ASR API 密钥为系统默认的测试 Key（已被拉黑），请替换为您申请的私有 Key！", "The ASR API Key is the default test key (blocked). Please replace it with your own private API Key!");
      if (!configData.online_base_url || isPlaceholder(configData.online_base_url)) return t("您启用了在线转录，但未在设置中配置 ASR 接口地址 (Base URL)！", "Online ASR is active, but the ASR Base URL is missing in settings!");
      if (!configData.online_model || isPlaceholder(configData.online_model)) return t("您启用了在线转录，但未在设置中配置 ASR 模型名称 (Model ID)！", "Online ASR is active, but the ASR Model ID is missing in settings!");
    }
    return null;
  };

  const getSummaryValidationMessage = () => {
    if (!configData) return t("无法读取系统配置数据！", "Failed to load system config!");
    if (configData.summary_mode === "local") {
      if (!configData.ollama_url || isPlaceholder(configData.ollama_url) || !configData.ollama_model || isPlaceholder(configData.ollama_model)) {
        return t("您启用了本地总结，但设置中 Ollama 服务地址或模型名称未正确配置！", "Local Summary is active, but the Ollama URL or model name is invalid in settings!");
      }
      return null;
    }
    if (!configData.online_summary_api_key) return t("您启用了在线总结，但设置中大模型总结的 API 密钥 (API Key) 未配置！", "Online Summary is active, but the LLM API Key is missing in settings!");
    if (isPlaceholder(configData.online_summary_api_key)) return t("当前大模型总结的 API 密钥为系统默认的测试 Key（已被拉黑），请替换为您申请的私有 Key！", "The LLM API Key is the default test key (blocked). Please replace it with your own private API Key!");
    if (!configData.online_summary_base_url || isPlaceholder(configData.online_summary_base_url)) return t("您启用了在线总结，但设置中大模型总结的接口地址 (Base URL) 未配置！", "Online Summary is active, but the LLM Base URL is missing in settings!");
    if (!configData.online_summary_model || isPlaceholder(configData.online_summary_model)) return t("您启用了在线总结，但设置中大模型总结的模型名称 (Model ID) 未配置！", "Online Summary is active, but the LLM Model ID is missing in settings!");
    return null;
  };

  const handleCreateTask = async (e) => {
    e?.preventDefault?.();
    const err = getAsrValidationMessage();
    if (err) return void await alert(err);
    const urlCheck = validatePodcastUrl(newUrl);
    if (!urlCheck.valid) return void await alert(t("请输入有效的公网 http/https 播客链接。", "Please enter a valid public http/https podcast URL."));
    if (loading) return;
    if (tasks.some((x) => x.url === urlCheck.url) && !await confirm(t("该链接似乎已经存在于播客库中，是否继续添加？", "This link already exists in the library. Continue?"))) return;
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/tasks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: urlCheck.url, asr_mode: configData.asr_mode || "online" }),
      });
      if (res.ok) {
        const result = await res.json();
        setNewUrl("");
        setIsIngestModalOpen(false);
        fetchTasks();
        if (result.warning) await alert(result.warning);
      } else {
        const data = await res.json().catch(() => ({}));
        await alert(data.detail || t("发起任务失败", "Failed to start task"));
      }
    } catch {
      await alert(t("发起任务失败，请检查后端服务是否启动！", "Failed to start task. Please check if the backend service is running!"));
    } finally {
      setLoading(false);
    }
  };

  const handleLocalFileUpload = async (e) => {
    const err = getAsrValidationMessage();
    if (err) {
      await alert(err);
      if (e.target) e.target.value = "";
      return;
    }
    const file = e.target.files?.[0];
    if (!file || uploading) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("asr_mode", configData.asr_mode || "online");
      const res = await fetch(`${API_BASE}/api/upload`, { method: "POST", body: fd });
      if (res.ok) {
        const result = await res.json();
        setIsIngestModalOpen(false);
        fetchTasks();
        await alert(result.warning || t("音频文件导入成功！", "Audio file imported successfully!"), result.warning ? undefined : { variant: "success" });
      } else {
        await alert(t("文件上传失败。", "File upload failed."));
      }
    } catch (ex) {
      await alert(t("上传出错：", "Upload error: ") + ex.message);
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteTask = async (id) => {
    try {
      await fetch(`${API_BASE}/api/tasks/${id}`, { method: "DELETE" });
      fetchTasks();
      if (activeTaskId === id) { setActiveTaskId(null); setActiveTab("dashboard"); }
    } catch {
      await alert(t("删除失败", "Delete failed"));
    }
  };

  const handleSaveConfig = useCallback(async (e, isSilent = false) => {
    e?.preventDefault?.();
    const latestConfig = useConfigStore.getState().configData;
    if (latestConfig.asr_mode === "local" && !latestConfig.local_whisper_model_path?.trim()) {
      if (!isSilent) await alert(tRef.current("本地 ASR 模型文件夹路径不能为空！", "Local ASR model folder path cannot be empty!"));
      return;
    }
    try {
      const res = await fetch(`${API_BASE}/api/config`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(latestConfig) });
      if (res.ok && !isSilent) await alert(tRef.current("配置已成功更新！", "Configuration updated successfully!"), { variant: "success" });
    } catch {
      if (!isSilent) await alert(tRef.current("保存配置失败", "Failed to save configuration"));
    }
  }, []);

  const handleConfigChange = useCallback((k, v) => updateConfigData({ [k]: v }), [updateConfigData]);

  const handleSavePrompt = async () => {
    setPromptSaveStatus("saving");
    try {
      const res = await fetch(`${API_BASE}/api/prompt`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(promptData) });
      setPromptSaveStatus(res.ok ? "saved" : "error");
      if (res.ok) setTimeout(() => setPromptSaveStatus("idle"), 3000);
    } catch {
      setPromptSaveStatus("error");
    }
  };

  const handleResetPrompt = async () => {
    if (!await confirm(t("确定要恢复默认 Prompt 模板吗？这会覆盖您当前的输入。", "Are you sure you want to restore the default Prompt templates? This will overwrite your current configuration."))) return;
    fetch(`${API_BASE}/api/prompt/template/standard`)
      .then((r) => r.json())
      .then((d) => setPromptData({ prompt: d.prompt || "", default_template_id: "standard" }))
      .catch(() => setPromptData({ prompt: "", default_template_id: "standard" }));
  };

  const togglePlay = (fromSidebar = false) => {
    if (!fromSidebar && activeTab === "detail" && activeTask?.audio_url && playingTask?.id !== activeTask.id) {
      audioPlayerRef.current?.pause();
      setIsPlaying(false);
      setCurrentTime(playbackPositions.current[activeTask.id] || 0);
      setDuration(0);
      pendingPlayRef.current = true;
      setPlayingTask(activeTask);
      return;
    }
    if (!audioPlayerRef.current) return;
    if (isPlaying) {
      audioPlayerRef.current.pause();
    } else {
      audioPlayerRef.current.volume = typeof volume === "number" ? volume : 1.0;
      audioPlayerRef.current.muted = false;
      audioPlayerRef.current.play().catch((err) => console.warn("Audio playback failed:", err));
    }
  };

  const handleCloseMiniPlayer = () => {
    audioPlayerRef.current?.pause();
    setIsPlaying(false);
    setPlayingTask(null);
    setCurrentTime(0);
    setDuration(0);
  };

  const handleSeek = (tm) => {
    if (!audioPlayerRef.current || !duration) return;
    const clamped = Math.max(0, Math.min(duration, tm));
    audioPlayerRef.current.currentTime = clamped;
    setCurrentTime(clamped);
    if (playingTask?.id) playbackPositions.current[playingTask.id] = clamped;
  };

  const handleProgressChange = (e) => {
    if (activeTab === "detail" && activeTask && playingTask?.id !== activeTask.id) return;
    handleSeek(parseFloat(e.target.value));
  };

  const openSession = (source) => (task) => { setDetailSourceTab(source); setActiveTaskId(task.id); setActiveTab("detail"); };

  return (
    <div id="application-layout-frame" className="flex h-screen w-screen overflow-hidden bg-[var(--bg-primary)] transition-colors duration-300">
      <Sidebar
        versionInfo={versionInfo}
        isConfigInvalid={(getAsrValidationMessage() || getSummaryValidationMessage()) !== null}
        currentTab={activeTab === "dashboard" ? "library" : activeTab === "workstation" ? "workstation" : activeTab === "detail" ? (detailSourceTab === "workstation" ? "workstation" : "library") : "settings"}
        onTabChange={(tab) => { setActiveTab(tab === "library" ? "dashboard" : tab === "workstation" ? "workstation" : "config"); setActiveTaskId(null); }}
        onNewSessionTrigger={() => setIsIngestModalOpen(true)}
        onTogglePlay={() => togglePlay(true)}
        onSeek={handleSeek}
        onCloseMiniPlayer={handleCloseMiniPlayer}
        onOpenPlayingTask={openSession(activeTab === "workstation" ? "workstation" : "dashboard")}
      />

      <main className="flex-1 flex flex-col overflow-hidden bg-[var(--bg-primary)] transition-colors duration-300" id="primary-content-workspace">
        {activeTab === "detail" && activeTask ? (
          <PodcastDetailView
            audioPlayerRef={audioPlayerRef}
            togglePlay={togglePlay}
            handleProgressChange={handleProgressChange}
            getSummaryValidationMessage={getSummaryValidationMessage}
            onJumpToSettings={() => setActiveTab("config")}
            onRefreshTask={() => fetchTaskDetail(activeTask.id, true)}
            onBack={() => { setActiveTaskId(null); setActiveTab(detailSourceTab === "workstation" ? "workstation" : "dashboard"); }}
          />
        ) : activeTab === "detail" ? (
          <div className="flex-1 flex items-center justify-center bg-[var(--bg-primary)]"><Loader2 className="w-8 h-8 text-[var(--accent-red)] animate-spin" /></div>
        ) : (
          <>
            {activeTab === "dashboard" && <LibraryView tasks={tasks} configData={configData} onJumpToWorkstation={() => setActiveTab("workstation")} onNewSessionTrigger={() => setIsIngestModalOpen(true)} onOpenSession={openSession("dashboard")} onDeleteTask={handleDeleteTask} />}
            {activeTab === "workstation" && <WorkstationView onOpenSession={openSession("workstation")} onDeleteTask={handleDeleteTask} />}
            {activeTab === "config" && <SettingsView handleConfigChange={handleConfigChange} handleSaveConfig={handleSaveConfig} onResetData={async () => { localStorage.removeItem("whisperme_logs"); setLogs([]); setActiveTaskId(null); setActiveTab("dashboard"); }} handleSavePrompt={handleSavePrompt} handleResetPrompt={handleResetPrompt} onCheckVersion={fetchVersion} />}
          </>
        )}
      </main>

      {playingTask?.audio_url && (
        <audio
          key={playingTask.id}
          ref={audioPlayerRef}
          src={`${API_BASE}${playingTask.audio_url}`}
          onPlay={() => setIsPlaying(true)}
          onPause={() => setIsPlaying(false)}
          onTimeUpdate={(e) => { setCurrentTime(e.target.currentTime); playbackPositions.current[playingTask.id] = e.target.currentTime; }}
          onDurationChange={(e) => setDuration(e.target.duration)}
          onLoadedMetadata={(e) => {
            e.target.volume = typeof volume === "number" ? volume : 1.0;
            const p = playbackPositions.current[playingTask.id] || 0;
            if (p > 0) { e.target.currentTime = p; setCurrentTime(p); }
          }}
          onCanPlay={(e) => {
            e.target.playbackRate = playbackRate;
            if (pendingPlayRef.current) {
              pendingPlayRef.current = false;
              e.target.play().catch((err) => console.warn("Audio playback failed:", err));
            }
          }}
          onError={(e) => { console.warn("Audio element error:", e.currentTarget?.error); setIsAudioMissing(true); }}
          className="hidden"
        />
      )}

      {isIngestModalOpen && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center z-[150] p-6 animate-fade-in">
          <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/50 rounded-xl max-w-lg w-full flex flex-col shadow-2xl">
            <div className="p-6 border-b border-[var(--border-primary)]/30 flex justify-between items-center bg-[var(--bg-secondary)]/50 rounded-t-xl">
              <h3 className="text-xl font-bold font-display text-[var(--text-primary)]">{t("新建转录任务", "New Transcription")}</h3>
              <button onClick={() => setIsIngestModalOpen(false)} className="text-[var(--text-muted)] hover:text-[var(--accent-red)] cursor-pointer border-0 bg-transparent text-lg">✕</button>
            </div>
            <div className="p-6 flex flex-col gap-4">
              <p className="text-sm text-[var(--text-muted)]">{t("选择音频来源：粘贴在线链接或上传本地文件。", "Choose audio source: paste a link or upload a local file.")}</p>
              <div className="flex gap-4 items-center">
                <span className="text-xs font-bold uppercase tracking-widest text-[var(--text-tertiary)]">{t("音频来源：", "AUDIO SOURCE:")}</span>
                {[["link", t("在线链接", "LINK")], ["file", t("本地文件", "LOCAL FILE")]].map(([val, lbl]) => (
                  <label key={val} className="flex items-center gap-2 cursor-pointer text-xs font-semibold text-[var(--text-primary)]">
                    <input type="radio" checked={audioSource === val} onChange={() => setAudioSource(val)} className="w-3.5 h-3.5 text-[#f62440] cursor-pointer" /> {lbl}
                  </label>
                ))}
              </div>
              {audioSource === "link" ? (
                <form onSubmit={handleCreateTask} className="flex flex-col gap-4">
                  <input type="text" placeholder={t("粘贴播客 URL...", "Paste podcast URL...")} value={newUrl} onChange={(e) => setNewUrl(e.target.value)} disabled={loading} className="w-full bg-[var(--bg-card)] border border-[var(--border-primary)]/40 focus:border-[var(--accent-red)] rounded-lg px-4 py-3 text-sm text-[var(--text-primary)] outline-none" />
                  <button type="submit" disabled={loading || !newUrl.trim()} className="w-full bg-[var(--accent-red)] hover:bg-[var(--accent-red-dark)] text-white py-3 rounded-lg font-bold disabled:opacity-50 cursor-pointer border-0">{loading ? t("正在初始化...", "INITIATING...") : t("获取音频", "FETCH AUDIO")}</button>
                </form>
              ) : (
                <div className="flex flex-col gap-4">
                  <button onClick={() => fileInputRef.current?.click()} disabled={uploading || loading} className="w-full border-2 border-dashed border-[var(--border-primary)] hover:border-[var(--accent-red)] text-[var(--text-tertiary)] py-8 rounded-xl flex flex-col items-center justify-center gap-2 cursor-pointer bg-transparent">
                    <span className="text-3xl mb-1">☁️</span>
                    <span className="text-xs font-bold">{uploading ? t("正在上传...", "UPLOADING...") : t("浏览本地文件", "BROWSE FILES")}</span>
                  </button>
                  <input type="file" ref={fileInputRef} onChange={handleLocalFileUpload} accept=".mp3,.wav,.m4a,.aac,.flac,.ogg" className="hidden" />
                </div>
              )}
            </div>
          </div>
        </div>
      )}
      <DialogRenderer />
    </div>
  );
}

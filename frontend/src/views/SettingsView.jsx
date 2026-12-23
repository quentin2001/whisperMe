import { useEffect, useRef, useState } from "react";
import { Sliders, Save, Cpu, ChevronDown, GripVertical, RotateCcw, Check, Loader2, Trash2, Globe, RefreshCw, Download, Folder, Sparkles, Plus, X } from "lucide-react";
import { API_BASE } from "../constants.js";
import { useConfigStore } from "../store/configStore.js";
import { useTaskStore } from "../store/taskStore.js";
import { useTranslation } from "../contexts/I18nContext";
import { alert, confirm } from "../components/Dialog.jsx";
import { isTaskActive } from "../utils/validation.js";

const isPlaceholder = (v) => {
  if (!v || typeof v !== "string") return false;
  const c = v.trim().toLowerCase();
  return !c || c.includes("your_api_key") || c.includes("your_base_url") || c.includes("your_model") || c.includes("placeholder");
};

function SettingsDropdown({ value, options, onChange }) {
  const [isOpen, setIsOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) setIsOpen(false); };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);
  const selected = options.find((o) => o.value === value) || options[0];
  return (
    <div className="relative w-full" ref={ref}>
      <button type="button" onClick={() => setIsOpen(!isOpen)} className="w-full bg-[var(--bg-input)]/40 hover:bg-[var(--bg-input)]/80 border border-[var(--border-primary)]/40 rounded-lg p-2.5 text-sm font-semibold text-[var(--text-primary)] flex justify-between items-center text-left cursor-pointer">
        <span>{selected?.label}</span>
        <ChevronDown size={16} className={`text-[var(--text-muted)] transition-transform ${isOpen ? "rotate-180" : ""}`} />
      </button>
      {isOpen && (
        <div className="absolute z-50 w-full mt-1.5 bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-lg shadow-lg max-h-60 overflow-y-auto py-1">
          {options.map((opt) => (
            <button key={opt.value} type="button" onClick={() => { onChange(opt.value); setIsOpen(false); }} className="w-full px-4 py-2 text-sm text-[var(--text-primary)] hover:bg-[var(--bg-hover)] flex items-center justify-between text-left font-semibold cursor-pointer border-0 bg-transparent">
              <span>{opt.label}</span>
              {opt.value === value && <Check size={14} className="text-[var(--accent-red)]" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function SettingsView({ handleConfigChange, handleSaveConfig, handleSavePrompt, handleResetPrompt, onCheckVersion }) {
  const { t } = useTranslation();
  const versionInfo = useConfigStore((s) => s.versionInfo);
  const configData = useConfigStore((s) => s.configData);
  const setPromptData = useConfigStore((s) => s.setPromptData);
  const promptSaveStatus = useConfigStore((s) => s.promptSaveStatus);
  const checkingVersion = useConfigStore((s) => s.checkingVersion);
  const [autoSaveEnabled, setAutoSaveEnabled] = useState(true);
  const [isFlashing, setIsFlashing] = useState(true);
  const [testing, setTesting] = useState({ asr: false, llm: false });
  const [testRes, setTestRes] = useState({ asr: null, llm: null });
  const [templates, setTemplates] = useState([]);
  const [selectedTemplate, setSelectedTemplate] = useState("standard");
  const [loadingTemplate, setLoadingTemplate] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editPrompt, setEditPrompt] = useState("");
  const [isNewTemplate, setIsNewTemplate] = useState(false);
  const [draggingIndex, setDraggingIndex] = useState(null);
  const [dragOffset, setDragOffset] = useState(0);
  const [showSaveAsModal, setShowSaveAsModal] = useState(false);
  const [saveAsName, setSaveAsName] = useState("");
  const [saveAsDesc, setSaveAsDesc] = useState("");
  const [infoModal, setInfoModal] = useState({ isOpen: false, type: "" });
  const [upgrading, setUpgrading] = useState(false);
  const [upgradeStatus, setUpgradeStatus] = useState("");

  useEffect(() => {
    const id = setTimeout(() => setIsFlashing(false), 3000);
    return () => clearTimeout(id);
  }, []);

  useEffect(() => {
    if (!autoSaveEnabled || !configData) return;
    const id = setTimeout(() => handleSaveConfig?.(null, true), 1000);
    return () => clearTimeout(id);
  }, [configData, autoSaveEnabled, handleSaveConfig]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await fetch(`${API_BASE}/api/prompt/templates`).then((r) => r.json());
        if (!active || !data || typeof data !== "object") return;
        const list = Object.entries(data).map(([id, info]) => ({ id, ...info }));
        setTemplates(list);
        const def = list.find((x) => x.is_default) || list.find((x) => x.id === "standard");
        const targetId = def?.id || "standard";
        setSelectedTemplate(targetId);
        if (def) { setEditName(def.name || ""); setEditDesc(def.description || ""); }
        const pData = await fetch(`${API_BASE}/api/prompt/template/${targetId}`).then((r) => r.json());
        if (active && pData.prompt) { setPromptData({ prompt: pData.prompt }); setEditPrompt(pData.prompt); }
      } catch { /* ignore */ }
    })();
    return () => { active = false; };
  }, [setPromptData]);

  const refreshTemplates = async (selectId = null) => {
    try {
      const data = await fetch(`${API_BASE}/api/prompt/templates`).then((r) => r.json());
      if (!data || typeof data !== "object") return;
      const list = Object.entries(data).map(([id, info]) => ({ id, ...info }));
      setTemplates(list);
      const saved = selectId && list.find((x) => x.id === selectId);
      if (saved) {
        setSelectedTemplate(selectId); setEditName(saved.name || ""); setEditDesc(saved.description || ""); setIsNewTemplate(false);
        const pJson = await fetch(`${API_BASE}/api/prompt/template/${selectId}`).then((r) => r.json());
        if (pJson.prompt !== undefined) setEditPrompt(pJson.prompt);
      }
    } catch { /* ignore */ }
  };

  const handleTemplateSelect = (id) => {
    if (!id) return;
    setSelectedTemplate(id); setIsNewTemplate(false);
    const tpl = templates.find((x) => x.id === id);
    if (tpl) { setEditName(tpl.name || ""); setEditDesc(tpl.description || ""); }
    setLoadingTemplate(true);
    fetch(`${API_BASE}/api/prompt/template/${id}`)
      .then((r) => r.json())
      .then((d) => { if (d.prompt !== undefined) setEditPrompt(d.prompt); })
      .catch(() => {})
      .finally(() => setLoadingTemplate(false));
  };

  const saveTemplate = async (payload, closeSaveAs = false) => {
    const res = await fetch(`${API_BASE}/api/prompt/template`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const data = await res.json();
    if (res.ok && data.status === "ok") {
      if (closeSaveAs) { setShowSaveAsModal(false); setSaveAsName(""); setSaveAsDesc(""); }
      alert(t("模板保存成功！", "Template saved successfully!"), { variant: "success" });
      await refreshTemplates(data.id);
    } else {
      alert(data.detail || t("保存模板失败", "Failed to save template"), { variant: "warning" });
    }
  };

  const handleDeleteCustomTemplate = async () => {
    if (isNewTemplate) return handleTemplateSelect("standard");
    const tpl = templates.find((x) => x.id === selectedTemplate);
    if (!tpl || tpl.is_builtin) return;
    if (await confirm(t(`确定要删除自定义模板“${tpl.name}”吗？`, `Delete custom template "${tpl.name}"?`))) {
      const res = await fetch(`${API_BASE}/api/prompt/template/${selectedTemplate}`, { method: "DELETE" });
      if (res.ok) await refreshTemplates("standard");
      else alert(t("删除模板失败", "Failed to delete template"), { variant: "warning" });
    }
  };

  const startDrag = (e, index) => {
    e.preventDefault();
    setDraggingIndex(index); setDragOffset(0);
    const itemHeight = e.currentTarget.parentElement ? e.currentTarget.parentElement.offsetHeight + 6 : 56;
    const startY = e.clientY;
    let hoverIdx = index;
    const onMove = (mv) => {
      const dy = mv.clientY - startY;
      setDragOffset(dy);
      hoverIdx = Math.max(0, Math.min(index + Math.round(dy / itemHeight), templates.length - 1));
    };
    const onUp = async () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      setDraggingIndex(null); setDragOffset(0);
      if (hoverIdx === index) return;
      const updated = [...templates];
      const [item] = updated.splice(index, 1);
      updated.splice(hoverIdx, 0, item);
      setTemplates(updated);
      try {
        const res = await fetch(`${API_BASE}/api/prompt/templates/reorder`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ order: updated.map((x) => x.id) }) });
        if (!res.ok) refreshTemplates(selectedTemplate);
      } catch { refreshTemplates(selectedTemplate); }
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const testConnection = async (type) => {
    const isAsr = type === "asr";
    setTesting((p) => ({ ...p, [type]: true }));
    setTestRes((p) => ({ ...p, [type]: null }));
    try {
      let endpoint = `${API_BASE}/api/config/test/${type}`;
      let payload;
      if (isAsr && configData.asr_mode === "local") {
        endpoint = `${API_BASE}/api/config/test/local_asr`;
        payload = { model_path: configData.local_whisper_model_path || "" };
      } else if (!isAsr && configData.summary_mode === "local") {
        payload = { api_key: "", base_url: configData.ollama_url || "", model: configData.ollama_model || "" };
        if (!payload.base_url) throw new Error("Base URL is empty");
      } else {
        payload = {
          api_key: (isAsr ? configData.online_api_key : configData.online_summary_api_key) || "",
          base_url: (isAsr ? configData.online_base_url : configData.online_summary_base_url) || "",
          model: (isAsr ? configData.online_model : configData.online_summary_model) || "",
        };
        if (!payload.base_url) throw new Error("Base URL is empty");
      }
      const data = await fetch(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }).then((r) => r.json());
      setTestRes((p) => ({ ...p, [type]: { ok: Boolean(data.success), msg: data.message || (data.success ? t("测试成功", "Success") : t("测试失败", "Failed")) } }));
    } catch (e) {
      setTestRes((p) => ({ ...p, [type]: { ok: false, msg: e.message || "Network Error" } }));
    } finally {
      setTesting((p) => ({ ...p, [type]: false }));
      setTimeout(() => setTestRes((p) => ({ ...p, [type]: null })), 5000);
    }
  };

  const handleSystemUpgrade = async () => {
    if (upgrading) return;
    const active = (useTaskStore.getState().tasks || []).filter((x) => isTaskActive(x.status));
    if (active.length) return void await alert(t(`当前有 ${active.length} 个任务正在处理中，请等待完成后再升级！`, `${active.length} active tasks in progress. Please wait before upgrading!`));
    if (!await confirm(t("您确定要执行一键升级吗？升级完成后服务会自动关闭并重启。", "Perform one-click upgrade now? The server will restart automatically."))) return;
    setUpgrading(true);
    setUpgradeStatus(t("正在升级中，这可能需要几十秒，请勿关闭本窗口...", "Upgrading in progress... Please wait."));
    try {
      const data = await fetch(`${API_BASE}/api/system/upgrade`, { method: "POST" }).then((r) => r.json());
      setUpgradeStatus(data.status === "ok" ? t("升级成功！服务正在自动重启...", "Upgrade successful! Restarting...") : (data.message || t("升级失败", "Upgrade failed")));
      if (data.status === "ok") setTimeout(() => window.location.reload(), 6000);
      else setTimeout(() => setUpgrading(false), 3000);
    } catch {
      setUpgradeStatus(t("升级服务连接中断或正在重启中...", "Connection lost or restarting..."));
      setTimeout(() => window.location.reload(), 5000);
    }
  };

  const hl = (v) => (isFlashing && (!v || !String(v).trim() || isPlaceholder(v)) ? "highlight-flash" : "");
  const getAgentPrompt = () => {
    if (infoModal.type === "asr") {
      const p = configData.local_whisper_model_path || "E:/Projects/whisperMe/models/funasr";
      const full = p.includes(":") || p.startsWith("/") ? p : `E:/Projects/whisperMe/${p}`;
      return `Configure local ASR (FunASR/faster-whisper) at ${full} and update data/config.json ("asr_mode": "local").`;
    }
    return `Configure local LLM (${configData.ollama_model || "qwen2.5:7b-instruct"}) at ${configData.ollama_url || "http://localhost:11434"} and update data/config.json ("summary_mode": "local").`;
  };

  const inputCls = "w-full bg-[var(--bg-card)] border border-[var(--border-primary)]/40 rounded-lg p-2.5 text-sm font-mono text-[var(--text-primary)] outline-none";
  const selectedTplObj = templates.find((x) => x.id === selectedTemplate);

  return (
    <div id="settings-view-section" className="flex-1 overflow-y-auto w-full">
      <div className="max-w-[1280px] mx-auto p-10 font-sans w-full">
        <div className="mb-10">
          <h2 className="text-4xl font-extrabold tracking-tight text-[var(--text-primary)] font-display">{t("系统设置", "System Settings")}</h2>
          <p className="text-sm text-[var(--text-muted)] mt-1 font-medium">{t("配置模型参数、算力分配、提醒规则与系统首选项。", "Configure model parameters, hardware usage, notification alerts, and system preferences.")}</p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          <div className="lg:col-span-2 flex flex-col gap-6">
            {/* ASR Engine */}
            <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-6 shadow-xs">
              <div className="flex items-center justify-between border-b border-[var(--border-primary)]/30 pb-3 mb-5">
                <div className="flex items-center gap-2"><Cpu size={18} className="text-[var(--accent-red)]" /><h3 className="text-lg font-bold text-[var(--text-primary)]">{t("ASR 引擎设置", "ASR Engine Settings")}</h3></div>
                <div className="flex items-center gap-2">
                  {testRes.asr && <span className={`text-xs font-bold px-2 py-1 rounded ${testRes.asr.ok ? "bg-green-500/10 text-green-500" : "bg-red-500/10 text-red-500"}`}>{testRes.asr.msg}</span>}
                  <button type="button" onClick={() => testConnection("asr")} disabled={testing.asr} className="flex items-center gap-1.5 text-xs font-bold px-3 py-1.5 rounded-lg border border-[var(--border-primary)]/40 bg-[var(--bg-secondary)]/50 text-[var(--text-primary)] cursor-pointer">
                    {testing.asr ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}{t("测试连接", "Test")}
                  </button>
                </div>
              </div>
              <div className="flex flex-col gap-4">
                <div>
                  <label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1.5 block">{t("转录引擎模式", "Transcription Mode")}</label>
                  <SettingsDropdown value={configData.asr_mode || "local"} onChange={(v) => handleConfigChange("asr_mode", v)} options={[{ value: "local", label: t("本地 Whisper / FunASR", "Local Whisper / FunASR") }, { value: "online", label: t("在线云端 API", "Online Cloud API") }]} />
                </div>
                {configData.asr_mode !== "online" ? (
                  <div>
                    <div className="flex items-center gap-1.5 mb-1.5">
                      <label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">{t("本地 ASR 模型文件夹路径", "Local ASR Model Directory")}</label>
                      <button type="button" onClick={() => setInfoModal({ isOpen: true, type: "asr" })} title={t("获取配置 AI Agent 提示词", "Get AI Agent setup prompt")} className="text-[var(--text-muted)] hover:text-[var(--accent-red)] cursor-pointer border-0 bg-transparent p-0.5"><Sparkles size={14} /></button>
                    </div>
                    <div className="flex gap-2">
                      <input type="text" value={configData.local_whisper_model_path || ""} onChange={(e) => handleConfigChange("local_whisper_model_path", e.target.value)} placeholder="models/funasr" className={`${inputCls} ${hl(configData.local_whisper_model_path)}`} />
                      <button type="button" onClick={async () => { const d = await fetch(`${API_BASE}/api/system/select-directory`, { method: "POST" }).then((r) => r.json()).catch(() => ({})); if (d.directory) handleConfigChange("local_whisper_model_path", d.directory); }} className="px-3 py-2 bg-[var(--bg-hover)] border border-[var(--border-primary)]/40 rounded-lg text-xs font-bold text-[var(--text-primary)] cursor-pointer flex items-center gap-1 shrink-0"><Folder size={14} />{t("选择", "Browse")}</button>
                    </div>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div><label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1 block">Base URL</label><input type="text" value={configData.online_base_url || ""} onChange={(e) => handleConfigChange("online_base_url", e.target.value)} placeholder="https://api.openai.com/v1" className={`${inputCls} ${hl(configData.online_base_url)}`} /></div>
                    <div><label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1 block">Model ID</label><input type="text" value={configData.online_model || ""} onChange={(e) => handleConfigChange("online_model", e.target.value)} placeholder="whisper-1" className={`${inputCls} ${hl(configData.online_model)}`} /></div>
                    <div className="md:col-span-2"><label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1 block">API Key</label><input type="password" value={configData.online_api_key || ""} onChange={(e) => handleConfigChange("online_api_key", e.target.value)} placeholder="sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxx" className={`${inputCls} ${hl(configData.online_api_key)}`} /></div>
                  </div>
                )}
              </div>
            </div>

            {/* LLM Summary */}
            <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-6 shadow-xs">
              <div className="flex items-center justify-between border-b border-[var(--border-primary)]/30 pb-3 mb-5">
                <div className="flex items-center gap-2"><Sliders size={18} className="text-[var(--accent-red)]" /><h3 className="text-lg font-bold text-[var(--text-primary)]">{t("LLM 总结大模型配置", "LLM Summary Settings")}</h3></div>
                <div className="flex items-center gap-2">
                  {testRes.llm && <span className={`text-xs font-bold px-2 py-1 rounded ${testRes.llm.ok ? "bg-green-500/10 text-green-500" : "bg-red-500/10 text-red-500"}`}>{testRes.llm.msg}</span>}
                  <button type="button" onClick={() => testConnection("llm")} disabled={testing.llm} className="flex items-center gap-1.5 text-xs font-bold px-3 py-1.5 rounded-lg border border-[var(--border-primary)]/40 bg-[var(--bg-secondary)]/50 text-[var(--text-primary)] cursor-pointer">
                    {testing.llm ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}{t("测试连接", "Test")}
                  </button>
                </div>
              </div>
              <div className="flex flex-col gap-4">
                <div>
                  <label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1.5 block">{t("总结引擎模式", "Summary Mode")}</label>
                  <SettingsDropdown value={configData.summary_mode || "local"} onChange={(v) => handleConfigChange("summary_mode", v)} options={[{ value: "local", label: t("本地 Ollama / LMStudio", "Local Ollama / LMStudio") }, { value: "online", label: t("在线大模型 API", "Online LLM API") }]} />
                </div>
                {configData.summary_mode !== "online" ? (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <div className="flex items-center gap-1.5 mb-1">
                        <label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">Ollama URL</label>
                        <button type="button" onClick={() => setInfoModal({ isOpen: true, type: "llm" })} title={t("获取配置 AI Agent 提示词", "Get AI Agent setup prompt")} className="text-[var(--text-muted)] hover:text-[var(--accent-red)] cursor-pointer border-0 bg-transparent p-0.5"><Sparkles size={14} /></button>
                      </div>
                      <input type="text" value={configData.ollama_url || ""} onChange={(e) => handleConfigChange("ollama_url", e.target.value)} placeholder="http://localhost:11434" className={`${inputCls} ${hl(configData.ollama_url)}`} />
                    </div>
                    <div>
                      <label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1 block">Ollama Model</label>
                      <input type="text" value={configData.ollama_model || ""} onChange={(e) => handleConfigChange("ollama_model", e.target.value)} placeholder="qwen2.5:7b-instruct" className={`${inputCls} ${hl(configData.ollama_model)}`} />
                    </div>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div><label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1 block">Base URL</label><input type="text" value={configData.online_summary_base_url || ""} onChange={(e) => handleConfigChange("online_summary_base_url", e.target.value)} placeholder="https://api.openai.com/v1" className={`${inputCls} ${hl(configData.online_summary_base_url)}`} /></div>
                    <div><label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1 block">Model ID</label><input type="text" value={configData.online_summary_model || ""} onChange={(e) => handleConfigChange("online_summary_model", e.target.value)} placeholder="gpt-4o-mini" className={`${inputCls} ${hl(configData.online_summary_model)}`} /></div>
                    <div className="md:col-span-2"><label className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-1 block">API Key</label><input type="password" value={configData.online_summary_api_key || ""} onChange={(e) => handleConfigChange("online_summary_api_key", e.target.value)} placeholder="sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxx" className={`${inputCls} ${hl(configData.online_summary_api_key)}`} /></div>
                  </div>
                )}
              </div>
            </div>

            {/* Prompt Template Manager */}
            <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-6 shadow-xs">
              <div className="flex items-center justify-between border-b border-[var(--border-primary)]/30 pb-3 mb-5">
                <h3 className="text-lg font-bold text-[var(--text-primary)]">{t("AI 总结 Prompt 模板管理", "AI Summary Prompt Templates")}</h3>
                <button type="button" onClick={() => { setIsNewTemplate(true); setSelectedTemplate(""); setEditName(""); setEditDesc(""); setEditPrompt(""); }} title={t("新建模板", "New Template")} className="flex items-center gap-1 text-xs font-bold px-3 py-1.5 rounded-lg bg-[var(--accent-red)] text-white border-0 cursor-pointer"><Plus size={14} />{t("新建", "New")}</button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
                <div className="flex flex-col gap-1.5">
                  {templates.map((tpl, idx) => (
                    <div key={tpl.id} style={draggingIndex === idx ? { transform: `translateY(${dragOffset}px)`, zIndex: 20 } : {}} className={`flex items-center gap-2 p-2.5 rounded-lg border cursor-pointer ${selectedTemplate === tpl.id && !isNewTemplate ? "border-[var(--accent-red)] bg-[var(--accent-red-light)]/10" : "border-[var(--border-primary)]/30 bg-[var(--bg-secondary)]/30"}`}>
                      <span onMouseDown={(e) => startDrag(e, idx)} title={t("拖拽排序", "Drag to reorder")} className="cursor-grab text-[var(--text-muted)]"><GripVertical size={14} /></span>
                      <button type="button" onClick={() => handleTemplateSelect(tpl.id)} className="flex-1 text-left bg-transparent border-0 cursor-pointer p-0 text-xs font-bold text-[var(--text-primary)] truncate">{tpl.name}</button>
                    </div>
                  ))}
                </div>
                <div className="md:col-span-2 flex flex-col gap-3">
                  <input type="text" value={editName} onChange={(e) => setEditName(e.target.value)} placeholder={t("请输入模板名称", "Enter template name")} className={inputCls} />
                  <input type="text" value={editDesc} onChange={(e) => setEditDesc(e.target.value)} placeholder={t("请输入模板描述", "Enter template description")} className={inputCls} />
                  <textarea rows={7} value={loadingTemplate ? "Loading..." : editPrompt} onChange={(e) => setEditPrompt(e.target.value)} placeholder={t("Prompt 内容...", "Prompt content...")} className={`${inputCls} resize-y`} />
                  <div className="flex flex-wrap gap-2">
                    <button type="button" onClick={() => editName.trim() ? saveTemplate({ id: isNewTemplate ? "" : selectedTemplate, name: editName, description: editDesc, prompt: editPrompt }) : alert(t("请输入模板名称", "Please enter template name"))} className="px-3 py-1.5 bg-[var(--accent-red)] text-white text-xs font-bold rounded-lg border-0 cursor-pointer flex items-center gap-1"><Save size={13} />{t("保存模板", "Save")}</button>
                    {(!selectedTplObj?.is_builtin || isNewTemplate) && <button type="button" onClick={handleDeleteCustomTemplate} className="px-3 py-1.5 bg-red-500/10 text-red-500 text-xs font-bold rounded-lg border-0 cursor-pointer flex items-center gap-1"><Trash2 size={13} />{t("删除", "Delete")}</button>}
                    <button type="button" onClick={() => setShowSaveAsModal(true)} className="px-3 py-1.5 bg-[var(--bg-hover)] text-[var(--text-primary)] text-xs font-bold rounded-lg border-0 cursor-pointer">{t("另存为", "Save As")}</button>
                    <button type="button" onClick={() => { setPromptData({ prompt: editPrompt, default_template_id: selectedTemplate }); setTimeout(() => { handleSavePrompt?.(); setTimeout(() => refreshTemplates(selectedTemplate), 300); }, 50); }} className="px-3 py-1.5 bg-[var(--bg-hover)] text-[var(--text-primary)] text-xs font-bold rounded-lg border-0 cursor-pointer">{promptSaveStatus === "saving" ? t("应用中...", "Applying...") : t("设为默认", "Set Default")}</button>
                    <button type="button" onClick={async () => { await handleResetPrompt?.(); refreshTemplates("standard"); }} className="px-3 py-1.5 bg-transparent text-[var(--text-muted)] text-xs font-bold rounded-lg border border-[var(--border-primary)]/40 cursor-pointer flex items-center gap-1"><RotateCcw size={12} />{t("重置", "Reset")}</button>
                  </div>
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-4">
              <button type="button" onClick={handleSaveConfig} className="px-5 py-2.5 bg-[var(--accent-red)] text-white text-xs font-bold rounded-lg border-0 cursor-pointer flex items-center gap-2"><Save size={14} />{t("立即保存所有配置", "Save All Settings")}</button>
              <label className="flex items-center gap-2 text-xs font-semibold text-[var(--text-secondary)] cursor-pointer">
                <button type="button" role="switch" aria-checked={autoSaveEnabled} onClick={() => setAutoSaveEnabled(!autoSaveEnabled)} className={`w-9 h-5 rounded-full transition-colors border-0 cursor-pointer ${autoSaveEnabled ? "bg-[var(--accent-red)]" : "bg-gray-400"}`} />
                {t("自动保存", "Auto-save")}
              </label>
            </div>
          </div>

          {/* Right Column */}
          <div className="flex flex-col gap-6">
            <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-5 shadow-xs">
              <h3 className="font-bold text-sm text-[var(--text-primary)] mb-3 flex items-center gap-2"><Globe size={16} className="text-[var(--accent-red)]" />{t("系统语言设置", "System Language Preference")}</h3>
              <SettingsDropdown value={configData.language || "zh"} onChange={(v) => handleConfigChange("language", v)} options={[{ value: "zh", label: "简体中文" }, { value: "en", label: "English" }]} />
            </div>

            <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-5 shadow-xs flex flex-col gap-3">
              <h3 className="text-lg font-bold text-[var(--text-primary)]">{t("通知设置", "Notifications")}</h3>
              <label className="flex items-center justify-between text-xs font-semibold text-[var(--text-primary)] cursor-pointer">
                <span>{t("桌面通知", "Desktop Notifications")}</span>
                <input type="checkbox" checked={configData.enable_win_notification !== false} onChange={(e) => handleConfigChange("enable_win_notification", e.target.checked)} className="w-4 h-4 accent-[var(--accent-red)]" />
              </label>
              <h4 className="font-bold text-xs text-[var(--text-muted)] uppercase mt-1">{t("邮件提醒", "Email Alerts")}</h4>
              {[
                ["smtp_server", "SMTP Server", "smtp.qq.com", "text"],
                ["smtp_port", "SMTP Port", "465", "number"],
                ["smtp_username", "SMTP Username", "user@qq.com", "text"],
                ["smtp_password", "SMTP Password", "••••••", "password"],
                ["smtp_sender", "Sender", "user@qq.com", "text"],
                ["notification_email", "Recipient Email", "target@example.com", "text"],
              ].map(([k, lbl, ph, tp]) => (
                <input key={k} type={tp} value={configData[k] ?? ""} onChange={(e) => handleConfigChange(k, tp === "number" ? Number(e.target.value) : e.target.value)} placeholder={`${lbl} (${ph})`} className={inputCls} />
              ))}
            </div>

            <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-5 shadow-xs">
              <h3 className="font-bold text-sm text-[var(--text-primary)] mb-2">{t("自动清理音频", "Audio Auto-Cleanup")}</h3>
              <label className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)] cursor-pointer">
                <span>{t("启用自动清理", "Enable Auto-Cleanup")}</span>
                <input type="checkbox" checked={Boolean(configData.enable_auto_cleanup)} onChange={(e) => handleConfigChange("enable_auto_cleanup", e.target.checked)} className="w-4 h-4 accent-[var(--accent-red)]" />
              </label>
            </div>

            <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/45 rounded-xl p-5 shadow-xs flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <h4 className="font-bold text-sm text-[var(--text-primary)] font-display">{t("软件版本与更新", "Software Version")}</h4>
                <a href="https://github.com/quentin2001/whisperMe" target="_blank" rel="noopener noreferrer" title={t("访问 GitHub 仓库", "Visit GitHub Repository")} className="text-xs font-bold text-[var(--accent-red)]">GitHub ↗</a>
              </div>
              <div className="text-xs text-[var(--text-muted)] font-mono">v{versionInfo?.current_version || "1.0.3"}</div>
              <div className="flex gap-2">
                {versionInfo?.has_update && <button type="button" onClick={handleSystemUpgrade} className="flex-1 py-2 bg-[var(--accent-red)] text-white text-xs font-bold rounded-lg border-0 cursor-pointer flex items-center justify-center gap-1"><Download size={13} />{t("一键升级", "Upgrade")}</button>}
                <button type="button" onClick={(e) => { e.preventDefault(); onCheckVersion?.(true); }} disabled={checkingVersion} className="flex-1 py-2 bg-[var(--bg-hover)] text-[var(--text-primary)] text-xs font-bold rounded-lg border-0 cursor-pointer">{checkingVersion ? t("检查中...", "Checking...") : t("检查更新", "Check Updates")}</button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {showSaveAsModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-[150] p-6">
          <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/50 rounded-xl max-w-md w-full p-6 flex flex-col gap-4">
            <div className="flex justify-between items-center"><h3 className="text-base font-bold text-[var(--text-primary)]">{t("另存为新模板", "Save as New Template")}</h3><button onClick={() => setShowSaveAsModal(false)} className="bg-transparent border-0 cursor-pointer text-[var(--text-muted)]"><X size={16} /></button></div>
            <input type="text" value={saveAsName} onChange={(e) => setSaveAsName(e.target.value)} placeholder={t("请输入模板名称", "Enter template name")} className={inputCls} />
            <input type="text" value={saveAsDesc} onChange={(e) => setSaveAsDesc(e.target.value)} placeholder={t("请输入模板描述", "Enter template description")} className={inputCls} />
            <div className="flex justify-end gap-2">
              <button onClick={() => setShowSaveAsModal(false)} className="px-4 py-2 bg-[var(--bg-hover)] text-xs font-bold rounded-lg border-0 cursor-pointer">{t("取消", "Cancel")}</button>
              <button onClick={() => saveAsName.trim() ? saveTemplate({ id: "", name: saveAsName, description: saveAsDesc, prompt: editPrompt }, true) : alert(t("请输入模板名称", "Please enter template name"))} className="px-4 py-2 bg-[var(--accent-red)] text-white text-xs font-bold rounded-lg border-0 cursor-pointer">{t("保存", "Save")}</button>
            </div>
          </div>
        </div>
      )}

      {infoModal.isOpen && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-[150] p-6">
          <div className="bg-[var(--bg-card)] border border-[var(--border-primary)]/50 rounded-xl max-w-xl w-full p-6 flex flex-col gap-4">
            <div className="flex justify-between items-center">
              <h3 className="text-base font-bold text-[var(--text-primary)]">{infoModal.type === "asr" ? t("配置本地 ASR 的 AI Agent 提示词", "AI Agent Setup Prompt for Local ASR") : t("配置本地 LLM 的 AI Agent 提示词", "AI Agent Setup Prompt for Local LLM")}</h3>
              <button onClick={() => setInfoModal({ isOpen: false, type: "" })} className="bg-transparent border-0 cursor-pointer text-[var(--text-muted)]"><X size={16} /></button>
            </div>
            <pre className="p-4 rounded-lg bg-[var(--bg-secondary)] text-xs font-mono text-[var(--text-primary)] whitespace-pre-wrap">{getAgentPrompt()}</pre>
            <div className="flex justify-end gap-2">
              <button onClick={() => navigator.clipboard?.writeText(getAgentPrompt())} className="px-4 py-2 bg-[var(--bg-hover)] text-xs font-bold rounded-lg border-0 cursor-pointer">{t("复制提示词", "Copy Prompt")}</button>
              <button onClick={() => setInfoModal({ isOpen: false, type: "" })} className="px-4 py-2 bg-[var(--accent-red)] text-white text-xs font-bold rounded-lg border-0 cursor-pointer">{t("关闭", "Close")}</button>
            </div>
          </div>
        </div>
      )}

      {upgrading && (
        <div className="fixed inset-0 bg-black/75 flex flex-col items-center justify-center z-[200] p-6 text-center">
          <Loader2 className="w-10 h-10 text-[var(--accent-red)] animate-spin mb-4" />
          <h3 className="text-lg font-bold text-white font-display">{upgradeStatus}</h3>
        </div>
      )}
    </div>
  );
}

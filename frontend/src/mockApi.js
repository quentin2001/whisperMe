const isDemoMode =
  window.location.hostname.endsWith(".github.io") ||
  window.location.search.includes("demo=true") ||
  import.meta.env.VITE_DEMO === "true" ||
  import.meta.env.VITE_DEMO_MODE === "true";

if (isDemoMode) {
  let tasks = null;
  let loadPromise = null;
  const originalFetch = window.fetch;

  const ensureTasks = async () => {
    if (tasks) return tasks;
    if (!loadPromise) {
      loadPromise = originalFetch("./mockData.json")
        .then((r) => (r.ok ? r.json() : { MOCK_TASKS: [] }))
        .then((data) => {
          tasks = [...(data.MOCK_TASKS || data || [])];
          return tasks;
        })
        .catch(() => (tasks = []));
    }
    return loadPromise;
  };

  let globalConfig = {
    local_whisper_model_path: "",
    hf_token: "hf_mock_token_for_demonstration_purposes_only",
    ollama_url: "http://localhost:11434",
    ollama_model: "qwen2.5:7b-instruct",
    asr_mode: "online",
    online_asr_provider: "mimo",
    online_api_key: "mock_api_key",
    online_base_url: "",
    online_model: "",
    summary_mode: "online",
    online_summary_api_key: "mock_summary_key",
    online_summary_base_url: "",
    online_summary_model: "gpt-4o",
    language: "en",
    enable_auto_cleanup: false,
    max_concurrent_tasks: 2,
  };

  let globalPrompt = { prompt: "你是一个专业的播客内容精炼助手。请根据提供的转录文本进行精炼总结并提取结构化大纲..." };
  const templates = [
    { id: "standard", name: "标准总结", description: "提取核心观点、主题时间线和关键结论" },
    { id: "concise", name: "极简概括", description: "一句话总结与核心要点列表" },
    { id: "deep", name: "深度研讨", description: "包含背景分析、逻辑链条与核心金句提取" },
  ];

  const jsonResponse = (data, status = 200) =>
    Promise.resolve(new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } }));

  window.fetch = async function (url, options = {}) {
    const urlStr = typeof url === "string" ? url : url.url;
    const method = options.method ? options.method.toUpperCase() : "GET";
    if (!urlStr.includes("/api/")) return originalFetch.apply(this, arguments);

    if (urlStr.includes("/api/version/check")) {
      return jsonResponse({ current_version: "1.0.3", latest_version: "1.0.3", has_update: false, release_url: "https://github.com/quentin2001/whisperMe/releases", release_notes: "当前已是最新版本！" });
    }
    if (urlStr.includes("/api/config")) {
      if (method === "POST") globalConfig = { ...globalConfig, ...JSON.parse(options.body || "{}") };
      return jsonResponse(globalConfig);
    }
    if (urlStr.includes("/api/settings/hf-token-status")) return jsonResponse({ valid: true, error: null });
    if (urlStr.includes("/api/prompt/templates")) return jsonResponse(templates);
    if (urlStr.includes("/api/prompt/template/")) {
      const t = templates.find((item) => item.id === urlStr.split("/").pop()) || templates[0];
      return jsonResponse({ id: t.id, content: `${t.name} 的演示提示词模板：\n\n{{PODCAST_DATA}}` });
    }
    if (urlStr.includes("/api/prompt")) {
      if (method === "POST") globalPrompt = { ...globalPrompt, ...JSON.parse(options.body || "{}") };
      return jsonResponse(globalPrompt);
    }

    const list = await ensureTasks();
    if (urlStr.includes("/api/performance")) {
      const cpuVal = +(15 + Math.random() * 20).toFixed(1);
      const ramPct = +(42 + Math.random() * 3).toFixed(1);
      const gpuPct = +(10 + Math.random() * 15).toFixed(1);
      return jsonResponse({
        cpu: cpuVal,
        ram: { total: 16.0, used: +(16.0 * (ramPct / 100)).toFixed(2), percent: ramPct },
        vram: { has_gpu: true, gpu_name: "NVIDIA GeForce RTX 3070", total: 8.0, used: +(2.1 + Math.random() * 0.5).toFixed(2), percent: gpuPct, temperature: 55 + Math.floor(Math.random() * 5) },
        disk: { total: 512.0, used: 245.0, percent: 47.8 },
        queue: { size: list.filter((t) => ["pending", "downloading", "transcribing", "diarizing", "summarizing"].includes(t.status)).length },
        llm_status: "online",
      });
    }
    if (urlStr.includes("/api/tasks/speakers/list")) {
      return jsonResponse({
        speakers: [
          { name: "SPEAKER_00", sample_count: 45, last_seen_at: "2026-07-07 12:00:00" },
          { name: "SPEAKER_01", sample_count: 32, last_seen_at: "2026-07-07 12:00:00" },
        ],
      });
    }
    if (urlStr.endsWith("/api/tasks") && method === "GET") {
      return jsonResponse(list.map(({ id, url: u, title, podcast_name, status, progress, created_at, image_url, audio_url }) => ({ id, url: u, title, podcast_name, status, progress, created_at, image_url, audio_url })));
    }
    if ((urlStr.endsWith("/api/tasks") || urlStr.endsWith("/api/upload")) && method === "POST") {
      let title = "演示音频转录分析", podcast_name = "本地导入", targetUrl = "";
      if (urlStr.endsWith("/api/upload") && options.body instanceof FormData) {
        const f = options.body.get("file");
        if (f?.name) title = f.name.replace(/\.[^.]+$/, "");
      } else if (!urlStr.endsWith("/api/upload")) {
        targetUrl = JSON.parse(options.body || "{}").url || "";
        const host = targetUrl.replace(/^https?:\/\//, "").split("/")[0] || "演示任务";
        title = `演示播客：关于 ${host} 的内容分析`;
        podcast_name = "静态演示频道";
      }
      const taskId = `demo-task-${Date.now()}`;
      list.unshift({
        id: taskId, url: targetUrl, asr_mode: "online", summary_mode: "online", title, podcast_name,
        status: "pending", progress: 0, created_at: new Date().toISOString().replace("T", " ").slice(0, 19),
        image_url: "https://images.unsplash.com/photo-1590602847861-f357a9332bbc?w=300",
        audio_url: "https://www.w3schools.com/html/horse.mp3", transcript: "", summary: "", paragraphs: [], cards: [], qa_history: [],
      });
      const timer = setInterval(() => {
        const t = list.find((x) => x.id === taskId);
        if (!t) return clearInterval(timer);
        if (t.status === "pending") { t.status = "downloading"; t.progress = 20; }
        else if (t.status === "downloading") { t.status = "transcribing"; t.progress = 40; }
        else if (t.status === "transcribing" && t.progress < 80) t.progress += 15;
        else if (t.status === "transcribing") { t.status = "summarizing"; t.progress = 90; }
        else if (t.status === "summarizing") {
          t.status = "completed"; t.progress = 100;
          t.transcript = "这是模拟转录出来的文本内容。";
          t.summary = "### 核心摘要\n这是一篇模拟的总结文档。";
          t.paragraphs = [
            { id: "dp1", start_time: 0, end_time: 4.5, speaker: "SPEAKER_00", content: "欢迎来到静态演示环境！" },
            { id: "dp2", start_time: 4.6, end_time: 12, speaker: "SPEAKER_01", content: "您刚刚成功模拟了一个音频转录任务的完整流程。" },
          ];
          clearInterval(timer);
        }
      }, 2000);
      return jsonResponse({ task_id: taskId, status: "pending", is_duplicate: false });
    }

    const detail = urlStr.match(/\/api\/tasks\/([a-zA-Z0-9-]+)$/);
    if (detail && method === "GET") {
      const t = list.find((x) => x.id === detail[1]);
      return t ? jsonResponse(t) : jsonResponse({ detail: "Not Found" }, 404);
    }
    if (detail && method === "DELETE") {
      tasks = list.filter((x) => x.id !== detail[1]);
      return jsonResponse({ success: true, message: "Task deleted" });
    }
    const retry = urlStr.match(/\/api\/tasks\/([a-zA-Z0-9-]+)\/retry$/);
    if (retry && method === "POST") {
      const t = list.find((x) => x.id === retry[1]);
      if (!t) return jsonResponse({ detail: "Not Found" }, 404);
      t.status = "pending"; t.progress = 0;
      return jsonResponse({ success: true, message: "Task reset for retry" });
    }
    const qa = urlStr.match(/\/api\/tasks\/([a-zA-Z0-9-]+)\/qa$/);
    if (qa && method === "GET") {
      const t = list.find((x) => x.id === qa[1]);
      return jsonResponse({ history: t?.qa_history || [] });
    }
    if (qa && method === "POST") {
      const t = list.find((x) => x.id === qa[1]);
      if (!t) return jsonResponse({ detail: "Not Found" }, 404);
      const question = JSON.parse(options.body || "{}").question || "";
      const q = question.toLowerCase();
      let answer = "在静态演示版中，这里将模拟大模型分析播客后的问答回答。";
      if (q.includes("放松") || q.includes("疲惫") || q.includes("用脑")) {
        answer = "推荐恢复方式：1. 认知切换；2. 注意力重新分配；3. 思维切换。";
      } else if (q.includes("agent") || q.includes("范式") || q.includes("训练")) {
        answer = "访谈核心：后训练对齐 (RLHF)、算力调度平权、以及从 GUI 到 LUI 的范式转移。";
      }
      t.qa_history = [...(t.qa_history || []), { role: "user", content: question }, { role: "assistant", content: answer }];
      return jsonResponse({ answer, history: t.qa_history });
    }
    return jsonResponse({ message: "Mock API endpoint hit" });
  };
}

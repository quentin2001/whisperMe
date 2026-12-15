#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""whisperMe CLI - 零依赖命令行桥接器"""
import argparse, json, os, signal, socket, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
CONFIG_FILE = ROOT_DIR / "data" / "config.json"
PID_FILE = ROOT_DIR / ".whisperMe.pid"
LOG_FILE = ROOT_DIR / "logs" / "whisperMe.log"
API_PORT = int(os.environ.get("WHISPERME_PORT", 9101))
API_HOST = os.environ.get("WHISPERME_HOST", f"http://127.0.0.1:{API_PORT}")
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)


def out(data, as_json=False, code=0):
    if as_json:
        print(json.dumps(data, ensure_ascii=False))
    elif isinstance(data, dict):
        for k, v in data.items():
            print(f"{k}: {v}")
    else:
        print("\n".join(map(str, data)) if isinstance(data, list) else data)
    sys.exit(code)


def req(method, ep, payload=None):
    r = urllib.request.Request(f"{API_HOST}{ep}", method=method, headers={"Content-Type": "application/json"})
    data = json.dumps(payload).encode("utf-8") if payload else None
    try:
        with urllib.request.urlopen(r, data=data, timeout=10) as resp:
            body = resp.read().decode("utf-8")
            if not body:
                return {"status": "success"}
            try:
                return json.loads(body)
            except json.JSONDecodeError:
                return {"content": body}
    except urllib.error.HTTPError as e:
        eb = e.read().decode("utf-8")
        try:
            msg = json.loads(eb).get("detail", eb)
        except json.JSONDecodeError:
            msg = eb
        return {"error": f"HTTP {e.code}: {msg}"}
    except Exception as e:
        return {"error": f"连接服务失败: {getattr(e, 'reason', e)}"}


def is_running():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", API_PORT)) == 0


def load_cfg():
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    except Exception:
        return {}


def cmd_config(args):
    cfg = load_cfg()
    if args.sub == "show":
        safe = {k: (f"{v[:3]}***{v[-3:]}" if k in ("hf_token", "online_api_key", "online_summary_api_key", "mimo_api_key", "smtp_password") and isinstance(v, str) and len(v) > 6 else v) for k, v in cfg.items()}
        out(cfg if args.json else safe, args.json)
    if args.sub == "get":
        out({args.key: cfg[args.key]}, args.json) if args.key in cfg else out({"error": f"未找到配置项: {args.key}"}, args.json, 1)
    if args.sub == "set":
        for kv in args.key_values:
            if "=" not in kv:
                out({"error": f"格式错误: {kv}"}, args.json, 1)
            k, v = kv.split("=", 1)
            cfg[k] = (v.lower() == "true") if v.lower() in ("true", "false") else (int(v) if v.isdigit() else v)
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        out({"status": "success", "message": f"已更新 {len(args.key_values)} 个配置项"}, args.json)
    req_m, opt_m = [], []
    if cfg.get("asr_mode") == "online":
        if cfg.get("online_asr_provider") == "mimo" and not cfg.get("mimo_api_key"):
            req_m.append("mimo_api_key")
        elif cfg.get("online_asr_provider") != "mimo" and not cfg.get("online_api_key"):
            req_m.append("online_api_key")
    if cfg.get("summary_mode") == "online" and not cfg.get("online_summary_api_key"):
        req_m.append("online_summary_api_key")
    if not cfg.get("hf_token"):
        opt_m.append("hf_token")
    out({"ready": not req_m, "missing_required": req_m, "missing_optional": opt_m}, args.json, 3 if req_m else 0)


def cmd_server(args):
    running = is_running()
    if args.sub == "status":
        out({"status": "running" if running else "stopped", "port": API_PORT, "pid": PID_FILE.read_text().strip() if PID_FILE.exists() else None}, args.json)
    if args.sub == "start":
        if running:
            out({"status": "already_running", "message": "服务已在运行中"}, args.json)
        py = next((str(p) for p in (ROOT_DIR / "venv/Scripts/python.exe", ROOT_DIR / "venv/bin/python") if p.exists()), sys.executable)
        cmd = [py, str(SCRIPT_DIR / "launcher.py")]
        subprocess.Popen(cmd, creationflags=0x08000000) if sys.platform == "win32" else subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(15):
            time.sleep(1)
            if is_running():
                out({"status": "started", "message": f"服务已在后台启动 (端口: {API_PORT})"}, args.json)
        out({"status": "error", "message": "服务启动超时"}, args.json, 1)
    if args.sub == "stop":
        if running and "error" not in req("POST", "/api/shutdown"):
            time.sleep(2)
        if PID_FILE.exists():
            try:
                pid = int(PID_FILE.read_text().strip())
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True) if sys.platform == "win32" else os.kill(pid, signal.SIGTERM)
                PID_FILE.unlink(missing_ok=True)
            except Exception:
                pass
        out({"status": "stopped", "message": "服务已停止"}, args.json)
    if not LOG_FILE.exists():
        out({"error": "日志文件不存在"}, args.json, 1)
    content = LOG_FILE.read_text(encoding="utf-8").splitlines(True)[-args.tail:]
    out({"logs": content} if args.json else "".join(content), args.json)


def cmd_task(args):
    if args.sub == "create":
        res = req("POST", "/api/tasks", {"url": args.url, **({"asr_mode": args.asr} if args.asr else {})})
        out(res, args.json, 2 if "error" in res else 0)
    if args.sub == "list":
        res = req("GET", "/api/tasks")
        if (isinstance(res, dict) and "error" in res) or args.json:
            out(res, args.json, 2 if isinstance(res, dict) and "error" in res else 0)
        for t in (res if isinstance(res, list) else res.get("tasks", [])):
            print(f"{t.get('id',''):<38} | {t.get('status',''):<12} | {t.get('progress',0):>3}% | {t.get('title','')[:30]}")
        sys.exit(0)
    if args.sub == "status":
        res = req("GET", f"/api/tasks/{args.id}")
        if args.json or "error" in res:
            out(res, args.json, 2 if "error" in res else 0)
        out(f"ID: {res.get('id')}\n标题: {res.get('title')}\n状态: {res.get('status')} ({res.get('progress')}%)\n时长: {res.get('duration') or res.get('duration_str') or ''}", False)
    res = req("GET", f"/api/tasks/{args.id}/transcript?format={args.format}")
    out(res, args.json, 2 if "error" in res else 0) if ("error" in res or args.json) else out(res.get("content", ""), False)


def cmd_health(args):
    perf = req("GET", "/api/performance")
    if "error" in perf:
        out({"status": "unreachable", "error": perf["error"]}, args.json, 2)
    cpu, ram = perf.get("cpu", {}), perf.get("ram", {})
    out({"status": "healthy", "cpu_percent": cpu.get("percent") if isinstance(cpu, dict) else perf.get("cpu_percent"), "ram_used_gb": (ram.get("used") or ram.get("used_gb")) if isinstance(ram, dict) else perf.get("ram_used_gb"), "gpu": perf.get("vram") or perf.get("gpu"), "dependencies": req("GET", "/api/dependencies")}, args.json)


def main():
    p = argparse.ArgumentParser(description="whisperMe Agent CLI")
    p.add_argument("--json", action="store_true")
    sp = p.add_subparsers(dest="cmd", required=True)
    sc = sp.add_parser("config").add_subparsers(dest="sub", required=True)
    sc.add_parser("show"); sc.add_parser("check"); sc.add_parser("get").add_argument("key"); sc.add_parser("set").add_argument("key_values", nargs="+")
    ss = sp.add_parser("server").add_subparsers(dest="sub", required=True)
    for x in ("start", "stop", "status"): ss.add_parser(x)
    ss.add_parser("logs").add_argument("--tail", type=int, default=50)
    st = sp.add_parser("task").add_subparsers(dest="sub", required=True)
    ptc = st.add_parser("create"); ptc.add_argument("url"); ptc.add_argument("--asr", choices=["online", "local"])
    st.add_parser("list"); st.add_parser("status").add_argument("id")
    pte = st.add_parser("export"); pte.add_argument("id"); pte.add_argument("--format", choices=["text", "srt", "vtt", "json", "markdown"], default="markdown")
    spp = sp.add_parser("prompt").add_subparsers(dest="sub", required=True); spp.add_parser("show"); spp.add_parser("set").add_argument("content")
    pa = sp.add_parser("ask"); pa.add_argument("id"); pa.add_argument("question")
    sp.add_parser("health"); sp.add_parser("version")

    args = p.parse_args([a for a in sys.argv[1:] if a != "--json"])
    if "--json" in sys.argv: args.json = True
    if args.cmd == "config": cmd_config(args)
    elif args.cmd == "server": cmd_server(args)
    elif args.cmd == "task": cmd_task(args)
    elif args.cmd == "health": cmd_health(args)
    elif args.cmd == "ask":
        res = req("POST", f"/api/tasks/{args.id}/qa", {"question": args.question})
        out(res, args.json, 2 if "error" in res else 0) if ("error" in res or args.json) else out(f"Q: {args.question}\nA: {res.get('answer')}", False)
    elif args.cmd == "prompt":
        res = req("GET", "/api/prompt") if args.sub == "show" else req("POST", "/api/prompt", {"prompt": args.content})
        out(res, args.json, 2 if "error" in res else 0) if ("error" in res or args.json) else out(res.get("prompt", "提示词已更新"), False)
    else:
        vf = ROOT_DIR / "VERSION"
        out({"version": vf.read_text().strip() if vf.exists() else "unknown"}, args.json)


if __name__ == "__main__":
    main()

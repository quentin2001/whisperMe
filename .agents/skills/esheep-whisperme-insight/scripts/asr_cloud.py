#!/usr/bin/env python3
"""Standalone cloud ASR CLI delegating to backend app.core.asr_providers."""
import argparse
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "backend"))


def log_progress(msg: str):
    sys.stderr.write(f"[INFO] {msg}\n")
    sys.stderr.flush()


def log_error(msg: str):
    sys.stderr.write(f"[ERROR] {msg}\n")
    sys.stderr.flush()


def probe_local():
    endpoints = [
        ("FunASR", "http://localhost:10095/"),
        ("whisperMe", "http://localhost:9101/api/system/health"),
        ("Ollama", "http://localhost:11434/"),
        ("LM Studio", "http://localhost:1234/v1/models"),
    ]
    log_progress("Probing local endpoints...")
    found = False
    for name, url in endpoints:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=2) as resp:
                log_progress(f"✅ Found local service: {name} at {url} (Status: {resp.status})")
                found = True
        except Exception:
            pass
    if not found:
        log_progress("❌ No common local services detected.")
    sys.exit(0)


def main():
    p = argparse.ArgumentParser(description="Cloud ASR CLI with single-pass ffmpeg chunking.")
    p.add_argument("media", nargs="?")
    p.add_argument("--provider", choices=["mimo", "openai", "custom"])
    p.add_argument("--api-key", default="")
    p.add_argument("--base-url", default="")
    p.add_argument("--model", default="")
    p.add_argument("--chunk-duration", type=int, default=120)
    p.add_argument("--custom-endpoint", default="")
    p.add_argument("--custom-method", default="POST")
    p.add_argument("--custom-headers", default="")
    p.add_argument("--custom-body-template", default="")
    p.add_argument("--custom-response-jsonpath", default="")
    p.add_argument("--probe-local", action="store_true")
    args = p.parse_args()

    if args.probe_local:
        probe_local()
    if not args.media:
        p.print_help()
        sys.exit(1)
    if not args.provider:
        log_error("--provider is required when not probing")
        sys.exit(1)

    from app.core.asr_providers import CustomHTTPProvider, MimoASRProvider, OpenAIWhisperProvider, run_chunked_asr

    media_path, is_temp = args.media, False
    if media_path.startswith(("http://", "https://")):
        fd, media_path = tempfile.mkstemp(suffix=".tmp")
        os.close(fd)
        log_progress(f"Downloading media from {args.media}...")
        urllib.request.urlretrieve(args.media, media_path)
        is_temp = True

    try:
        if args.provider == "mimo":
            provider = MimoASRProvider({"mimo_api_key": args.api_key, "mimo_base_url": args.base_url or "https://api.xiaomimimo.com/v1", "mimo_model": args.model or "mimo-v2-omni"})
        elif args.provider == "openai":
            provider = OpenAIWhisperProvider({"online_api_key": args.api_key, "online_base_url": args.base_url or "https://api.openai.com/v1", "online_model": args.model or "whisper-1"})
        else:
            provider = CustomHTTPProvider({
                "custom_asr_url": args.custom_endpoint,
                "custom_asr_method": args.custom_method,
                "custom_asr_headers": args.custom_headers,
                "custom_asr_body_template": args.custom_body_template,
                "custom_asr_jsonpath": args.custom_response_jsonpath,
                "custom_asr_api_key": args.api_key,
            })

        segments = run_chunked_asr(media_path, provider, chunk_duration=max(10, args.chunk_duration))
        for seg in segments:
            sys.stdout.write(json.dumps({"start": seg.get("start", 0.0), "end": seg.get("end", 0.0), "text": seg.get("text", "")}, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except Exception as e:
        log_error(f"ASR failed: {e}")
        sys.exit(1)
    finally:
        if is_temp and os.path.exists(media_path):
            os.remove(media_path)


if __name__ == "__main__":
    main()

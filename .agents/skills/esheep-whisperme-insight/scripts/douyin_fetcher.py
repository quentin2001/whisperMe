#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""douyin_fetcher.py - 抖音音视频流直连提取与解析工具"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.strategies.douyin_strategy import DouyinStrategy


def fetch_douyin(url_or_text: str, output_path: str = None, metadata_only: bool = False, as_json: bool = False):
    strategy = DouyinStrategy()
    t0 = time.time()
    if not strategy.can_handle(url_or_text):
        try:
            strategy._resolve_aweme_id(url_or_text)
        except Exception:
            sys.exit(f"❌ 错误: 无法识别的抖音链接或文本: {url_or_text}")

    metadata = strategy.parse_metadata(url_or_text)
    print(f"⚡ 解析成功 ({time.time() - t0:.2f}s) | {metadata.get('title')} | {metadata.get('podcast_name')} | {metadata.get('duration')}")
    if metadata_only:
        if as_json:
            print("\n--- JSON METADATA ---\n" + json.dumps(metadata, ensure_ascii=False, indent=2))
        return metadata

    aweme_id = metadata.get("aweme_id", "douyin_audio")
    if not output_path:
        (PROJECT_ROOT / "downloads").mkdir(parents=True, exist_ok=True)
        output_path = str(PROJECT_ROOT / "downloads" / f"douyin_{aweme_id}.mp3")
    else:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    updated = strategy.download_audio(url_or_text, output_path, progress_callback=lambda p: (sys.stdout.write(f"\r   进度: [{int(p):3d}%]"), sys.stdout.flush()))
    size_mb = os.path.getsize(output_path) / (1024 * 1024) if os.path.exists(output_path) else 0
    print(f"\n✅ 完成: {output_path} ({size_mb:.2f} MB, 总耗时 {time.time() - t0:.2f}s)")
    if as_json:
        print("\n--- JSON METADATA ---\n" + json.dumps(updated, ensure_ascii=False, indent=2))
    return updated


def main():
    p = argparse.ArgumentParser(description="抖音原生音视频流直下与元数据解析工具")
    p.add_argument("url", nargs="?", default="")
    p.add_argument("--url", "-u", dest="opt_url", default="")
    p.add_argument("--output", "-o", default=None)
    p.add_argument("--metadata-only", "-m", action="store_true")
    p.add_argument("--json", "-j", action="store_true")
    args = p.parse_args()
    target = args.url or args.opt_url
    if not target:
        p.print_help()
        sys.exit(1)
    fetch_douyin(target, output_path=args.output, metadata_only=args.metadata_only, as_json=args.json)


if __name__ == "__main__":
    main()

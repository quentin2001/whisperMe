import json
import os
import re
import subprocess
from bs4 import BeautifulSoup
from app.core.network import (
    CURL_CMD,
    DEFAULT_HEADERS,
    clean_html_to_text,
    download_file_with_fallback,
    find_nested_key,
    resolve_host_via_doh,
    resolve_redirects_via_doh,
    safe_httpx_request,
)
from app.core.strategies.base import DownloaderStrategy


def extract_xiaoyuzhou_comments(data):
    comments, seen = [], set()

    def dfs(obj):
        if isinstance(obj, dict):
            if "text" in obj and ("author" in obj or "user" in obj):
                author = obj.get("author", {}).get("nickname", "听友") if isinstance(obj.get("author"), dict) else "听友"
                text = obj.get("text", "")
                if text and (author, text) not in seen:
                    seen.add((author, text))
                    comments.append({"author": author, "content": text, "likes": obj.get("likeCount", 0)})
            for k, v in obj.items():
                if k != "replyToComment":
                    dfs(v)
        elif isinstance(obj, list):
            for item in obj:
                dfs(item)

    dfs(data)
    comments.sort(key=lambda x: x.get("likes", 0), reverse=True)
    return comments


def _fetch_html(url: str) -> str:
    try:
        r = safe_httpx_request("GET", url, headers=DEFAULT_HEADERS, follow_redirects=True, timeout=15.0)
        if r.status_code == 200 and r.text:
            return r.text
    except Exception:
        pass
    for use_doh in (False, True):
        try:
            env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy")} if use_doh else None
            cmd = [CURL_CMD, "-k", "-L", "-s"] + (["--noproxy", "*"] if use_doh else [])
            if use_doh and (ip := resolve_host_via_doh("www.xiaoyuzhoufm.com")):
                cmd.extend(["--resolve", f"www.xiaoyuzhoufm.com:443:{ip}"])
            res = subprocess.run([*cmd, url], capture_output=True, text=True, encoding="utf-8", env=env, timeout=15)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout
        except Exception:
            pass
    raise Exception("所有网页抓取策略均失败，无法获取小宇宙页面内容")


class XiaoyuzhouStrategy(DownloaderStrategy):
    def can_handle(self, url: str) -> bool:
        return "xiaoyuzhoufm.com" in url

    def parse_metadata(self, url: str) -> dict:
        if "/podcast/" in url:
            eps = list(dict.fromkeys(re.findall(r"/episode/([a-zA-Z0-9]+)", _fetch_html(url))))
            if not eps:
                raise Exception("未能在播客节目主页中找到任何单集链接")
            url = f"https://www.xiaoyuzhoufm.com/episode/{eps[0]}"

        soup = BeautifulSoup(_fetch_html(url), "html.parser")
        tag = soup.find("script", id="__NEXT_DATA__")
        if not tag:
            raise Exception("无法在页面中找到 __NEXT_DATA__ 数据标签")
        data = json.loads(tag.string)
        ep = find_nested_key(data, "episode") or {}
        pod = ep.get("podcast") if isinstance(ep.get("podcast"), dict) else (find_nested_key(data, "podcast") or {})

        audio_url = ep.get("audioUrl") or (ep.get("enclosure") or {}).get("url") or ((ep.get("media") or {}).get("source") or {}).get("url")
        if not audio_url:
            enc = find_nested_key(data, "enclosure")
            audio_url = find_nested_key(data, "audioUrl") or (enc.get("url") if isinstance(enc, dict) else None)
        if not audio_url:
            raise Exception("解析失败，未能在网页中找到音频下载直链")

        img = ep.get("image") or pod.get("image") or {}
        image_url = (img.get("picUrl") if isinstance(img, dict) else "") or find_nested_key(data, "picUrl") or ""
        shownotes = ep.get("shownotes") or ep.get("description") or find_nested_key(data, "shownotes") or find_nested_key(data, "description") or ""
        return {
            "title": ep.get("title") or find_nested_key(data, "title") or "未命名播客",
            "podcast_name": pod.get("title", "未知播客") if isinstance(pod, dict) else "未知播客",
            "audio_url": audio_url,
            "shownotes": clean_html_to_text(shownotes) if shownotes else "",
            "like_count": ep.get("clapCount") or ep.get("likeCount") or find_nested_key(data, "clapCount") or find_nested_key(data, "likeCount") or 0,
            "comment_count": ep.get("commentCount") or find_nested_key(data, "commentCount") or 0,
            "comments": extract_xiaoyuzhou_comments(data),
            "pub_date": ep.get("pubDate") or find_nested_key(data, "pubDate") or "",
            "image_url": image_url,
            "source": "xiaoyuzhou",
        }

    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        metadata = self.parse_metadata(url)
        if os.path.exists(local_path) and os.path.getsize(local_path) > 1024 * 1024:
            if progress_callback:
                progress_callback(100.0)
            return metadata
        final_url = metadata["audio_url"]
        try:
            final_url = resolve_redirects_via_doh(final_url)
        except Exception:
            pass
        download_file_with_fallback(final_url, local_path, headers=DEFAULT_HEADERS, progress_callback=progress_callback)
        if progress_callback:
            progress_callback(100.0)
        return metadata

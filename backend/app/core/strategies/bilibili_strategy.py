import json
import os
import re
import subprocess
from app.config import FFMPEG_PATH
from app.core.network import download_file_with_fallback, safe_httpx_request
from app.core.strategies.base import DownloaderStrategy

_DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
_MOBILE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"


def _extract_mp3(temp_mp4: str, local_path: str):
    for bin_path in (FFMPEG_PATH, "ffmpeg"):
        res = subprocess.run([bin_path, "-y", "-i", temp_mp4, "-vn", "-acodec", "libmp3lame", "-ab", "128k", local_path], capture_output=True)
        if res.returncode == 0:
            return
    raise Exception(f"FFmpeg 提取音频失败: {res.stderr.decode('utf-8', errors='ignore')}")


class BilibiliStrategy(DownloaderStrategy):
    def can_handle(self, url: str) -> bool:
        return "bilibili.com" in url or "b23.tv" in url

    def _resolve_bvid(self, url: str) -> str:
        real_url = url
        if "b23.tv" in url:
            try:
                real_url = str(safe_httpx_request("HEAD", url, follow_redirects=True, timeout=5.0).url)
            except Exception:
                pass
        if m := re.search(r"(BV[a-zA-Z0-9]+)", real_url):
            return m.group(1)
        raise Exception("未能在链接中解析出 Bilibili BV 号")

    def _fetch_video_info_api(self, bvid: str) -> dict | None:
        try:
            r = safe_httpx_request("GET", f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", headers={"User-Agent": _DESKTOP_UA, "Referer": "https://www.bilibili.com/"}, timeout=10.0)
            res = r.json() if r.status_code == 200 else {}
            if res.get("code") != 0:
                return None
            d = res.get("data", {})
            return {"title": d.get("title", "未知 Bilibili 视频"), "desc": d.get("desc", ""), "uploader": d.get("owner", {}).get("name", "B站UP主"), "pic": d.get("pic", ""), "aid": d.get("aid"), "cid": d.get("cid"), "like_count": d.get("stat", {}).get("like", 0), "comment_count": d.get("stat", {}).get("reply", 0)}
        except Exception:
            return None

    def _fetch_hot_comments(self, aid) -> list:
        if not aid:
            return []
        try:
            r = safe_httpx_request("GET", f"https://api.bilibili.com/x/v2/reply/main?type=1&oid={aid}&mode=3&ps=20", headers={"User-Agent": _DESKTOP_UA, "Referer": "https://www.bilibili.com/"}, timeout=10.0)
            res = r.json() if r.status_code == 200 else {}
            if res.get("code") != 0:
                return []
            comments = [{"author": x.get("member", {}).get("uname", "匿名用户"), "content": x.get("content", {}).get("message", ""), "likes": x.get("like", 0)} for x in (res.get("data", {}).get("replies") or [])]
            comments.sort(key=lambda x: x["likes"], reverse=True)
            return comments[:30]
        except Exception:
            return []

    def _fetch_metadata_mobile_fallback(self, bvid: str) -> dict:
        r = safe_httpx_request("GET", f"https://m.bilibili.com/video/{bvid}", headers={"User-Agent": _MOBILE_UA, "Referer": "https://m.bilibili.com/"}, timeout=15.0)
        if r.status_code != 200:
            raise Exception(f"请求 Bilibili 移动端网页失败: HTTP {r.status_code}")
        m = re.search(r"window\.__INITIAL_STATE__\s*=\s*({.*?});", r.text)
        if not m:
            raise Exception("未能从 Bilibili 移动端网页中解析 window.__INITIAL_STATE__")
        v = json.loads(m.group(1)).get("video", {}).get("viewInfo", {})
        return {"title": v.get("title", "未知 Bilibili 视频"), "desc": v.get("desc", ""), "uploader": v.get("owner", {}).get("name", "B站UP主"), "pic": v.get("pic", ""), "aid": v.get("aid"), "cid": v.get("cid"), "like_count": v.get("stat", {}).get("like", 0), "comment_count": v.get("stat", {}).get("reply", 0)}

    def parse_metadata(self, url: str) -> dict:
        bvid = self._resolve_bvid(url)
        info = self._fetch_video_info_api(bvid) or self._fetch_metadata_mobile_fallback(bvid)
        return {"title": info["title"], "podcast_name": info["uploader"], "audio_url": url, "shownotes": info["desc"], "like_count": info.get("like_count", 0), "comment_count": info.get("comment_count", 0), "comments": self._fetch_hot_comments(info.get("aid")), "image_url": info.get("pic", ""), "source": "bilibili_private"}

    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        if os.path.exists(local_path) and os.path.getsize(local_path) > 1024 * 1024:
            if progress_callback:
                progress_callback(100.0)
            return self.parse_metadata(url)
        bvid = self._resolve_bvid(url)
        info = self._fetch_video_info_api(bvid) or self._fetch_metadata_mobile_fallback(bvid)
        aid, cid = info.get("aid"), info.get("cid")
        if not aid or not cid:
            raise Exception("解析 Bilibili 视频 aid 或 cid 失败")

        hdrs = {"User-Agent": _MOBILE_UA, "Referer": f"https://www.bilibili.com/video/{bvid}/"}
        r_api = safe_httpx_request("GET", f"https://api.bilibili.com/x/player/playurl?avid={aid}&cid={cid}&qn=16&type=&otype=json&platform=html5&high_quality=1", headers=hdrs, timeout=10.0)
        api_data = r_api.json() if r_api.status_code == 200 else {}
        durl = api_data.get("data", {}).get("durl", [])
        if api_data.get("code") != 0 or not durl:
            raise Exception(f"Playurl API 错误: {api_data.get('message', r_api.status_code)}")

        temp_mp4 = local_path.replace(".mp3", ".mp4")
        if not temp_mp4.endswith(".mp4"):
            temp_mp4 += ".mp4"
        try:
            download_file_with_fallback(durl[0]["url"], temp_mp4, headers=hdrs, progress_callback=(lambda p: progress_callback(p * 0.9)) if progress_callback else None)
            _extract_mp3(temp_mp4, local_path)
        finally:
            if os.path.exists(temp_mp4):
                try:
                    os.remove(temp_mp4)
                except OSError:
                    pass
        if progress_callback:
            progress_callback(100.0)
        return {"title": info["title"], "podcast_name": info["uploader"], "audio_url": url, "shownotes": info["desc"], "like_count": info.get("like_count", 0), "comment_count": info.get("comment_count", 0), "comments": self._fetch_hot_comments(aid), "image_url": info.get("pic", ""), "source": "bilibili_private"}

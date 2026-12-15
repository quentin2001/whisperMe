import os
import re
import subprocess
from app.config import FFMPEG_PATH
from app.core.network import download_file_with_fallback, safe_httpx_request
from app.core.strategies.base import DownloaderStrategy


class DouyinStrategy(DownloaderStrategy):
    APP_USER_AGENT = "com.ss.android.ugc.aweme/160101 (Linux; U; Android 10; zh_CN; Pixel 3; Build/QQ3A.200805.001; Cronet/TTNetVersion:073b64ab 2021-03-24 QuicVersion:47946d2a 2020-10-14)"
    MOBILE_USER_AGENT = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"
    DESKTOP_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    def can_handle(self, url: str) -> bool:
        return "douyin.com" in url or "iesdouyin.com" in url

    def _resolve_aweme_id(self, url: str) -> str:
        pat = r"(?:/video/|/note/|/share/video/|modal_id=|item_ids?=)(\d+)"
        if m := re.search(pat, url):
            return m.group(1)
        if sm := re.search(r"https?://v\.douyin\.com/[a-zA-Z0-9\-_]+/?", url):
            try:
                resp = safe_httpx_request("GET", sm.group(0), headers={"User-Agent": self.MOBILE_USER_AGENT, "Referer": "https://www.douyin.com/"}, follow_redirects=True, timeout=10.0)
                if rm := re.search(pat, str(resp.url)):
                    return rm.group(1)
            except Exception:
                pass
        if gm := re.search(r"\b(\d{15,21})\b", url):
            return gm.group(1)
        raise Exception("未能从链接中解析出抖音视频 ID")

    def _fetch_aweme_detail(self, aweme_id: str) -> dict:
        hdrs = {"User-Agent": self.APP_USER_AGENT, "Referer": "https://www.douyin.com/"}
        last_err = None
        for host in ("api.amemv.com", "api3-normal-c-hl.amemv.com", "api5-core-c-hl.amemv.com"):
            try:
                r = safe_httpx_request("GET", f"https://{host}/aweme/v1/feed/?aweme_id={aweme_id}", headers=hdrs, timeout=8.0)
                if r.status_code == 200 and (al := r.json().get("aweme_list")):
                    return al[0]
            except Exception as e:
                last_err = e
        raise Exception(f"未能通过原生 Feed API 解析抖音视频详情: {last_err or '无可用数据'}")

    def _format_duration(self, duration_ms: int) -> str:
        sec = max(0, duration_ms // 1000)
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"

    def parse_metadata(self, url: str) -> dict:
        aweme_id = self._resolve_aweme_id(url)
        aweme = self._fetch_aweme_detail(aweme_id)
        title = aweme.get("desc") or aweme.get("share_info", {}).get("share_title") or f"抖音视频_{aweme_id}"
        covers = aweme.get("video", {}).get("cover", {}).get("url_list", []) or aweme.get("video", {}).get("origin_cover", {}).get("url_list", []) or aweme.get("video", {}).get("dynamic_cover", {}).get("url_list", [])
        tags = list(dict.fromkeys([t["hashtag_name"] for t in aweme.get("text_extra", []) if t.get("hashtag_name")] + re.findall(r"#([^\s#]+)", title)))
        audio_url = (aweme.get("music", {}).get("play_url", {}).get("url_list") or [""])[0]
        video_url = (aweme.get("video", {}).get("play_addr", {}).get("url_list") or [""])[0]
        if not audio_url and not video_url:
            raise Exception("未能提取到抖音媒体播放直链")
        return {
            "title": title, "podcast_name": aweme.get("author", {}).get("nickname", "抖音创作者"),
            "audio_url": audio_url or video_url, "video_url": video_url, "shownotes": aweme.get("desc", ""),
            "duration": self._format_duration(aweme.get("duration", 0)),
            "like_count": aweme.get("statistics", {}).get("digg_count", 0),
            "comment_count": aweme.get("statistics", {}).get("comment_count", 0),
            "comments": [], "image_url": covers[0] if covers else "", "tags": tags, "aweme_id": aweme_id, "source": "douyin",
        }

    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        metadata = self.parse_metadata(url)
        if os.path.exists(local_path) and os.path.getsize(local_path) > 1024 * 1024:
            if progress_callback:
                progress_callback(100.0)
            return metadata
        hdrs = {"User-Agent": self.DESKTOP_USER_AGENT, "Referer": "https://www.douyin.com/"}
        audio_url, video_url = metadata.get("audio_url", ""), metadata.get("video_url", "")
        downloaded_direct = False
        if audio_url.endswith(".mp3"):
            try:
                download_file_with_fallback(audio_url, local_path, headers=hdrs, progress_callback=(lambda p: progress_callback(min(95.0, p * 0.9))) if progress_callback else None)
                downloaded_direct = os.path.exists(local_path) and os.path.getsize(local_path) > 10240
            except Exception:
                pass
        if not downloaded_direct:
            target = video_url or audio_url
            if not target:
                raise Exception("未找到有效的媒体下载直链")
            temp_mp4 = local_path.replace(".mp3", ".mp4")
            if not temp_mp4.endswith(".mp4"):
                temp_mp4 += ".mp4"
            try:
                download_file_with_fallback(target, temp_mp4, headers=hdrs, progress_callback=(lambda p: progress_callback(min(80.0, p * 0.75))) if progress_callback else None)
                for bin_path in (FFMPEG_PATH, "ffmpeg"):
                    res = subprocess.run([bin_path, "-y", "-i", temp_mp4, "-vn", "-acodec", "libmp3lame", "-ab", "128k", local_path], capture_output=True)
                    if res.returncode == 0:
                        break
                else:
                    raise Exception(f"FFmpeg 音频提取失败: {res.stderr.decode('utf-8', errors='ignore')}")
            finally:
                if os.path.exists(temp_mp4):
                    try:
                        os.remove(temp_mp4)
                    except OSError:
                        pass
        if progress_callback:
            progress_callback(100.0)
        return metadata

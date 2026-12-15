import re
import subprocess
from app.core.network import CURL_CMD, DEFAULT_HEADERS, get_http_client
from app.core.strategies.base import DownloaderStrategy


class LizhiStrategy(DownloaderStrategy):
    def can_handle(self, url: str) -> bool:
        return "lizhi.fm" in url

    def parse_metadata(self, url: str) -> dict:
        m = re.search(r"lizhi\.fm/(\d+)/(\d+)", url)
        if m:
            clean_url = f"https://www.lizhi.fm/{m.group(1)}/{m.group(2)}"
        else:
            m_radio = re.search(r"lizhi\.fm/radio/(\d+)", url)
            if not m_radio:
                raise Exception("荔枝FM 解析失败")
            clean_url = f"https://www.lizhi.fm/{m_radio.group(1)}"

        html = ""
        try:
            resp = get_http_client(True, True).get(clean_url, headers=DEFAULT_HEADERS, timeout=15.0)
            if resp.status_code == 200 and len(resp.text) > 1000:
                html = resp.text
        except Exception:
            pass
        if not html:
            try:
                res = subprocess.run([CURL_CMD, "-s", "-L", "-o", "-", "-H", f"User-Agent: {DEFAULT_HEADERS['User-Agent']}", clean_url], capture_output=True, timeout=20)
                if res.returncode == 0:
                    html = res.stdout.decode("utf-8", errors="ignore")
            except Exception:
                pass
        if len(html) < 1000:
            raise Exception("荔枝FM 解析失败")

        audio_urls = re.findall(r'(https?://cdn\d*\.lizhi\.fm/audio/[^"\'\\]+\.(?:mp3|m4a|aac))', html) or re.findall(
            r'(https?://[^"\'\\]*lizhi[^"\'\\]*\.(?:mp3|m4a|aac))', html
        )
        if not audio_urls:
            raise Exception("荔枝FM 解析失败")
        unique_urls = list(set(audio_urls))
        audio_url = next((u for u in unique_urls if "_hd" in u), unique_urls[0]).replace("\\/", "/").replace("\\", "")

        title_m = re.search(r"<title[^>]*>([^<]+)</title>", html)
        title = re.sub(r"\s*[-–—]\s*荔枝FM.*$", "", title_m.group(1).strip()) if title_m else ""
        radio_m = re.search(r'radioName["\':\s]+([^"\']+)', html)
        cover_m = re.findall(r'(https?://[^"\'\\]*lizhi[^"\'\\]*\.(?:jpg|jpeg|png|webp))', html)
        desc_m = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]+)"', html)
        return self._standard_meta(
            title=title,
            podcast_name=radio_m.group(1) if radio_m else "",
            audio_url=audio_url,
            shownotes=desc_m.group(1).strip() if desc_m else "",
            image_url=cover_m[0].replace("\\/", "/") if cover_m else "",
            source="lizhi_fm",
        )

    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        return self._download_via_metadata(url, local_path, progress_callback, "荔枝FM")

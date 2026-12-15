import re
from app.core.network import get_http_client
from app.core.strategies.base import DownloaderStrategy

_UA_APP = "ting_v10.0.0_c10 (iPhone; iOS 16.0; Scale/3.00)"
_UA_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


class XimalayaStrategy(DownloaderStrategy):
    def can_handle(self, url: str) -> bool:
        return "ximalaya.com" in url or "xima.tv" in url

    def _extract_track_id(self, url: str) -> str | None:
        if "xima.tv" in url:
            try:
                resp = get_http_client(True, True).get(url, headers={"User-Agent": _UA_WEB}, timeout=15.0)
                m = re.search(r"/sound/(\d+)", str(resp.url))
                if m:
                    return m.group(1)
            except Exception:
                return None
        for pat in (r"/sound/(\d+)", r"[?&]trackId=(\d+)", r"/track/(\d+)"):
            m = re.search(pat, url)
            if m:
                return m.group(1)
        return None

    def parse_metadata(self, url: str) -> dict:
        track_id = self._extract_track_id(url)
        if not track_id:
            raise Exception("喜马拉雅解析失败")
        client = get_http_client(True, True)
        data = None
        try:
            r = client.get("https://mobile.ximalaya.com/mobile/track/detail", params={"trackId": track_id}, headers={"User-Agent": _UA_APP}, timeout=15.0)
            if r.status_code == 200:
                data = r.json()
        except Exception:
            pass
        if not data:
            try:
                r = client.get("https://www.ximalaya.com/revision/track/simple", params={"trackId": track_id}, headers={"User-Agent": _UA_WEB}, timeout=15.0)
                if r.status_code == 200:
                    data = r.json().get("data", {}).get("trackInfo", {})
            except Exception:
                pass
        if not data:
            raise Exception("喜马拉雅解析失败")

        audio_url = next((data.get(k) for k in ("playUrl64", "playUrl32", "playPathAacv224", "playPathAacv164", "downloadUrl", "downloadAacUrl") if data.get(k)), "")
        if not audio_url:
            raise Exception("喜马拉雅解析失败")
        return self._standard_meta(
            title=data.get("title", ""),
            podcast_name=data.get("albumTitle", ""),
            audio_url=audio_url,
            shownotes=data.get("intro", "") or data.get("shortRichIntro", ""),
            like_count=data.get("likes", 0),
            comment_count=data.get("comments", 0),
            image_url=data.get("coverLarge") or data.get("coverMiddle") or data.get("coverSmall") or data.get("albumImage", ""),
            source="ximalaya",
            pub_date=data.get("createdAt", ""),
        )

    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        return self._download_via_metadata(url, local_path, progress_callback, "喜马拉雅")

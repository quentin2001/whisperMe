import re
from app.core.network import DEFAULT_HEADERS, get_http_client
from app.core.strategies.base import DownloaderStrategy

_BASE_URL = "https://music.163.com"


class NeteaseStrategy(DownloaderStrategy):
    def can_handle(self, url: str) -> bool:
        return "music.163.com" in url and any(k in url for k in ("program", "radio", "podcast"))

    def _api_get(self, path: str, params: dict) -> dict | None:
        try:
            resp = get_http_client(True, True).get(
                f"{_BASE_URL}{path}",
                params=params,
                headers={**DEFAULT_HEADERS, "Referer": f"{_BASE_URL}/"},
                timeout=15.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("code") == 200 or "program" in data:
                    return data
        except Exception as e:
            print(f"[LOG] NetEase API request failed: {e}")
        return None

    def parse_metadata(self, url: str) -> dict:
        m = re.search(r"[?&]id=(\d+)", url)
        program = None
        if "/program" in url and m:
            data = self._api_get("/api/dj/program/detail", {"id": m.group(1)})
            program = data.get("program") if data else None
        else:
            m2 = re.search(r"/podcast/(\d+)", url)
            rid = m.group(1) if ("/radio" in url and m) else (m2.group(1) if m2 else None)
            if rid:
                data = self._api_get("/api/dj/program", {"rid": rid, "limit": 1, "asc": "false"})
                progs = data.get("programs", []) if data else []
                program = progs[0] if progs else None

        if not program:
            raise Exception("网易云播客解析失败")
        song_id = program.get("mainSong", {}).get("id")
        audio_url = f"{_BASE_URL}/song/media/outer/url?id={song_id}.mp3" if song_id else ""
        if not audio_url:
            raise Exception("网易云播客解析失败")

        return self._standard_meta(
            title=program.get("name", ""),
            podcast_name=program.get("radio", {}).get("name", ""),
            audio_url=audio_url,
            shownotes=program.get("description", ""),
            like_count=program.get("likedCount", 0),
            comment_count=program.get("commentCount", 0),
            image_url=program.get("coverUrl", ""),
            source="netease_podcast",
        )

    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        return self._download_via_metadata(url, local_path, progress_callback, "网易云播客")

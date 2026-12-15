import re
from app.core.rss_parser import resolve_podcast_url
from app.core.strategies.base import DownloaderStrategy


class RssStrategy(DownloaderStrategy):
    def can_handle(self, url: str) -> bool:
        if any(k in url for k in ("podcasts.apple.com", "itunes.apple.com", "pca.st", "pocketcasts.com", "overcast.fm")):
            return True
        url_lower = url.lower().split("?")[0]
        return any(re.search(p, url_lower) for p in (r"\.xml$", r"\.rss$", r"/feed/?$", r"/rss/?$", r"feeds?\."))

    def parse_metadata(self, url: str) -> dict:
        metadata = resolve_podcast_url(url)
        if metadata and metadata.get("audio_url"):
            return metadata
        raise Exception("RSS/Apple Podcasts 解析失败")

    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        return self._download_via_metadata(url, local_path, progress_callback, "RSS")

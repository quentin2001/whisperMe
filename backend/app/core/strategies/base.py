import os
from abc import ABC, abstractmethod
from app.core.network import download_file_with_fallback


class DownloaderStrategy(ABC):
    @abstractmethod
    def can_handle(self, url: str) -> bool:
        pass

    @abstractmethod
    def parse_metadata(self, url: str) -> dict:
        pass

    @abstractmethod
    def download_audio(self, url: str, local_path: str, progress_callback=None) -> dict:
        pass

    def _download_via_metadata(self, url: str, local_path: str, progress_callback, label: str) -> dict:
        meta = self.parse_metadata(url)
        audio_url = meta["audio_url"]
        if os.path.exists(local_path) and os.path.getsize(local_path) > 1024 * 1024:
            print(f"[LOG] {label} 音频缓存命中: {local_path}")
            if progress_callback:
                progress_callback(100.0)
            return meta
        print(f"[LOG] 正在下载 {label} 音频: {audio_url[:80]}")
        download_file_with_fallback(audio_url, local_path, progress_callback)
        return meta

    @staticmethod
    def _standard_meta(
        title="",
        podcast_name="",
        audio_url="",
        shownotes="",
        like_count=0,
        comment_count=0,
        comments=None,
        image_url="",
        source="",
        pub_date="",
    ) -> dict:
        return {
            "title": title,
            "podcast_name": podcast_name,
            "audio_url": audio_url,
            "shownotes": shownotes,
            "like_count": like_count,
            "comment_count": comment_count,
            "comments": comments or [],
            "image_url": image_url,
            "source": source,
            "pub_date": pub_date,
        }

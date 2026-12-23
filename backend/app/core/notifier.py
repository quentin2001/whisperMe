"""Desktop notification helper for whisperMe."""
from plyer import notification
from app.config import config


class PodcastNotifier:
    def __init__(self):
        self.enable_win_notification = config.get("enable_win_notification", True)

    def send_desktop_notification(self, title: str, message: str):
        if not self.enable_win_notification:
            return
        try:
            notification.notify(title=title, message=message, app_name="whisperMe 本地播客处理中心", timeout=10)
        except Exception as e:
            print(f"⚠️ [LOG 异常] 无法发送 Windows 桌面通知: {e}")


notifier = PodcastNotifier()

import threading
import time
from app.config import config
from app.core import logger
from app.database import db

print = logger.info


def detect_max_concurrent() -> int:
    user_cfg = config.get("max_concurrent_tasks", 0)
    if user_cfg and user_cfg > 0:
        return user_cfg
    try:
        import torch
        if torch.cuda.is_available():
            gb = torch.cuda.mem_get_info(0)[1] / (1024 ** 3)
            return 3 if gb >= 10 else (2 if gb >= 6 else 1)
    except Exception:
        pass
    return 1


class TaskQueueManager:
    def __init__(self):
        self.worker_threads = []
        self.running = False
        self.handler = None
        self.current_task_ids = set()
        self.lock = threading.Lock()
        self.wakeup_event = threading.Event()
        self._max_concurrent = 1

    def start(self, handler_fn):
        self.handler, self.running, self._max_concurrent = handler_fn, True, detect_max_concurrent()
        for i in range(self._max_concurrent):
            t = threading.Thread(target=self._worker_loop, args=(i,), daemon=True)
            t.start()
            self.worker_threads.append(t)

    def stop(self):
        self.running = False
        self.wakeup_event.set()
        for t in self.worker_threads:
            t.join(timeout=5.0)
        self.worker_threads = []

    def add_task(self, task_id: str, url: str):
        self.wakeup_event.set()

    def get_current_task_id(self):
        with self.lock:
            return next(iter(self.current_task_ids), None)

    def get_current_task_ids(self):
        with self.lock:
            return set(self.current_task_ids)

    def get_queue_position(self, task_id: str) -> int:
        with self.lock:
            if task_id in self.current_task_ids:
                return 0
        return db.get_task_queue_position(task_id, None)

    def _worker_loop(self, worker_id: int):
        while self.running:
            try:
                with self.lock:
                    full = len(self.current_task_ids) >= self._max_concurrent
                next_task = None if full else db.get_next_pending_task()
                if next_task is None:
                    self.wakeup_event.wait(timeout=3.0)
                    self.wakeup_event.clear()
                    continue
                task_id = next_task.get("id")
                with self.lock:
                    if task_id in self.current_task_ids:
                        continue
                    self.current_task_ids.add(task_id)
                check = db.get_task(task_id)
                if check and check.get("status") == "cancelled":
                    with self.lock:
                        self.current_task_ids.discard(task_id)
                    continue
                if self.handler:
                    try:
                        self.handler(task_id, next_task.get("url"))
                    except Exception as e:
                        print(f"❌ [LOG] Worker-{worker_id} 处理任务 {task_id} 异常: {e}")
                with self.lock:
                    self.current_task_ids.discard(task_id)
                self.wakeup_event.set()
            except Exception as e:
                print(f"⚠️ [LOG] Worker-{worker_id} 循环异常: {e}")
                time.sleep(1)


queue_manager = TaskQueueManager()

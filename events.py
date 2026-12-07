"""Live events and local logs.

Every action the team takes goes through emit(). It:
  1. writes one line to logs/ai_product.log.<YYYY-MM-DD> (a new file each day),
  2. saves it in memory.sqlite under the current project (for replay),
  3. sends it to every open browser (the office view),
  4. prints it, when running from the command line.
"""

import asyncio
import json
import logging
import threading
import time
from datetime import date, datetime

import memory
import project
from config import DATA

LOG_DIR = DATA / "logs"
KEEP_DAYS = 14  # older log files are deleted


class DailyFileHandler(logging.Handler):
    """Log to logs/ai_product.log.<date>. Switches file at midnight, keeps KEEP_DAYS files."""

    def __init__(self):
        super().__init__()
        self.day = None
        self.stream = None

    def _open(self, day):
        if self.stream:
            self.stream.close()
        LOG_DIR.mkdir(exist_ok=True)
        self.stream = open(LOG_DIR / f"ai_product.log.{day}", "a", encoding="utf-8")
        self.day = day
        for old in sorted(LOG_DIR.glob("ai_product.log.*"))[:-KEEP_DAYS]:
            old.unlink()

    def emit(self, record):
        try:
            today = date.today().isoformat()
            if today != self.day:
                self._open(today)
            self.stream.write(self.format(record) + "\n")
            self.stream.flush()
        except Exception:
            self.handleError(record)


logger = logging.getLogger("ai_product")
if not logger.handlers:
    handler = DailyFileHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

echo = False  # True = also print events (command-line runs)

_lock = threading.Lock()
_subscribers = []  # (event loop, queue) per open browser


def emit(kind, agent="", **data):
    """Record one event for the current project and send it to every open browser."""
    name = project.current.name if project.current else ""
    event = {"kind": kind, "agent": agent, "project": name, "ts": round(time.time(), 3),
             "time": datetime.now().strftime("%H:%M:%S"), **data}
    level = logging.ERROR if kind == "error" else logging.INFO
    logger.log(level, "%s | %s | %s | %s", name or "-", kind, agent or "-",
               json.dumps(data, default=str)[:2000])
    if echo and kind not in ("board", "thinking"):
        print(f"[{agent or 'system'}] {kind}: {data.get('text') or data.get('path') or ''}", flush=True)
    if name:
        memory.save_event(name, event)
    with _lock:
        subscribers = list(_subscribers)
    for loop, queue in subscribers:
        loop.call_soon_threadsafe(queue.put_nowait, event)


def subscribe(loop):
    queue = asyncio.Queue()
    with _lock:
        _subscribers.append((loop, queue))
    return queue


def unsubscribe(queue):
    with _lock:
        _subscribers[:] = [s for s in _subscribers if s[1] is not queue]

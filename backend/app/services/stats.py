"""In-process counters for metrics."""
import threading
from collections import defaultdict

_lock = threading.Lock()
source_sync = defaultdict(int)   # result -> count
installs = 0
rate_limited = defaultdict(int)  # route -> count


def inc_sync(result: str):
    with _lock:
        source_sync[result] += 1


def inc_install():
    global installs
    with _lock:
        installs += 1


def inc_rate_limited(route: str):
    with _lock:
        rate_limited[route] += 1

"""So'rovlar sonini cheklash (xotirada, bitta server uchun)."""
import time
from collections import defaultdict, deque

# amal: (nechta, necha soniyada)
RULES = {
    "any": (240, 60),
    "login": (8, 600),
    "register": (5, 600),
    "apply": (5, 600),
    "conversation": (5, 600),
    "message": (30, 60),
    "broadcast": (10, 600),
    "file": (20, 600),
}
_hits = defaultdict(deque)
_cleaned = 0.0


def allow(action, uid) -> bool:
    global _cleaned
    count, seconds = RULES[action]
    now = time.monotonic()
    if now - _cleaned > 600:
        _cleaned = now
        for key in [k for k, q in _hits.items() if not q or now - q[-1] > 600]:
            del _hits[key]
    hits = _hits[action, uid]
    while hits and now - hits[0] > seconds:
        hits.popleft()
    if len(hits) >= count:
        return False
    hits.append(now)
    return True

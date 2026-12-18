import threading
import time
from collections import defaultdict, deque


class LoginLimiter:
    """Blocks an email (and an IP address) after too many failed logins.

    Counts live in this process's memory, so with several Gunicorn workers each
    worker counts separately. Good enough for this project.
    """

    def __init__(self, max_fails=5, max_ip_fails=20, window=900, clock=time.monotonic):
        self.max_fails, self.max_ip_fails, self.window, self.clock = max_fails, max_ip_fails, window, clock
        self._fails = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, key, now):
        dq = self._fails[key]
        while dq and now - dq[0] > self.window:
            dq.popleft()
        return dq

    def blocked_for(self, email, ip):
        """Seconds left until another attempt is allowed (0 = allowed)."""
        now, wait = self.clock(), 0
        with self._lock:
            for key, limit in ((f"e:{email}", self.max_fails), (f"i:{ip}", self.max_ip_fails)):
                dq = self._recent(key, now)
                if len(dq) >= limit:
                    wait = max(wait, int(self.window - (now - dq[0])) + 1)
        return wait

    def record_failure(self, email, ip):
        now = self.clock()
        with self._lock:
            self._recent(f"e:{email}", now).append(now)
            self._recent(f"i:{ip}", now).append(now)

    def reset(self, email):
        with self._lock:
            self._fails.pop(f"e:{email}", None)

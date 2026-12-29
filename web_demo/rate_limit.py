"""A rolling admission window shared by all reruns in a Streamlit process."""

import math
import time
from collections import deque
from collections.abc import Callable
from threading import Lock


class DemoLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._recent: deque[float] = deque()
        self._lock = Lock()

    def retry_after(self, session: deque[float]) -> int:
        """Admit now or return seconds until both windows have a free slot."""
        with self._lock:
            now = self._clock()
            wait = 0
            for window, limit in ((session, 6), (self._recent, 30)):
                while window and now - window[0] >= 60:
                    window.popleft()
                if len(window) >= limit:
                    wait = max(wait, math.ceil(60 - (now - window[0])))
            if not wait:
                session.append(now)
                self._recent.append(now)
            return wait


# Keep only timestamps. Each session owns its own small deque and its lifetime.
limiter = DemoLimiter()

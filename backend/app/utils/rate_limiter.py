"""
In-memory, per-client-IP sliding-window rate limiter for public customer endpoints.

State lives in process memory, so limits reset on server restart and are not shared
between Uvicorn workers (acceptable for the single-process MVP deployment).
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, Response, status

from app.core.config import settings

WINDOW_SECONDS = 60.0


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: float = WINDOW_SECONDS) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> int:
        """Records one request for `key`. Returns remaining quota; raises 429 when exhausted."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window_seconds:
                hits.popleft()
            if len(hits) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please slow down and try again shortly.",
                    headers={"Retry-After": str(int(self.window_seconds))},
                )
            hits.append(now)
            return self.max_requests - len(hits)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter(settings.RATE_LIMIT_PER_MIN)


def rate_limit(request: Request, response: Response) -> None:
    """FastAPI dependency: enforces the per-IP quota and exposes X-RateLimit-Remaining."""
    client_ip = request.client.host if request.client else "unknown"
    response.headers["X-RateLimit-Remaining"] = str(limiter.hit(client_ip))

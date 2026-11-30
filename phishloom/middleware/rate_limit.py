from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

# Tracking endpoints are victim-facing — email clients fire pixels/CSS automatically.
# Apply tight limits only to operator API paths.
_API_PREFIX = "/api/"
_API_WINDOW = 60        # seconds
_API_MAX = 120          # requests per window per IP

_TRACK_WINDOW = 10
_TRACK_MAX = 30         # 30 pixel/css/asset hits per 10s per IP is already anomalous


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app) -> None:
        super().__init__(app)
        self._api_buckets: dict[str, deque] = defaultdict(deque)
        self._track_buckets: dict[str, deque] = defaultdict(deque)

    def _check(
        self,
        buckets: dict[str, deque],
        key: str,
        window: int,
        max_req: int,
    ) -> bool:
        now = time.monotonic()
        bucket = buckets[key]
        while bucket and bucket[0] < now - window:
            bucket.popleft()
        if len(bucket) >= max_req:
            return False
        bucket.append(now)
        return True

    async def dispatch(self, request: Request, call_next) -> Response:
        ip = request.client.host if request.client else "0.0.0.0"
        path = request.url.path

        if path.startswith(_API_PREFIX):
            if not self._check(self._api_buckets, ip, _API_WINDOW, _API_MAX):
                return Response(
                    content='{"detail":"Too many requests"}',
                    status_code=429,
                    media_type="application/json",
                    headers={"Retry-After": str(_API_WINDOW)},
                )
        elif path.startswith("/t/"):
            if not self._check(self._track_buckets, ip, _TRACK_WINDOW, _TRACK_MAX):
                # Return valid tracking responses (don't reveal blocking to scanners)
                return Response(status_code=204)

        return await call_next(request)

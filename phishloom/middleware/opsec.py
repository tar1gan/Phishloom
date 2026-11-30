from __future__ import annotations

import logging
import time
from collections import defaultdict

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

# Spoof server header so infra fingerprinting returns nginx, not uvicorn/FastAPI.
_SPOOFED_SERVER = "nginx/1.25.3"

# Token reuse anomaly: same tracking token fired from >N distinct IPs within window
# is a strong signal of URL scanning / forwarding. Flag and optionally invalidate.
_REUSE_WINDOW = 300     # 5 minutes
_REUSE_MAX_IPS = 3


class _TokenTracker:
    def __init__(self) -> None:
        self._tokens: dict[str, list[tuple[float, str]]] = defaultdict(list)

    def record(self, token: str, ip: str) -> int:
        now = time.monotonic()
        hits = self._tokens[token]
        hits = [(t, h) for t, h in hits if now - t < _REUSE_WINDOW]
        hits.append((now, ip))
        self._tokens[token] = hits
        distinct_ips = len({h for _, h in hits})
        return distinct_ips


_tracker = _TokenTracker()


class OpsecMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        # Token reuse detection on tracking paths
        path = request.url.path
        if path.startswith("/t/"):
            parts = path.split("/")
            # /t/{token} or /t/px/{token} etc — grab last path segment as candidate token
            token = parts[-1] if len(parts) >= 3 else None
            if token and len(token) > 8:
                ip = request.client.host if request.client else "unknown"
                distinct = _tracker.record(token, ip)
                if distinct > _REUSE_MAX_IPS:
                    logger.warning(
                        "token_reuse_anomaly token=%s distinct_ips=%d — possible URL scanner",
                        token,
                        distinct,
                    )

        response = await call_next(request)

        # Strip/spoof identifying headers
        response.headers["Server"] = _SPOOFED_SERVER
        try:
            del response.headers["X-Powered-By"]
        except KeyError:
            pass

        # Prevent response caching on tracking endpoints
        if path.startswith("/t/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"

        return response

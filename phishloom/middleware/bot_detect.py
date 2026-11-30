from __future__ import annotations

import logging
import re

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

# Known offensive security scanner / crawler UAs.
# Deliberately excludes curl/python-requests — operators use those legitimately.
_SCANNER_PATTERNS: list[re.Pattern] = [re.compile(p, re.I) for p in [
    r"sqlmap",
    r"nikto",
    r"nessus",
    r"openvas",
    r"masscan",
    r"zgrab",
    r"nuclei",
    r"dirbuster",
    r"gobuster",
    r"wfuzz",
    r"\bffuf\b",
    r"hydra",
    r"medusa",
    r"burp\s?suite",
    r"nmap\s?scripting",
    r"metasploit",
    r"acunetix",
    r"appscan",
    r"webinspect",
    r"qualys",
    r"netsparker",
    r"arachni",
    r"w3af",
    r"skipfish",
    r"owasp\s?zap",
    r"ZAP/",
    r"scanbot",
    r"brutus",
    r"thc-hydra",
]]

# Paths that aggressive scanners probe — return 404 silently
_HONEYPOT_PATHS = {
    "/.env", "/.git/config", "/wp-admin", "/phpmyadmin",
    "/admin", "/xmlrpc.php", "/console", "/.well-known/security.txt",
    "/actuator", "/api/swagger-ui", "/api/v2",
}


def _is_scanner(ua: str) -> bool:
    return any(p.search(ua) for p in _SCANNER_PATTERNS)


class BotDetectMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        ua = request.headers.get("user-agent", "")

        # Honeypot paths — silent 404, log for OPSEC awareness
        if path in _HONEYPOT_PATHS:
            logger.warning(
                "honeypot_hit path=%s ip=%s ua=%s",
                path,
                request.client.host if request.client else "?",
                ua[:120],
            )
            return Response(status_code=404)

        # Scanner UA — drop tracking endpoints silently, block API with 403
        if ua and _is_scanner(ua):
            logger.warning(
                "scanner_blocked ua=%s ip=%s path=%s",
                ua[:120],
                request.client.host if request.client else "?",
                path,
            )
            if path.startswith("/t/"):
                return Response(status_code=204)
            return Response(
                content='{"detail":"Forbidden"}',
                status_code=403,
                media_type="application/json",
            )

        return await call_next(request)

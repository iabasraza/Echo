"""Optional bearer-token access control for non-localhost deployments.

When ECHO_API_TOKEN is configured, every route except /health requires
`Authorization: Bearer <token>`. Tokens are never logged or returned.
"""

import hmac
import json
import math
import os
from collections import deque
from pathlib import Path
from time import monotonic

from dotenv import dotenv_values
from fastapi import HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


PUBLIC_PATHS = frozenset({"/health"})


def require_https(env_path: Path) -> bool:
    value = os.environ.get("ECHO_REQUIRE_HTTPS")
    if value is None:
        value = dotenv_values(env_path).get("ECHO_REQUIRE_HTTPS", "0")
    if value not in {"0", "1"}:
        raise ValueError("ECHO_REQUIRE_HTTPS must be 0 or 1.")
    return value == "1"


def load_api_token(env_path: Path | None = None) -> str:
    local = dotenv_values(env_path) if env_path and env_path.exists() else {}
    raw = os.environ.get("ECHO_API_TOKEN")
    if raw is None:
        raw = local.get("ECHO_API_TOKEN")
    return (raw or "").strip()


class ApiTokenMiddleware:
    """Enforce constant-time bearer-token authentication when a token is set."""

    def __init__(self, app: ASGIApp, api_token: str = "", require_https: bool = False):
        self.require_https = require_https
        self.app = app
        self._expected = api_token.encode("utf-8") if api_token else b""

    def _is_authorized(self, scope: Scope) -> bool:
        if not self._expected:
            return True
        if scope.get("path") in PUBLIC_PATHS and scope.get("method") in {"GET", "HEAD"}:
            return True
        for key, value in scope.get("headers", []):
            if key.lower() == b"authorization":
                scheme, sep, candidate = value.partition(b" ")
                if sep and scheme.lower() == b"bearer":
                    return hmac.compare_digest(candidate.strip(), self._expected)
                return False
        return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.require_https and scope["type"] == "http" and scope["scheme"] != "https":
            await JSONResponse({"detail": "HTTPS required."}, status_code=403)(scope, receive, send)
            return
        if scope["type"] != "http" or self._is_authorized(scope):
            await self.app(scope, receive, send)
            return

        body = json.dumps({"detail": "Authentication required."}).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"www-authenticate", b"Bearer"),
        ]
        request_id = scope.get("state", {}).get("request_id")
        if request_id:
            headers.append((b"x-request-id", request_id.encode("ascii")))
        await send({"type": "http.response.start", "status": 401, "headers": headers})
        await send({"type": "http.response.body", "body": body})


class RequestLimits:
    """Sliding windows shared by the single workspace, independent of client-supplied IDs."""

    def __init__(self):
        self.limits = {
            ("POST", "/chat"): 60,
            ("POST", "/profiles/{profile_id}/imports"): 30,
            ("POST", "/profiles/{profile_id}/preparation"): 30,
            ("POST", "/profiles/{profile_id}/memories/index"): 12,
            ("GET", "/profiles/{profile_id}/memories/search"): 120,
        }
        self.windows = {key: deque() for key in self.limits}

    async def __call__(self, request: Request):
        key = request.method, request.scope["route"].path
        if key not in self.windows:
            return
        # Runs on the ASGI event loop without yielding between check and admission.
        window = self.windows[key]
        now = monotonic()
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= self.limits[key]:
            retry = math.ceil(window[0] + 60 - now)
            raise HTTPException(429, f"Too many requests. Retry in {retry} seconds.",
                                headers={"Retry-After": str(retry)})
        window.append(now)

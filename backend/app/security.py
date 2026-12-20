"""Optional bearer-token access control for non-localhost deployments.

When ECHO_API_TOKEN is configured, every route except /health requires
`Authorization: Bearer <token>`. Tokens are never logged or returned.
"""

import hmac
import json
import os
from pathlib import Path

from dotenv import dotenv_values
from starlette.types import ASGIApp, Receive, Scope, Send


PUBLIC_PATHS = frozenset({"/health"})


def load_api_token(env_path: Path | None = None) -> str:
    local = dotenv_values(env_path) if env_path and env_path.exists() else {}
    raw = os.environ.get("ECHO_API_TOKEN")
    if raw is None:
        raw = local.get("ECHO_API_TOKEN")
    return (raw or "").strip()


class ApiTokenMiddleware:
    """Enforce constant-time bearer-token authentication when a token is set."""

    def __init__(self, app: ASGIApp, api_token: str = ""):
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

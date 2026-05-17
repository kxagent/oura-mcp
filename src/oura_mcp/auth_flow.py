"""One-time browser OAuth dance — registers tokens at ~/.config/oura-mcp/tokens.json.

Entry point: `oura-auth` (console script). Run once after install.
Uses authorization-code flow + PKCE (S256). Loopback HTTP callback on
127.0.0.1, port 8765 preferred (matches Oura UI registration); falls back to
ephemeral if 8765 is occupied.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.server
import logging
import os
import secrets
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from typing import Optional

import httpx

from .config import (
    HTTPX_TIMEOUT,
    OURA_AUTH_URL,
    OURA_TOKEN_URL,
    REDIRECT_PORT_PREFERRED,
    SCOPES,
    Tokens,
    get_client_credentials,
    save_tokens,
)
from .logging_filter import install_redacting_filter

logger = logging.getLogger("oura-auth")


# ---- PKCE helpers -----------------------------------------------------------


def _pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, code_challenge) per RFC 7636 §4.1-4.2."""
    verifier = base64.urlsafe_b64encode(os.urandom(64)).decode("ascii").rstrip("=")
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .decode("ascii")
        .rstrip("=")
    )
    return verifier, challenge


# ---- single-shot callback handler -------------------------------------------


class _Handler(http.server.BaseHTTPRequestHandler):
    expected_state: str = ""
    received_code: Optional[str] = None
    received_state: Optional[str] = None
    received_error: Optional[str] = None

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        # Silence default request logs — they could leak ?code=... to stderr.
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return

        params = urllib.parse.parse_qs(parsed.query)
        err = params.get("error", [None])[0]
        code = params.get("code", [None])[0]
        state = params.get("state", [None])[0]

        if err:
            _Handler.received_error = err
            self._respond_html(f"<h2>Auth failed: {err}</h2><p>You can close this tab.</p>")
            return

        if not state or not hmac.compare_digest(state, _Handler.expected_state):
            _Handler.received_error = "state_mismatch"
            self._respond_html("<h2>State mismatch.</h2><p>Possible CSRF; abort and retry.</p>")
            return

        _Handler.received_code = code
        _Handler.received_state = state
        self._respond_html(
            "<h2>oura-mcp: authenticated ✅</h2><p>You can close this tab.</p>"
        )

    def _respond_html(self, body: str) -> None:
        payload = f"<html><body>{body}</body></html>".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


# ---- port acquisition --------------------------------------------------------


def _bind_port() -> tuple[http.server.HTTPServer, int]:
    """Try the preferred fixed port first; fall back to ephemeral if occupied."""
    try:
        server = http.server.HTTPServer(("127.0.0.1", REDIRECT_PORT_PREFERRED), _Handler)
        return server, REDIRECT_PORT_PREFERRED
    except OSError as e:
        print(
            f"→ Port {REDIRECT_PORT_PREFERRED} unavailable ({e}); falling back to ephemeral. "
            "NOTE: Oura's registered redirect URI must match. If 8765 is registered "
            "and unreachable here, fix it before retrying.",
            file=sys.stderr,
        )
        # Bind to OS-assigned port
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = http.server.HTTPServer(("127.0.0.1", port), _Handler)
        return server, port


# ---- main flow ---------------------------------------------------------------


def main() -> int:
    install_redacting_filter()
    try:
        client_id, client_secret = get_client_credentials()
    except RuntimeError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1

    state = secrets.token_urlsafe(32)
    code_verifier, code_challenge = _pkce_pair()
    _Handler.expected_state = state
    _Handler.received_code = None
    _Handler.received_state = None
    _Handler.received_error = None

    server, port = _bind_port()
    redirect_uri = f"http://127.0.0.1:{port}/callback"

    auth_params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    auth_url = f"{OURA_AUTH_URL}?{urllib.parse.urlencode(auth_params)}"

    print(f"→ Redirect URI: {redirect_uri}")
    print(f"→ Open this URL in your browser (Windows side is fine):\n\n{auth_url}\n")
    threading.Thread(target=lambda: webbrowser.open(auth_url), daemon=True).start()

    print("→ Waiting up to 120 seconds for the callback...")
    server.timeout = 1
    deadline = time.time() + 120
    while time.time() < deadline:
        if (
            _Handler.received_code is not None
            or _Handler.received_error is not None
        ):
            break
        server.handle_request()
    server.server_close()

    if _Handler.received_error:
        print(f"❌ Auth failed: {_Handler.received_error}", file=sys.stderr)
        return 1
    if _Handler.received_code is None:
        print("❌ Auth timed out (no callback within 120s).", file=sys.stderr)
        return 1

    print("→ Code received. Exchanging for tokens...")
    try:
        with httpx.Client(timeout=HTTPX_TIMEOUT) as http:
            resp = http.post(
                OURA_TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": _Handler.received_code,
                    "redirect_uri": redirect_uri,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code_verifier": code_verifier,
                },
            )
        if resp.status_code != 200:
            print(
                f"❌ Token exchange failed: HTTP {resp.status_code}",
                file=sys.stderr,
            )
            return 1
        body = resp.json()
    except httpx.HTTPError as e:
        print(f"❌ Token request failed: {e}", file=sys.stderr)
        return 1

    if "access_token" not in body or "refresh_token" not in body:
        print(
            "❌ Token response missing access_token or refresh_token field.",
            file=sys.stderr,
        )
        return 1

    tokens = Tokens(
        access_token=body["access_token"],
        refresh_token=body["refresh_token"],
        expires_at=time.time() + body.get("expires_in", 86400),
        token_type=body.get("token_type", "Bearer"),
    )
    try:
        save_tokens(tokens)
    except RuntimeError as e:
        print(f"❌ Failed to save tokens: {e}", file=sys.stderr)
        return 1

    print("✅ Tokens saved to ~/.config/oura-mcp/tokens.json (0600).")
    print("   You can now restart Claude Desktop and use the oura MCP tools.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

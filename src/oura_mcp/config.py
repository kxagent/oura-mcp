"""Configuration, constants, and atomic token storage for oura-mcp."""

from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path
from typing import Optional

import httpx
from pydantic import BaseModel, Field

# True on Windows. Used to skip POSIX-only safety checks (DrvFs guard).
_IS_WINDOWS = sys.platform == "win32"

# ---- Oura API constants ------------------------------------------------------

OURA_API_BASE = "https://api.ouraring.com/v2/usercollection"
OURA_TOKEN_URL = "https://api.ouraring.com/oauth/token"
OURA_AUTH_URL = "https://cloud.ouraring.com/oauth/authorize"
SCOPES = "daily"  # covers sleep + activity + readiness summaries

# ---- Token storage paths (XDG) ----------------------------------------------

CONFIG_DIR = Path.home() / ".config" / "oura-mcp"
TOKEN_FILE = CONFIG_DIR / "tokens.json"

# ---- HTTP + refresh tuning ---------------------------------------------------

HTTPX_TIMEOUT = httpx.Timeout(connect=5.0, read=30.0, write=10.0, pool=5.0)
REFRESH_BUFFER = 300  # seconds — refresh when expires_at - now() < 300

# ---- Sleep-buffer for in-memory `day` filter ---------------------------------

SLEEP_BUFFER_DAYS = 1


# ---- OAuth flow constants ----------------------------------------------------
# Fixed port matching the redirect URI registered in Oura's developer console.
# Ephemeral-port fallback handled by auth_flow.py if 8765 is occupied at runtime.

REDIRECT_PORT_PREFERRED = 8765


# ---- Models ------------------------------------------------------------------


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    expires_at: float = Field(description="Unix timestamp when access_token expires")
    token_type: str = "Bearer"

    @property
    def is_expired(self) -> bool:
        """Returns True if access_token expires within REFRESH_BUFFER seconds."""
        return (self.expires_at - time.time()) < REFRESH_BUFFER


# ---- DrvFs guard -------------------------------------------------------------


def _on_drvfs(path: Path) -> bool:
    """Returns True if path resolves under /mnt/ (WSL DrvFs).

    DrvFs silently ignores chmod 0600 — token files there appear 0777 to other
    Windows processes. Refuse to operate in that case.

    On Windows-native this check is meaningless (no DrvFs); always returns False.
    Windows file protection relies on NTFS ACL inheritance from %USERPROFILE%.
    """
    if _IS_WINDOWS:
        return False
    return str(path.resolve()).startswith("/mnt/")


# ---- Token IO ----------------------------------------------------------------


def save_tokens(tokens: Tokens) -> None:
    """Atomically write tokens to TOKEN_FILE with 0600 perms.

    Pattern: umask 0o077 → write tmp → fsync → os.replace.
    Refuses to write if CONFIG_DIR is on DrvFs (chmod is silently ignored there).
    """
    if _on_drvfs(CONFIG_DIR):
        raise RuntimeError(
            f"Refusing to write tokens to {CONFIG_DIR} — path is on WSL DrvFs (/mnt/*). "
            "WSL DrvFs silently ignores chmod 0600. Move tokens to ext4 "
            "(e.g., ~/.config/oura-mcp/) and retry."
        )

    if _IS_WINDOWS:
        # Windows: rely on NTFS ACL inheritance from %USERPROFILE% (user-only by default).
        # umask + chmod are POSIX-only and silently no-op here; skip to avoid confusion.
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp_path = TOKEN_FILE.with_suffix(".json.tmp")
        payload = tokens.model_dump_json(indent=2).encode("utf-8")
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
        try:
            os.write(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp_path, TOKEN_FILE)
        return

    CONFIG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)

    tmp_path = TOKEN_FILE.with_suffix(".json.tmp")
    payload = tokens.model_dump_json(indent=2).encode("utf-8")

    old_umask = os.umask(0o077)
    try:
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp_path, TOKEN_FILE)
        # Belt-and-suspenders: explicit chmod after replace
        os.chmod(TOKEN_FILE, stat.S_IRUSR | stat.S_IWUSR)
    finally:
        os.umask(old_umask)


def load_tokens() -> Optional[Tokens]:
    """Returns Tokens from disk, or None if file missing / invalid JSON."""
    if not TOKEN_FILE.exists():
        return None
    try:
        data = json.loads(TOKEN_FILE.read_text())
        return Tokens(**data)
    except (json.JSONDecodeError, ValueError):
        return None


# ---- Client credentials ------------------------------------------------------


def get_client_credentials() -> tuple[str, str]:
    """Read OURA_CLIENT_ID and OURA_CLIENT_SECRET from env.

    On missing: raise RuntimeError with a message pointing Tyler to the
    pre-existing credentials at ~/.claude/private/oura-client-{id,secret}.txt
    and the Oura developer console.
    """
    client_id = os.environ.get("OURA_CLIENT_ID", "").strip()
    client_secret = os.environ.get("OURA_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "OURA_CLIENT_ID and OURA_CLIENT_SECRET must be set. Add to ~/.bashrc:\n"
            '  export OURA_CLIENT_ID="$(cat ~/.claude/private/oura-client-id.txt)"\n'
            '  export OURA_CLIENT_SECRET="$(cat ~/.claude/private/oura-client-secret.txt)"\n'
            "Then `source ~/.bashrc`. App registration: "
            "https://cloud.ouraring.com/oauth/applications"
        )
    return client_id, client_secret

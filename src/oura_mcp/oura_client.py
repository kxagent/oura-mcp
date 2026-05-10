"""OAuth2 client for the Oura Ring API with automatic refresh-token rotation."""

from __future__ import annotations

import asyncio
import time
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .config import (
    HTTPX_TIMEOUT,
    OURA_API_BASE,
    OURA_TOKEN_URL,
    Tokens,
    get_client_credentials,
    load_tokens,
    save_tokens,
)


_REFRESH_EXPIRED_MSG = (
    "Refresh token expired or revoked. Run `oura-auth` in WSL to "
    "re-authenticate, then retry."
)


class OuraClient:
    """Async Oura API client. Auto-refreshes access_token before expiry."""

    def __init__(self) -> None:
        tokens = load_tokens()
        if tokens is None:
            raise RuntimeError("No tokens found. Run `oura-auth` first.")
        self.tokens: Tokens = tokens
        self.client_id, self.client_secret = get_client_credentials()

    # ---- internal helpers ----------------------------------------------------

    async def _refresh_if_needed(self, http: httpx.AsyncClient) -> None:
        """If tokens are within REFRESH_BUFFER of expiry, rotate via Oura."""
        if not self.tokens.is_expired:
            return

        data = {
            "grant_type": "refresh_token",
            "refresh_token": self.tokens.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }

        # One retry on 5xx (transient infra blip); 401 = dead refresh token.
        last_exc: Exception | None = None
        for attempt in (1, 2):
            try:
                resp = await http.post(OURA_TOKEN_URL, data=data, timeout=HTTPX_TIMEOUT)
            except httpx.HTTPError as e:
                last_exc = e
                if attempt == 1:
                    await asyncio.sleep(2)
                    continue
                raise RuntimeError(f"Refresh request failed: {e}") from e

            if resp.status_code == 401:
                raise RuntimeError(_REFRESH_EXPIRED_MSG)
            if 500 <= resp.status_code < 600:
                if attempt == 1:
                    await asyncio.sleep(2)
                    continue
                raise RuntimeError(
                    f"Refresh failed (HTTP {resp.status_code}) after retry"
                )
            if resp.status_code != 200:
                # 400 invalid_grant etc. — treat as dead refresh token
                raise RuntimeError(_REFRESH_EXPIRED_MSG)

            body = resp.json()
            if "refresh_token" not in body:
                # Oura's contract is to ALWAYS rotate. Missing = error.
                raise RuntimeError(
                    "Refresh response missing refresh_token field — Oura contract broken. "
                    "Run `oura-auth` to re-authenticate."
                )
            self.tokens = Tokens(
                access_token=body["access_token"],
                refresh_token=body["refresh_token"],
                expires_at=time.time() + body.get("expires_in", 86400),
                token_type=body.get("token_type", "Bearer"),
            )
            save_tokens(self.tokens)
            return

        # Unreachable
        if last_exc:
            raise RuntimeError(f"Refresh request failed: {last_exc}") from last_exc

    async def _get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        """GET {OURA_API_BASE}/{endpoint} with auth + 429 backoff."""
        async with httpx.AsyncClient(timeout=HTTPX_TIMEOUT) as http:
            await self._refresh_if_needed(http)
            url = f"{OURA_API_BASE}/{endpoint}"
            headers = {"Authorization": f"Bearer {self.tokens.access_token}"}

            # 429 backoff: honor Retry-After; else exponential 2s/4s/8s.
            backoff_seconds = [2, 4, 8]
            for attempt in range(4):  # initial + 3 retries
                resp = await http.get(url, params=params, headers=headers)
                if resp.status_code != 429:
                    break
                if attempt == 3:
                    raise RuntimeError("Oura rate limit (429) — exceeded max retries.")
                wait = _parse_retry_after(resp.headers.get("Retry-After"))
                if wait is None:
                    wait = backoff_seconds[attempt]
                await asyncio.sleep(wait)

            if resp.status_code == 401:
                # access_token rejected even after refresh-check — likely
                # token was revoked since we last checked. Treat as fatal.
                raise RuntimeError(_REFRESH_EXPIRED_MSG)
            resp.raise_for_status()
            return resp.json()

    # ---- public API ----------------------------------------------------------

    async def get_sleep(
        self, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        data = await self._get(
            "sleep", {"start_date": start_date, "end_date": end_date}
        )
        return data.get("data", [])

    async def get_daily_sleep(
        self, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        data = await self._get(
            "daily_sleep", {"start_date": start_date, "end_date": end_date}
        )
        return data.get("data", [])

    async def get_daily_readiness(
        self, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        data = await self._get(
            "daily_readiness", {"start_date": start_date, "end_date": end_date}
        )
        return data.get("data", [])


def _parse_retry_after(header: str | None) -> float | None:
    """Parse Retry-After per RFC 7231 §7.1.3 — seconds OR HTTP-date."""
    if not header:
        return None
    try:
        return float(header)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(header)
        delta = dt.timestamp() - time.time()
        return max(delta, 0.0)
    except (TypeError, ValueError):
        return None

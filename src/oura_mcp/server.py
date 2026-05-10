"""FastMCP stdio server exposing three Oura Ring tools to Claude Desktop."""

from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .formatters import (
    _expand_range,
    format_day_sleep_markdown,
    format_week_readiness_markdown,
    format_week_sleep_markdown,
)
from .logging_filter import install_redacting_filter
from .oura_client import OuraClient


mcp = FastMCP("oura-mcp")


_DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
_MAX_RANGE_DAYS = 90


def _week_range(end_date_str: Optional[str]) -> tuple[str, str]:
    """7-day window ending at end_date_str (or today). Inclusive."""
    end = date.fromisoformat(end_date_str) if end_date_str else date.today()
    start = end - timedelta(days=6)
    return start.isoformat(), end.isoformat()


def _enforce_cap(start: str, end: str) -> Optional[str]:
    """Return error string if range > 90 days; else None."""
    s = date.fromisoformat(start)
    e = date.fromisoformat(end)
    if (e - s).days > _MAX_RANGE_DAYS:
        return f"❌ Range exceeds {_MAX_RANGE_DAYS}-day cap"
    return None


# ---- tools ------------------------------------------------------------------


@mcp.tool()
async def get_week_sleep(
    end_date: Annotated[
        Optional[str],
        Field(
            pattern=_DATE_PATTERN,
            description="ISO date (YYYY-MM-DD) for end of 7-day window. Defaults to today.",
        ),
    ] = None,
) -> str:
    """Pull the last 7 days of sleep from Oura Ring as a markdown table.

    Columns: Date, Score, HRV, RHR, Total, Eff%, Deep, REM, Latency, Bed→Wake.
    Filters to `long_sleep` periods only (excludes naps, deleted entries,
    false-positive rest periods). Uses ±1-day buffer + in-memory `day` filter
    to capture overnight sleeps crossing midnight. Defaults to the 7 days
    ending today.
    """
    try:
        client = OuraClient()
        start, end = _week_range(end_date)
        if (err := _enforce_cap(start, end)):
            return err
        buf_start, buf_end = _expand_range(start, end)
        sleep, daily = await asyncio.gather(
            client.get_sleep(buf_start, buf_end),
            client.get_daily_sleep(start, end),
        )
        body = format_week_sleep_markdown(sleep, daily, start, end)
        return f"**Oura sleep — {start} to {end}**\n\n{body}"
    except RuntimeError as e:
        return f"❌ {e}"


@mcp.tool()
async def get_day_sleep(
    date: Annotated[
        str,
        Field(
            pattern=_DATE_PATTERN,
            description="ISO date (YYYY-MM-DD) for the target day.",
        ),
    ],
) -> str:
    """Pull detailed sleep data for a single date.

    Includes all stages, score contributors, and breathing rate. Filters to
    `long_sleep` (skips naps and false-positive rest periods). Uses ±1-day
    buffer to catch overnight sleeps starting the prior evening.
    """
    try:
        client = OuraClient()
        buf_start, buf_end = _expand_range(date, date)
        sleep, daily = await asyncio.gather(
            client.get_sleep(buf_start, buf_end),
            client.get_daily_sleep(date, date),
        )
        long_sleeps = [r for r in sleep if r.get("type") == "long_sleep" and r.get("day") == date]
        if not long_sleeps:
            return f"_No long sleep found for {date}._"
        daily_rec = daily[0] if daily else {}
        body = format_day_sleep_markdown(long_sleeps[0], daily_rec)
        return f"**Oura sleep — {date}**\n\n{body}"
    except RuntimeError as e:
        return f"❌ {e}"


@mcp.tool()
async def get_week_readiness(
    end_date: Annotated[
        Optional[str],
        Field(
            pattern=_DATE_PATTERN,
            description="ISO date (YYYY-MM-DD) for end of 7-day window. Defaults to today.",
        ),
    ] = None,
) -> str:
    """Pull 7 days of readiness scores from Oura Ring as a markdown table.

    Columns: Date, Readiness, Temp Dev, Temp Trend, Recovery Index. For the
    cycle-status / recovery section of the tracker. Defaults to the 7 days
    ending today.
    """
    try:
        client = OuraClient()
        start, end = _week_range(end_date)
        if (err := _enforce_cap(start, end)):
            return err
        readiness = await client.get_daily_readiness(start, end)
        body = format_week_readiness_markdown(readiness)
        return f"**Oura readiness — {start} to {end}**\n\n{body}"
    except RuntimeError as e:
        return f"❌ {e}"


# ---- entry point ------------------------------------------------------------


def main() -> int:
    install_redacting_filter()
    try:
        mcp.run()
    except KeyboardInterrupt:
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"❌ Server error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

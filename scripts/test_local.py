"""Manual smoke test against the real Oura API.

Requires:
- OURA_CLIENT_ID + OURA_CLIENT_SECRET env vars set
- ~/.config/oura-mcp/tokens.json present (run `oura-auth` first)

Usage:
    .venv/bin/python scripts/test_local.py
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from oura_mcp.formatters import (  # noqa: E402
    _expand_range,
    format_week_readiness_markdown,
    format_week_sleep_markdown,
)
from oura_mcp.oura_client import OuraClient  # noqa: E402


async def main() -> int:
    try:
        client = OuraClient()
    except RuntimeError as e:
        print(f"❌ {e}")
        return 1

    end = date.today()
    start = end - timedelta(days=6)
    start_s, end_s = start.isoformat(), end.isoformat()
    buf_start, buf_end = _expand_range(start_s, end_s)

    print(f"→ Pulling sleep + readiness for {start_s} to {end_s}...")
    sleep, daily, readiness = await asyncio.gather(
        client.get_sleep(buf_start, buf_end),
        client.get_daily_sleep(start_s, end_s),
        client.get_daily_readiness(start_s, end_s),
    )
    print(f"   /sleep:           {len(sleep)} records (buffered)")
    print(f"   /daily_sleep:     {len(daily)} records")
    print(f"   /daily_readiness: {len(readiness)} records")
    print()

    print(format_week_sleep_markdown(sleep, daily, start_s, end_s))
    print()
    print(format_week_readiness_markdown(readiness))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

"""Pure unit test for formatters — no network, no auth. Runnable as a script.

Asserts each formatter produces a header + separator + data rows from mock
fixtures, and that empty input produces the documented placeholder string.

Usage:
    .venv/bin/python scripts/test_formatters.py        (Linux/WSL)
    .venv\\Scripts\\python.exe scripts\\test_formatters.py  (Windows)
"""

from __future__ import annotations

import sys

# Force UTF-8 stdout on Windows so emoji print marks (✓) don't crash on cp1252.
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

# Make src/ importable when run as a plain script.
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from oura_mcp.formatters import (  # noqa: E402
    format_day_sleep_markdown,
    format_week_readiness_markdown,
    format_week_sleep_markdown,
)


def _fake_sleep(day: str, *, hrv=42, rhr=52, total=25500, eff=89,
                deep=4500, rem=6200, latency=720,
                start="T22:48:00-04:00", end="T06:42:00-04:00") -> dict:
    return {
        "id": f"id-{day}",
        "day": day,
        "type": "long_sleep",
        "average_hrv": hrv,
        "lowest_heart_rate": rhr,
        "total_sleep_duration": total,
        "efficiency": eff,
        "deep_sleep_duration": deep,
        "rem_sleep_duration": rem,
        "latency": latency,
        "bedtime_start": f"{day}{start}",
        "bedtime_end": f"{day}{end}",
        "average_heart_rate": 58,
        "average_breath": 14.2,
        "restless_periods": 7,
    }


def _fake_daily(day: str, score=82) -> dict:
    return {
        "id": f"daily-{day}",
        "day": day,
        "score": score,
        "contributors": {
            "deep_sleep": 80,
            "efficiency": 90,
            "latency": 75,
            "rem_sleep": 85,
            "restfulness": 70,
            "timing": 88,
            "total_sleep": 84,
        },
    }


def _fake_readiness(day: str) -> dict:
    return {
        "id": f"readiness-{day}",
        "day": day,
        "score": 78,
        "temperature_deviation": -0.12,
        "temperature_trend_deviation": 0.05,
        "contributors": {
            "activity_balance": 75,
            "body_temperature": 90,
            "hrv_balance": 82,
            "previous_day_activity": 80,
            "previous_night": 85,
            "recovery_index": 88,
            "resting_heart_rate": 91,
            "sleep_balance": 84,
        },
    }


def check_week_sleep() -> None:
    sleep = [_fake_sleep("2026-05-08"), _fake_sleep("2026-05-09", hrv=38, rhr=54)]
    # Include a `late_nap` that must be filtered out:
    sleep.append({**_fake_sleep("2026-05-08"), "type": "late_nap", "id": "nap-1"})
    daily = [_fake_daily("2026-05-08"), _fake_daily("2026-05-09", score=80)]

    out = format_week_sleep_markdown(sleep, daily, "2026-05-08", "2026-05-09")
    lines = out.splitlines()
    assert lines[0].startswith("| Date "), f"header missing: {lines[0]!r}"
    assert lines[1].startswith("|------"), f"separator missing: {lines[1]!r}"
    assert len([ln for ln in lines if ln.startswith("| 2026-")]) == 2, (
        f"expected 2 data rows, got: {out}"
    )
    print("✓ format_week_sleep_markdown — 2 data rows, late_nap filtered")
    print(out)
    print()


def check_week_sleep_empty() -> None:
    out = format_week_sleep_markdown([], [], "2026-05-08", "2026-05-09")
    assert out == "_No sleep data in range._", f"unexpected: {out!r}"
    print("✓ format_week_sleep_markdown — empty placeholder")


def check_day_sleep() -> None:
    sleep = _fake_sleep("2026-05-09")
    daily = _fake_daily("2026-05-09")
    out = format_day_sleep_markdown(sleep, daily)
    assert "| 2026-05-09 |" in out, f"row missing: {out}"
    assert "**Breakdown:**" in out, f"breakdown missing: {out}"
    print("✓ format_day_sleep_markdown — row + breakdown present")
    print(out)
    print()


def check_week_readiness() -> None:
    records = [_fake_readiness("2026-05-08"), _fake_readiness("2026-05-09")]
    out = format_week_readiness_markdown(records)
    lines = out.splitlines()
    assert lines[0].startswith("| Date | Readiness "), f"header: {lines[0]!r}"
    assert len([ln for ln in lines if ln.startswith("| 2026-")]) == 2
    assert "-0.12°C" in out, f"temp dev format: {out}"
    print("✓ format_week_readiness_markdown — 2 rows, formatted")
    print(out)
    print()


def check_readiness_empty() -> None:
    assert format_week_readiness_markdown([]) == "_No readiness data in range._"
    print("✓ format_week_readiness_markdown — empty placeholder")


def main() -> int:
    check_week_sleep()
    check_week_sleep_empty()
    check_day_sleep()
    check_week_readiness()
    check_readiness_empty()
    print()
    print("All formatter checks passed ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())

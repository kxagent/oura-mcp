"""Pure formatters — JSON records → markdown tables. No I/O."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from .config import SLEEP_BUFFER_DAYS


# ---- range expansion --------------------------------------------------------


def _expand_range(
    start: str, end: str, buffer_days: int = SLEEP_BUFFER_DAYS
) -> tuple[str, str]:
    """Expand ISO date range by ±buffer_days (default ±1) for /sleep over-fetch."""
    s = date.fromisoformat(start) - timedelta(days=buffer_days)
    e = date.fromisoformat(end) + timedelta(days=buffer_days)
    return s.isoformat(), e.isoformat()


# ---- sleep join -------------------------------------------------------------


def _join_sleep_data(
    sleep_records: list[dict[str, Any]],
    daily_records: list[dict[str, Any]],
    target_start: str,
    target_end: str,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Filter sleep_records to long_sleep only, target-range only, then join by `day`.

    Returns dict keyed by ISO date string → {"sleep": ..., "daily": ...}.
    Consumer iterates sorted(keys()) for oldest-to-newest ordering.
    """
    start_d = date.fromisoformat(target_start)
    end_d = date.fromisoformat(target_end)

    sleep_by_day: dict[str, dict[str, Any]] = {}
    for rec in sleep_records:
        if rec.get("type") != "long_sleep":
            continue
        day_str = rec.get("day")
        if not day_str:
            continue
        try:
            d = date.fromisoformat(day_str)
        except ValueError:
            continue
        if not (start_d <= d <= end_d):
            continue
        # If multiple long_sleep records share a day (rare), keep the first.
        sleep_by_day.setdefault(day_str, rec)

    daily_by_day: dict[str, dict[str, Any]] = {
        rec["day"]: rec for rec in daily_records if rec.get("day")
    }

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for day_str, sleep in sleep_by_day.items():
        out[day_str] = {
            "sleep": sleep,
            "daily": daily_by_day.get(day_str, {}),
        }
    return out


# ---- value formatters -------------------------------------------------------


def _fmt_duration(seconds: int | float | None) -> str:
    """Convert seconds to 'Xh Ym' or 'Ym' (h==0). None → '—'."""
    if seconds is None:
        return "—"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m = rem // 60
    if h == 0:
        return f"{m}m"
    return f"{h}h {m}m"


def _fmt_time(iso_dt: str | None) -> str:
    """ISO datetime → '1:48 AM'. None → '—'."""
    if not iso_dt:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_dt)
    except ValueError:
        return "—"
    # %-I is non-portable to Windows; we're on Linux so it's fine.
    try:
        return dt.strftime("%-I:%M %p")
    except ValueError:
        # Fallback for platforms without %-I
        return dt.strftime("%I:%M %p").lstrip("0")


def _fmt_pct(num: int | float | None, denom: int | float | None) -> str:
    """Return 'X%' or '—' if num/denom missing or denom is zero."""
    if num is None or denom is None or denom == 0:
        return "—"
    return f"{round(100 * num / denom)}%"


_MD_ESCAPE = re.compile(r"[`\[\]<>|]|^[#\-*]")


def _md_escape(s: str | None) -> str:
    """Strip markdown-injection chars from free-text fields."""
    if s is None:
        return "—"
    return _MD_ESCAPE.sub("", str(s)).strip()


# ---- table builders ---------------------------------------------------------


_SLEEP_HEADER = (
    "| Date | Score | HRV | RHR | Total | Eff% | Deep | REM | Latency | Bed→Wake |"
)
_SLEEP_SEP = "|------|-------|-----|-----|-------|------|------|-----|---------|----------|"

_READINESS_HEADER = "| Date | Readiness | Temp Dev | Temp Trend | Recovery Index |"
_READINESS_SEP = "|------|-----------|----------|------------|----------------|"


def _sleep_row(day: str, sleep: dict[str, Any], daily: dict[str, Any]) -> str:
    total = sleep.get("total_sleep_duration")
    deep = sleep.get("deep_sleep_duration")
    rem = sleep.get("rem_sleep_duration")
    latency = sleep.get("latency")
    latency_str = "—" if latency is None else f"{int(latency) // 60}m"
    hrv = sleep.get("average_hrv")
    hrv_str = "—" if hrv is None else f"{hrv}ms"
    eff = sleep.get("efficiency")
    eff_str = "—" if eff is None else f"{eff}%"
    return (
        f"| {day} "
        f"| {daily.get('score', '—')} "
        f"| {hrv_str} "
        f"| {sleep.get('lowest_heart_rate', '—')} "
        f"| {_fmt_duration(total)} "
        f"| {eff_str} "
        f"| {_fmt_duration(deep)} / {_fmt_pct(deep, total)} "
        f"| {_fmt_duration(rem)} / {_fmt_pct(rem, total)} "
        f"| {latency_str} "
        f"| {_fmt_time(sleep.get('bedtime_start'))} → {_fmt_time(sleep.get('bedtime_end'))} |"
    )


def format_week_sleep_markdown(
    sleep_records: list[dict[str, Any]],
    daily_records: list[dict[str, Any]],
    start: str,
    end: str,
) -> str:
    """Build the wide weekly sleep table.

    sleep_records may be over-fetched (±buffer). This function filters by
    target [start, end] and `type == long_sleep`.
    """
    joined = _join_sleep_data(sleep_records, daily_records, start, end)
    if not joined:
        return "_No sleep data in range._"
    rows = [_sleep_row(d, joined[d]["sleep"], joined[d]["daily"]) for d in sorted(joined)]
    return "\n".join([_SLEEP_HEADER, _SLEEP_SEP, *rows])


def format_day_sleep_markdown(
    sleep_record: dict[str, Any], daily_record: dict[str, Any]
) -> str:
    """Single-day deep dive: row + Breakdown line."""
    day = sleep_record.get("day", "—")
    row = _sleep_row(day, sleep_record, daily_record or {})
    table = "\n".join([_SLEEP_HEADER, _SLEEP_SEP, row])

    avg_hr = sleep_record.get("average_heart_rate")
    avg_breath = sleep_record.get("average_breath")
    restless = sleep_record.get("restless_periods")
    contributors = (daily_record or {}).get("contributors") or {}
    contrib_str = ", ".join(
        f"{_md_escape(k)}={v}" for k, v in sorted(contributors.items())
    )
    breakdown = (
        f"**Breakdown:** avg HR {avg_hr}, avg breath {avg_breath}, "
        f"restless periods {restless}. "
        f"Contributors: {contrib_str or '—'}"
    )
    return f"{table}\n\n{breakdown}"


def format_week_readiness_markdown(
    readiness_records: list[dict[str, Any]],
) -> str:
    """Build the weekly readiness table from /daily_readiness records."""
    if not readiness_records:
        return "_No readiness data in range._"
    rows = []
    for rec in sorted(readiness_records, key=lambda r: r.get("day", "")):
        day = rec.get("day", "—")
        score = rec.get("score", "—")
        td = rec.get("temperature_deviation")
        tt = rec.get("temperature_trend_deviation")
        td_str = "—" if td is None else f"{td:+.2f}°C"
        tt_str = "—" if tt is None else f"{tt:+.2f}°C"
        recovery = (rec.get("contributors") or {}).get("recovery_index", "—")
        rows.append(
            f"| {day} | {score} | {td_str} | {tt_str} | {recovery} |"
        )
    return "\n".join([_READINESS_HEADER, _READINESS_SEP, *rows])

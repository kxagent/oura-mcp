# Oura API Patterns

**Oura-specific quirks codified for future maintenance.**

---

## Endpoints (v2)

| Endpoint | Returns | Used by |
|---|---|---|
| `/v2/usercollection/sleep` | Per-sleep-period records (long_sleep, late_nap, etc.) | `get_week_sleep`, `get_day_sleep` |
| `/v2/usercollection/daily_sleep` | One record per day with `score` + `contributors` | both sleep tools |
| `/v2/usercollection/daily_readiness` | One record per day with `score`, `temperature_deviation`, `temperature_trend_deviation`, `contributors.recovery_index` | `get_week_readiness` |

All accept `start_date` and `end_date` as ISO `YYYY-MM-DD` query params and return `{"data": [...], "next_token": null}`.

## ±1-Day Sleep Buffer (CRITICAL)

**The bug this prevents:** Oura's `/sleep` endpoint filters records by `bedtime_start`, not by the logical `day` field. A sleep period starting 23:30 May 8 has `bedtime_start = "2026-05-08T23:30..."` but `day = "2026-05-09"`. Querying `start_date=2026-05-09&end_date=2026-05-09` misses this record.

**The fix:** expand the API query by ±1 day, then filter in-memory by the `day` field:

```python
SLEEP_BUFFER_DAYS = 1

def _expand_range(start, end, buffer_days=SLEEP_BUFFER_DAYS):
    s = date.fromisoformat(start) - timedelta(days=buffer_days)
    e = date.fromisoformat(end) + timedelta(days=buffer_days)
    return s.isoformat(), e.isoformat()

# In tool body:
buf_start, buf_end = _expand_range(start, end)
sleep_records = await client.get_sleep(buf_start, buf_end)  # over-fetch
# Then filter in formatters._join_sleep_data by record["day"] in [start, end]
```

This applies to ALL `/sleep` queries. `/daily_sleep` and `/daily_readiness` are keyed correctly by `day` server-side and need no buffer.

## Sleep Type Filtering

The `/sleep` response includes a `type` field. Possible values:

| Type | Meaning | Include? |
|---|---|---|
| `long_sleep` | Primary overnight sleep | ✅ YES |
| `late_nap` | Daytime nap | ❌ NO |
| `sleep` | Short sleep period | ❌ NO |
| `rest` | False-positive (no actual sleep detected) | ❌ NO |
| `deleted` | User-removed in app | ❌ NO |

Filter is `record["type"] == "long_sleep"` only. All other types are skipped silently.

## Refresh Token Rotation

**Oura's auth docs are explicit:** "The refresh token is single-use, meaning it is invalidated after being used."

**Implication for our client:**
- Every successful refresh response includes a NEW `refresh_token`. Always overwrite.
- If the response omits `refresh_token`, that's an error condition (Oura's contract is broken). Raise.
- The old refresh_token is dead the moment it was used. Never preserve it.

**Generic OAuth2 RFC 6749 §6 leaves rotation optional. RFC 9700 §2.2.2 makes it required for public clients. Oura sits on the strict end.**

## 401 Handling

`401 Unauthorized` from the token endpoint means the refresh_token itself is dead (expired, revoked, or invalidated by app re-authorization). The recovery is user-driven re-auth, not retry. Raise this exact error message verbatim — it appears inside Claude Desktop tool output:

```python
raise RuntimeError(
    "Refresh token expired or revoked. "
    "Run `oura-auth` in WSL to re-authenticate, then retry."
)
```

## 429 Rate Limiting

Oura's documented rate limit: 5,000 requests per 5 minutes. Tyler is one user — we should never hit this. But defensive:

1. On 429, check `Retry-After` header.
2. If present and integer-seconds: sleep that many seconds.
3. If present and HTTP-date: parse via `email.utils.parsedate_to_datetime`, sleep until then.
4. If absent: exponential backoff 2s → 4s → 8s.
5. Max 3 retries. Fourth 429 raises.

## httpx Timeouts (granular)

A single blanket 30s timeout lets a slow-connect hang. Use:

```python
HTTPX_TIMEOUT = httpx.Timeout(
    connect=5.0,   # TCP handshake + TLS
    read=30.0,     # response body
    write=10.0,    # request body
    pool=5.0,      # connection-pool acquire
)
```

Applied to ALL httpx calls (refresh AND data fetch), not just refresh.

## Output Sanitization

Some Oura response fields are free-text and could in theory contain markdown injection:

- `contributors` dict values (scores 0-100, but the keys are user-influenced via app settings in some Oura builds)
- Workout `comment` field (v2 — not yet exposed in v1)
- Tag `text` field (v2 — not exposed)

For v1 (sleep + readiness only), no free-text fields surface in our output. **Future-proof:** the `_md_escape(s)` helper in `formatters.py` strips backticks, `[`, `]`, `<`, `>`, leading `#`/`-`/`*`/`|` and gets applied to any user-controllable string entering the markdown table.

## DrvFs Guard

`~/.config/oura-mcp/` MUST be on ext4. WSL2's DrvFs (`/mnt/c/`, `/mnt/d/`) silently ignores `chmod 0600` — files appear 0777 regardless. Microsoft Learn documents this.

Check at startup:

```python
def _on_drvfs(path: Path) -> bool:
    resolved = path.resolve()
    return str(resolved).startswith("/mnt/")
```

If `_on_drvfs(CONFIG_DIR)`: refuse to start with a clear error. Tyler can move tokens to ext4 (`~/.config/oura-mcp/`) and retry.

## Field Mapping Reference

### `/sleep` record → formatter columns

| API field | Column | Format |
|---|---|---|
| `average_hrv` | HRV | `f"{v}ms"` |
| `lowest_heart_rate` | RHR | int |
| `total_sleep_duration` | Total | `_fmt_duration` (seconds → "1h 53m") |
| `efficiency` | Eff% | `f"{v}%"` |
| `deep_sleep_duration` | Deep | `f"{_fmt_duration(d)} / {_fmt_pct(d, total)}"` |
| `rem_sleep_duration` | REM | same shape |
| `latency` | Latency | `f"{v // 60}m"` |
| `bedtime_start` | Bed→Wake start | `_fmt_time` → "10:48 PM" |
| `bedtime_end` | Bed→Wake end | `_fmt_time` → "6:42 AM" |
| `average_heart_rate` | (day detail only) | int |
| `average_breath` | (day detail only) | float |
| `restless_periods` | (day detail only) | int |

### `/daily_sleep` record → formatter

| API field | Column | Format |
|---|---|---|
| `score` | Score | int |
| `contributors` | (day detail only) | dict, markdown-escaped |
| `day` | Date | ISO YYYY-MM-DD (also the join key) |

### `/daily_readiness` record → formatter

| API field | Column | Format |
|---|---|---|
| `score` | Readiness | int |
| `temperature_deviation` | Temp Dev | `f"{v:+.2f}°C"` |
| `temperature_trend_deviation` | Temp Trend | `f"{v:+.2f}°C"` |
| `contributors.recovery_index` | Recovery Index | int |

## Cross-Reference

- `tech-stack.md` — locked dependency floors, build conventions, security posture
- `~/.claude/rules/asset-router-safety.md` — for future v2 if direct-write to 1000xshred trackers becomes scope
- Oura API docs: https://cloud.ouraring.com/v2/docs
- Oura auth docs: https://cloud.ouraring.com/docs/authentication

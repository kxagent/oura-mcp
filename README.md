# oura-mcp

Personal Python MCP server bridging the Oura Ring API to Claude Desktop on Windows. Runs in WSL2 over stdio, OR installed directly on Windows-native Python.

**Windows-native install:** see `docs/windows-install.md`. This is Tyler's chosen runtime as of 2026-05-17 — Claude Desktop calls the venv'd `oura-mcp.exe` directly with no WSL bridge. The rest of this README documents the WSL2 install for reference.

---

## 1. What it does

Exposes **three tools** over the MCP stdio protocol:

| Tool | Returns |
|---|---|
| `get_week_sleep(end_date?)` | Markdown table of last 7 days: `Date \| Score \| HRV \| RHR \| Total \| Eff% \| Deep \| REM \| Latency \| Bed→Wake`. Filters to `long_sleep` only with ±1-day buffer to capture overnight sleeps. |
| `get_day_sleep(date)` | Single-day deep dive: same row format + `Breakdown` line with avg HR, breath rate, restless periods, and the daily score contributors dict. |
| `get_week_readiness(end_date?)` | Markdown table: `Date \| Readiness \| Temp Dev \| Temp Trend \| Recovery Index`. |

Output is markdown intended for paste into Tyler's 1000xshred daily tracker.

---

## 2. Oura app registration

Pre-existing app at https://cloud.ouraring.com/oauth/applications.

Required configuration in the Oura developer console:

- **Redirect URI:** `http://127.0.0.1:8765/callback` (exactly — fixed port, loopback IP, RFC 8252 §8.3)
- **Scopes granted:** `daily` (covers sleep + activity + readiness summaries)

Client ID + secret are stored at:
- `~/.claude/private/oura-client-id.txt`
- `~/.claude/private/oura-client-secret.txt`

---

## 3. Install

```bash
cd ~/dev/oura-mcp
python3 -m venv .venv
.venv/bin/pip install -e .
```

System Python on this WSL is 3.12.3. PEP 668 is active (`EXTERNALLY-MANAGED`); the venv is required. `pipx` is not installed.

---

## 4. Optional: browser-open helper

```bash
sudo apt install wslu   # provides `wslview` for auto-open on Windows
```

Without `wslu`, `oura-auth` falls back to printing the URL for copy-paste into a Windows browser. Both paths work.

---

## 5. ~/.bashrc additions (paste manually)

Add to `~/.bashrc`:

```bash
export OURA_CLIENT_ID="$(cat ~/.claude/private/oura-client-id.txt 2>/dev/null)"
export OURA_CLIENT_SECRET="$(cat ~/.claude/private/oura-client-secret.txt 2>/dev/null)"
export PATH="$HOME/dev/oura-mcp/.venv/bin:$PATH"
```

Then `source ~/.bashrc`.

Sourcing from `~/.claude/private/` keeps the real secret values out of `~/.bashrc` on disk — only the `cat` commands persist.

---

## 6. Run `oura-auth` (one time)

```bash
oura-auth
```

Expected:
1. Script prints the authorization URL.
2. Browser opens (or copy-paste URL into Windows browser).
3. Oura consent screen.
4. Redirect to `http://127.0.0.1:8765/callback`.
5. "oura-mcp: authenticated ✅" page.
6. Tokens saved to `~/.config/oura-mcp/tokens.json` with mode 0600.

---

## 7. Verify

```bash
# Pure unit test (no network, no auth required):
.venv/bin/python scripts/test_formatters.py

# Real-data smoke test (requires env + completed auth):
.venv/bin/python scripts/test_local.py
```

`test_local.py` pulls last 7 days of sleep + readiness and prints record counts plus formatted tables.

---

## 8. Claude Desktop config (Windows)

Edit `%APPDATA%\Claude\claude_desktop_config.json` and add:

```json
{
  "mcpServers": {
    "oura": {
      "command": "wsl.exe",
      "args": ["-e", "bash", "-ic", "/home/kxdev/dev/oura-mcp/.venv/bin/oura-mcp"]
    }
  }
}
```

**Why `bash -ic`:** `-i` (interactive) is what sources `~/.bashrc`. `-l` (login) sources `~/.profile` / `~/.bash_profile`, which is NOT where the env vars live. Community-confirmed via DesktopCommanderMCP issue #10.

**Why the explicit venv path:** the `oura-mcp` console script is in `.venv/bin/`; `~/.bashrc` step 5 adds it to PATH but the explicit path is belt-and-suspenders.

**Why no `env:` block:** env-var propagation through `wsl.exe` is unreliable; `~/.bashrc` inheritance via `-i` is the documented working path.

---

## 9. Restart Claude Desktop fully

**Quit from the system tray icon — not just close the window.** Then test with:

> "Use the oura MCP to pull my last 7 days of sleep"

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| Claude Desktop doesn't see the server | Check `%APPDATA%\Claude\logs\mcp*.log` on Windows |
| `wsl.exe: command not found` (rare) | WSL not in Windows PATH — reinstall WSL |
| `oura-mcp: command not found` in WSL | Confirm `~/dev/oura-mcp/.venv/bin/oura-mcp` exists; the JSON config has the explicit path so this should not happen |
| `❌ Refresh token expired or revoked` | Rerun `oura-auth` to re-authenticate |
| `❌ Refusing to write tokens ... WSL DrvFs` | Token dir is on `/mnt/c/`; move to ext4 (`~/.config/oura-mcp/`) |
| `Address already in use` on auth | Another process bound to port 8765. Either kill it (`ss -tlnp | grep 8765`) or rerun — the flow falls back to ephemeral and warns if Oura's registered URI won't match |
| `Connection refused on 127.0.0.1:8765` (from Windows browser) | Default WSL2 NAT mode forwards localhost. If you've switched to mirrored mode (`.wslconfig` `networkingMode=mirrored`), behavior differs (microsoft/WSL #11740). Revert to NAT or update the redirect URI |

---

## 11. Security posture

- **Tokens:** 0600 file, 0700 directory, `umask 0o077` before write, atomic replace via tmp + fsync + `os.replace`
- **DrvFs guard:** server refuses to start if `~/.config/oura-mcp/` is on `/mnt/*` (WSL DrvFs silently ignores chmod)
- **Refresh-token rotation:** always overwritten from response (Oura uses single-use refresh tokens per their auth docs)
- **PKCE (S256):** required per RFC 9700 §2.1.1
- **State CSRF:** `secrets.token_urlsafe(32)` → constant-time compare via `hmac.compare_digest`
- **Log redaction:** `RedactingFilter` strips `Bearer …`, `*_token`, `code=` from every record before emission
- **Output sanitization:** `_md_escape` strips backticks, brackets, leading markdown chars from free-text Oura fields

**Trust boundary:** You must trust (a) this code, (b) the Oura API not to return hostile content, (c) Claude Desktop to render markdown safely.

**Out of scope for this personal tool:** encryption at rest (single-user WSL2 with full-disk encryption), DPoP, audit log to SIEM, concurrent-request refresh-locking.

---

## 12. Field mapping reference

### `/sleep` (long_sleep records, filtered + buffered ±1 day)

| API field | Column | Format |
|---|---|---|
| `day` | Date | `YYYY-MM-DD` (join key) |
| `average_hrv` | HRV | `f"{v}ms"` |
| `lowest_heart_rate` | RHR | int |
| `total_sleep_duration` | Total | seconds → `"1h 53m"` |
| `efficiency` | Eff% | `f"{v}%"` |
| `deep_sleep_duration` | Deep | duration + percentage of total |
| `rem_sleep_duration` | REM | duration + percentage of total |
| `latency` | Latency | `f"{v // 60}m"` |
| `bedtime_start` + `bedtime_end` | Bed→Wake | `"10:48 PM → 6:42 AM"` |
| `average_heart_rate` | Day detail Breakdown | int |
| `average_breath` | Day detail Breakdown | float |
| `restless_periods` | Day detail Breakdown | int |

### `/daily_sleep`

| API field | Column |
|---|---|
| `score` | Score |
| `contributors` | Day detail Breakdown only |

### `/daily_readiness`

| API field | Column | Format |
|---|---|---|
| `score` | Readiness | int |
| `temperature_deviation` | Temp Dev | `f"{v:+.2f}°C"` |
| `temperature_trend_deviation` | Temp Trend | `f"{v:+.2f}°C"` |
| `contributors.recovery_index` | Recovery Index | int |

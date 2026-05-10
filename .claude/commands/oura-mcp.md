---
description: Activate oura-mcp dashboard — Oura Ring data bridge for Claude Desktop
---

# oura-mcp

**Activate the oura-mcp project agent.**

## Dashboard

- **Repository:** `/home/kxdev/dev/oura-mcp`
- **Remote:** https://github.com/tyleryouk/oura-mcp (private)
- **Runtime:** stdio MCP server, Python 3.12 in `.venv/`, invoked from Claude Desktop via `wsl.exe`
- **Token storage:** `~/.config/oura-mcp/tokens.json` (0600)

## Load Context

1. Read `.claude/CLAUDE.md`
2. List `.claude/rules/` (tech-stack.md, api-patterns.md)
3. Check `git status` for dirty state or unpushed commits
4. Check `git log --oneline -5` for recent activity
5. Check `.venv/` exists and `.venv/bin/oura-mcp --help` succeeds (or report install drift)
6. Check `~/.config/oura-mcp/tokens.json` exists and is 0600 (report if auth not yet completed)

## Report

```
oura-mcp dashboard
━━━━━━━━━━━━━━━━━━━━━━━━━
Repository: /home/kxdev/dev/oura-mcp
Remote:     github.com/tyleryouk/oura-mcp (private)
Status:     {clean | dirty | unpushed}
Recent:     {last commit}
venv:       {present | MISSING — run python3 -m venv .venv && .venv/bin/pip install -e .}
auth:       {tokens present (0600) | NOT AUTHED — run oura-auth}
Tools:      get_week_sleep, get_day_sleep, get_week_readiness
━━━━━━━━━━━━━━━━━━━━━━━━━
```

## Available Commands (all repo-local)

- `/oura-mcp` — this dashboard
- `oura-auth` (CLI binary, run inside WSL) — one-time OAuth browser dance
- `oura-mcp` (CLI binary) — the MCP stdio server itself; Claude Desktop spawns this

## Tyler's Manual Touchpoints

These cannot be automated from WSL:

1. **Oura developer console:** verify redirect URI is `http://127.0.0.1:8765/callback` at https://cloud.ouraring.com/oauth/applications
2. **~/.bashrc:** paste the three export lines (OURA_CLIENT_ID, OURA_CLIENT_SECRET, PATH)
3. **Run `oura-auth`:** browser dance → tokens saved
4. **Windows Claude Desktop config:** `%APPDATA%\Claude\claude_desktop_config.json` — paste the `mcpServers.oura` block
5. **Restart Claude Desktop fully** (quit from system tray, not close window)

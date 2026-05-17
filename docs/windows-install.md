# Windows-Native Install

How to install and run oura-mcp directly on Windows (no WSL bridge). The same code that ships in WSL2 runs unmodified on Windows-native Python — the only WSL-specific behavior (DrvFs guard) is automatically skipped on Windows.

This is Tyler's chosen path per the 2026-05-17 integration decision. The WSL2 install in the main README still works as an alternative.

---

## 1. Prerequisites

- **Windows 11** (Tyler's machine).
- **Python 3.10 or newer.** Confirm with `python --version` in PowerShell. If not installed, get it from `python.org` and check "Add Python to PATH" during install.
- **Git for Windows** (already installed for the GitHub MCP setup).
- **Claude Desktop** (MSIX/Store install — what Tyler has).
- **Existing Oura developer-console app** at https://cloud.ouraring.com/oauth/applications. **Redirect URI must include** `http://127.0.0.1:8765/callback`. If you previously only registered the WSL redirect, it's the same URI — works on Windows loopback identically.

---

## 2. Clone the repo

```powershell
cd $env:USERPROFILE
git clone https://github.com/tyleryouk/oura-mcp.git
cd oura-mcp
```

The repo lives at `C:\Users\ethde\oura-mcp\` after this step.

---

## 3. Create a venv and install

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

If PowerShell blocks `Activate.ps1` with a script-execution-policy error, run:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

Then re-run the activate command.

After install, two console scripts exist:

```powershell
.venv\Scripts\oura-mcp.exe
.venv\Scripts\oura-auth.exe
```

---

## 4. Store OAuth credentials

The server reads `OURA_CLIENT_ID` and `OURA_CLIENT_SECRET` from environment variables.

**Recommended:** add user-scope env vars via PowerShell (one-time):

```powershell
$ClientId = Get-Content -Raw "$env:USERPROFILE\.oura\client-id.txt"
$ClientSecret = Get-Content -Raw "$env:USERPROFILE\.oura\client-secret.txt"
[Environment]::SetEnvironmentVariable("OURA_CLIENT_ID", $ClientId.Trim(), "User")
[Environment]::SetEnvironmentVariable("OURA_CLIENT_SECRET", $ClientSecret.Trim(), "User")
```

Before doing this, copy the secrets from WSL to Windows:

```powershell
# In WSL:
cp ~/.claude/private/oura-client-id.txt /mnt/c/Users/ethde/.oura/
cp ~/.claude/private/oura-client-secret.txt /mnt/c/Users/ethde/.oura/
icacls C:\Users\ethde\.oura /inheritance:r /grant:r "$env:USERNAME:F"
```

The `icacls` line strips inherited permissions and grants the secrets directory exclusively to the current Windows user.

**Verify the env vars are set:**

```powershell
[Environment]::GetEnvironmentVariable("OURA_CLIENT_ID", "User")
```

Open a **new** PowerShell window after setting them — the existing session doesn't pick up the new user-scope vars.

---

## 5. Run the one-time browser auth flow

```powershell
.venv\Scripts\oura-auth.exe
```

Expected output:
1. Prints `→ Redirect URI: http://127.0.0.1:8765/callback`
2. Prints the authorization URL.
3. Opens your default Windows browser to the Oura consent page.
4. After you click "Allow", redirects to the loopback callback.
5. Browser tab shows `oura-mcp: authenticated ✅`.
6. Console prints `✅ Tokens saved to C:\Users\ethde\.config\oura-mcp\tokens.json`.

If port 8765 is occupied, the flow falls back to an ephemeral port — but Oura's registered redirect URI won't match and auth fails. Free port 8765 (Resource Monitor → Network → Listening Ports) and rerun.

---

## 6. Token storage on Windows

Tokens land at `%USERPROFILE%\.config\oura-mcp\tokens.json`, exactly the same path layout the WSL version uses (`~/.config/oura-mcp/tokens.json`). `Path.home()` resolves correctly on both OSes.

**Protection model:** NTFS inherits ACLs from `%USERPROFILE%`, which is user-only by default. The POSIX `chmod 0600` calls in the codebase are no-ops on Windows (silently). If you have multiple Windows accounts on the same machine and want explicit hardening, run:

```powershell
icacls "$env:USERPROFILE\.config\oura-mcp" /inheritance:r /grant:r "$env:USERNAME:F"
icacls "$env:USERPROFILE\.config\oura-mcp\tokens.json" /inheritance:r /grant:r "$env:USERNAME:F"
```

---

## 7. Smoke test

```powershell
.venv\Scripts\python.exe scripts\test_local.py
```

Pulls the last 7 days of sleep + readiness, prints record counts plus a formatted preview. Confirms env vars, tokens, and API connectivity all line up before you wire Claude Desktop.

---

## 8. Claude Desktop config

Claude Desktop on Windows (MSIX/Store install) **does not read `%APPDATA%\Claude\claude_desktop_config.json`** despite what the in-app "Edit Config" button suggests. It reads from the MSIX virtualized path:

```
C:\Users\ethde\AppData\Local\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude-3p\claude_desktop_config.json
```

(This bug is documented in `~/dev/1000xshred/.claude/rules/github-mcp-setup.md` from the GitHub MCP debug session 2026-04-29.)

Open that file directly. **Merge** the `oura` entry into the existing `mcpServers` block — do not replace what's already there (the `github` MCP entry must stay):

```json
{
  "mcpServers": {
    "github": {
      "command": "C:\\Users\\ethde\\github-mcp-server.exe",
      "args": ["stdio"],
      "env": {
        "GITHUB_PERSONAL_ACCESS_TOKEN": "..."
      }
    },
    "oura": {
      "command": "C:\\Users\\ethde\\oura-mcp\\.venv\\Scripts\\oura-mcp.exe",
      "args": []
    }
  }
}
```

**Why no `env:` block:** the `OURA_CLIENT_ID` / `OURA_CLIENT_SECRET` user-scope env vars from §4 are inherited by every child process Claude Desktop spawns. Putting secrets in the JSON config would commit them to disk in cleartext.

**Why the explicit `.exe` path:** Claude Desktop's PATH at launch doesn't include the venv. Always use the absolute path to `oura-mcp.exe`.

---

## 9. Restart Claude Desktop fully

Right-click the system-tray Claude icon → **Quit**. Closing the window keeps the background process alive — that won't reload the config. After a full quit + relaunch, open a new chat and ask:

> Use the oura MCP to pull my last 7 days of sleep.

Expected: Claude calls `get_week_sleep`, gets back a markdown table, and renders it inline.

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `oura-mcp.exe: command not found` (in PowerShell) | Activate the venv first (`.venv\Scripts\Activate.ps1`) or use the absolute path |
| Claude Desktop logs show `spawn ... ENOENT` | Wrong path in JSON config — verify the `.exe` exists at the path you wrote |
| `❌ OURA_CLIENT_ID and OURA_CLIENT_SECRET must be set.` | User-scope env vars not propagated — open a NEW PowerShell window, recheck with `[Environment]::GetEnvironmentVariable("OURA_CLIENT_ID", "User")` |
| `❌ Refresh token expired or revoked.` | Run `.venv\Scripts\oura-auth.exe` again to re-auth |
| Browser opens but callback never fires | Port 8765 occupied. Free it, rerun. Or check Windows Firewall isn't blocking inbound to `127.0.0.1:8765` |
| `Address already in use` on port 8765 | Some other process bound it. `Get-NetTCPConnection -LocalPort 8765` shows owner. |
| Tokens written but Claude Desktop says "tool not found" | Confirm full quit-and-relaunch (system tray Quit, not window close) |
| Markdown rendered as raw text | Update Claude Desktop — markdown rendering in tool results is a 2026 feature |

Logs land at:

```
%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude-3p\logs\mcp-server-oura-*.log
```

---

## 11. Coexistence with the WSL install

Nothing stops you from keeping the WSL install running too — the OAuth app at `cloud.ouraring.com/oauth/applications` supports multiple loopback redirects, and the tokens are stored per-OS (WSL writes to ext4 `~/.config/oura-mcp/`; Windows writes to NTFS `%USERPROFILE%\.config\oura-mcp\`). They never collide.

For Tyler's chosen setup (Q1=port existing server, Q2=standalone Windows install per the 2026-05-17 decision), the Windows install is the only one Claude Desktop sees. The WSL install can stay around for `1000xshred` skill testing from inside WSL.

---

## 12. Cross-reference

- `README.md` — the WSL2 install (sibling path)
- `.claude/CLAUDE.md` — agent identity (this repo)
- `.claude/rules/tech-stack.md` — locked dependency floors (cross-platform)
- `.claude/rules/api-patterns.md` — Oura quirks (same regardless of OS)
- `~/dev/1000xshred/.claude/rules/github-mcp-setup.md` — MSIX config path bug reference
- `~/dev/1000xshred/.claude/skills/tracker/SKILL.md` — the downstream consumer

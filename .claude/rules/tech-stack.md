# Tech Stack

**Locked versions and architectural invariants for oura-mcp.**

---

## Language + Runtime

- **Python `>= 3.10`** (system Python on this WSL is 3.12.3)
- **Virtual environment** at `~/dev/oura-mcp/.venv/` — required because Ubuntu 24.04 has PEP 668 (`EXTERNALLY-MANAGED`) active. Never `pip install --break-system-packages`.
- `pipx` is NOT installed on this system. Use the project venv.

## Dependencies (locked floors)

| Package | Floor | Why |
|---|---|---|
| `mcp` | `>= 1.10.0` | FastMCP-stable era; current PyPI is 1.27.x. Floor matches the version where `@mcp.tool()` decorators are stable. |
| `httpx` | `>= 0.27.0` | Async client + granular `Timeout` API |
| `pydantic` | `>= 2.0.0` | v2 syntax for `BaseModel`, `Field(pattern=...)` |
| `python-dotenv` | `>= 1.0.0` | `.env` loading for local development |

Dev dependencies: `pytest>=7.0.0`, `pytest-asyncio>=0.21.0`, `ruff>=0.1.0`.

## Build System

- **`hatchling`** as the build backend (PEP 517/660 compliant)
- **src-layout:** `packages = ["src/oura_mcp"]` in `[tool.hatch.build.targets.wheel]`
- **Console scripts** registered in `[project.scripts]`:
  - `oura-mcp` → `oura_mcp.server:main`
  - `oura-auth` → `oura_mcp.auth_flow:main`

## MCP SDK Conventions

- **Use FastMCP**, not the low-level `mcp.server.Server`. FastMCP is the 2026 default per the python-sdk README.
- Decorator pattern: `@mcp.tool()` with type-hinted async functions; FastMCP generates inputSchema from annotations.
- Pydantic `Field(pattern=r"^\d{4}-\d{2}-\d{2}$")` constraints on date inputs (regex validation at the MCP layer, not in tool bodies).
- Tool bodies catch `RuntimeError` → `f"❌ {message}"` so Tyler sees recovery instructions inside Claude Desktop.
- `mcp.run()` defaults to stdio — no HTTP/SSE configuration. **Never add HTTP/SSE mode.**

## Authentication

- **OAuth2 authorization-code flow** with PKCE (S256). RFC 9700 §2.1.1.
- **No PAT auth.** Oura deprecated personal access tokens.
- **Refresh-token rotation:** Oura's tokens are single-use per their auth docs. Always overwrite from refresh response.
- **State CSRF:** `secrets.token_urlsafe(32)` (256-bit), validated with `hmac.compare_digest`.
- **Redirect URI:** `http://127.0.0.1:8765/callback` (loopback, fixed port for Oura UI compatibility). RFC 8252 §8.3 prefers `127.0.0.1` over `localhost`.
- Ephemeral-port fallback (`socket.bind(('127.0.0.1', 0))`) if 8765 is occupied at runtime.

## HTTP Client

- **`httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=30.0, write=10.0, pool=5.0))`** — granular timeouts, not a single blanket 30s.
- **429 handling:** honor `Retry-After` header if present (seconds or HTTP-date per RFC 7231 §7.1.3); else exponential backoff 2s → 4s → 8s, max 3 retries.
- **5xx on refresh:** retry once after 2s.

## Storage

- **XDG-compliant token path:** `~/.config/oura-mcp/tokens.json`.
- **Dir 0700, file 0600.** `os.umask(0o077)` before any write.
- **Atomic write:** write `tokens.json.tmp` → `os.fsync(fd)` → `os.replace(tmp, final)`. Survives crash mid-rotation.
- **DrvFs guard:** refuse to start if `~/.config/oura-mcp/` resolves to `/mnt/*`. WSL DrvFs silently ignores chmod 0600.

## Logging Hygiene

- `RedactingFilter(logging.Filter)` regex-strips `Bearer\s+\S+`, `"(access|refresh)_token"\s*:\s*"[^"]+"`, `code=\S+` from every record's `msg` + `args` before emission.
- Installed on root logger at process start in both `server.py` and `auth_flow.py`.
- Never `print()` token values. Never `logger.debug(response.json())` on token endpoint responses.

## Forbidden Patterns

- ❌ `pip install --break-system-packages` (use the venv)
- ❌ Long-lived PAT (Oura deprecated)
- ❌ HTTP/SSE transport (stdio only)
- ❌ `localhost` in redirect URI (use `127.0.0.1`)
- ❌ Preserving the old refresh_token if response omits one (Oura always returns a new one; missing = error)
- ❌ Token storage outside `~/.config/oura-mcp/` (no legacy `~/.oura-mcp/` path)
- ❌ Logging token values, refresh tokens, auth codes, or `Authorization` headers
- ❌ Committing `.env` or `tokens.json` (`.gitignore` covers both)

## Cross-Reference

- `api-patterns.md` — Oura-specific quirks (±1-day sleep buffer, type filter, 429 semantics, output sanitization)
- `~/.claude/rules/project-level-agents.md` — the 5-piece contract this repo satisfies
- `~/.claude/rules/permission-policy.md` — canonical bypass-permissions template used in `.claude/settings.json`

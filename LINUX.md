# Linux port (unofficial)

This branch ports **antigravity-gemini-mcp** from Windows-only to Linux/macOS,
using the **Antigravity CLI** (`agy`) instead of the Antigravity IDE.

Upstream: https://github.com/zz327455573/antigravity-gemini-mcp (v1.2.0)
Upstream is Windows-only by design: the gateway hardcodes
`%USERPROFILE%\.gemini\antigravity\daemon\hub_*.json` (written by the IDE daemon)
and routes tasks through `agentapi.bat` via `cmd /c`.

## How the port works

On Linux there is no Antigravity IDE, but `agy` ships an equivalent:

| Windows (upstream)              | Linux (this port)                                      |
|---------------------------------|--------------------------------------------------------|
| Antigravity IDE always open     | `agy server start` — shared CLI server (auto-started by the gateway) |
| `daemon/hub_*.json` (IDE hubs)  | `daemon/cli-server.json` (`port` + `csrfToken`)        |
| `bin/agentapi.bat` via `cmd /c` | `bin/agentapi` invoked directly (falls back to `agy agentapi`) |
| LS-RPC over IDE hub port        | Same LS-RPC endpoints on the shared server (`/healthz`, `GetAllCascadeTrajectories`, `SendUserCascadeMessage`, `CancelCascadeInvocation`, `GetCascadeModelConfigData`) |
| `conversations/*.db` + `brain/<cid>/.system_generated/logs/transcript.jsonl` | Identical layout — history/transcript reading ports unchanged |

Verified against `agy` 1.6.5: the shared CLI server answers every RPC the
gateway uses, `agentapi new-conversation` returns the same JSON envelope, and
task transcripts land in the same brain-directory layout.

Changes are confined to `server/gateway.py` (platform-aware paths, hub
discovery, agentapi invocation, `fast`/`strong` model-tier mapping for the CLI,
POSIX drive shortcuts, workspace-root defaults). `mcp_bridge.py` (OAuth 2.1 +
MCP layer) needed **no changes** — it is pure Python. Windows behavior is
preserved behind `IS_WINDOWS` branches.

## Setup (Linux)

Prereqs: `agy` on PATH and signed in (`agy login`), Python 3.9+, `cloudflared`
for the public HTTPS endpoint.

```bash
cd server
uv venv .venv --python 3.14          # or any real python3; see note below
uv pip install -r requirements.txt --python .venv/bin/python
python3 ../scripts/make_config.py    # writes config.json with a random auth_token
.venv/bin/python gateway.py          # binds 127.0.0.1:18900
```

> **venv note:** on machines where `python3` on PATH is a wrapper that injects
> site-packages from an active agent environment (e.g. Hermes's tool python),
> `python3 -m venv` produces a venv that only works inside that wrapper's
> environment — it will fail under systemd with `ModuleNotFoundError`. Prefer
> `uv venv`, or create the venv from a standalone interpreter binary and verify
> with `env -i .venv/bin/python -c "import uvicorn"`.

The gateway auto-starts the shared CLI server (`agy server start`) when it is
not running, so no separate step is needed.

Smoke tests:

```bash
.venv/bin/python ../scripts/smoke_test.py       # gateway API + a real dispatched task
.venv/bin/python ../scripts/mcp_oauth_test.py   # full OAuth 2.1 + MCP flow (Gemini's path)
```

## Public endpoint + Gemini connector

Gemini's cloud backend must reach `https://<host>/mcp` with a valid TLS cert.
Three options, best first:

### Option A — reuse the existing named tunnel (kaspar.casa)

This VM already runs a supervised named tunnel (`cloudflared-ubuntu-vm.service`,
currently `ubuntu-tui.kaspar.casa` → `127.0.0.1:7317`). Add a second hostname:

```bash
# 1. DNS route (uses the tunnel credentials already on this machine)
cloudflared tunnel route dns 27d65a09-7a12-4b1a-ad2c-e166126d4214 agy-mcp.kaspar.casa

# 2. add this ingress rule ABOVE the http_status:404 catch-all in ~/.cloudflared/config.yml:
#    - hostname: agy-mcp.kaspar.casa
#      service: http://127.0.0.1:18900

# 3. validate + restart
cloudflared tunnel --config ~/.cloudflared/config.yml ingress validate
systemctl --user restart cloudflared-ubuntu-vm
```

### Option B — Tailscale Funnel (stable URL, no domain work)

One-time enable for this node: https://login.tailscale.com/f/funnel?node=nzv1dUKn1221CNTRL
then:

```bash
tailscale funnel --bg 18900        # → https://ubuntu-cli.tail50d424.ts.net
```

### Option C — quick tunnel (test only; flaky from this network)

`cloudflared tunnel --url http://127.0.0.1:18900` — observed 2026-12-29: tunnel
connects but the trycloudflare.com hostname stays NXDOMAIN / edge 530 for many
minutes. URL changes on every restart anyway. Not recommended.

### Connect Gemini (all options)

1. Open **gemini.google.com** → Settings → **Connected Apps** → **Add a custom app**
2. Enter `https://<your-host>/mcp`
3. On the authorization page, enter the `auth_token***`server/config.json`
4. The connector syncs automatically to the Gemini mobile app.

## Keeping it running (Linux)

Example systemd **user** service (`~/.config/systemd/user/agy-gemini-mcp.service`):

```ini
[Unit]
Description=Antigravity Gemini MCP gateway (Linux port)
After=network-online.target

[Service]
WorkingDirectory=%h/Projects/infra/agy/antigravity-gemini-mcp/server
ExecStart=%h/Projects/infra/agy/antigravity-gemini-mcp/server/.venv/bin/python gateway.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now agy-gemini-mcp.service
loginctl enable-linger $USER   # keep it alive without an open session
```

For the tunnel, run a second user service with
`cloudflared tunnel run <name>` (named tunnel) or the `--url` quick-tunnel
command (test only).

## Notes & limits

- `workspace_roots` in `config.json` should point at real project dirs (e.g.
  `~/Projects`); `list_projects` merges live trajectories, historical conversation
  DBs, and those roots.
- Model tiers: MCP `fast`/`strong` map to CLI `flash`/`pro`; `default` omits
  `--model`. Model IDs from `/api/models` pass through unchanged.
- The shared CLI server hosts one language server for all conversations
  (Windows routes per IDE window via multiple hubs); `project_path` still
  constrains the agent via cwd + prompt constraint.
- Security is unchanged from upstream: bind to `127.0.0.1`, expose only through
  the HTTPS tunnel, keep `config.json`/`oauth_store.json` out of git (both are
  gitignored), and use a long random `auth_token`.
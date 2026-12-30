# Progress: Port antigravity-gemini-mcp (Glama) to run on this Linux VM via local agy CLI

Asked by Josh, started 2026-12-29 23:36Z by hermes.

Upstream: https://github.com/zz327455573/antigravity-gemini-mcp (v1.2.0, Windows-only:
hardcodes %USERPROFILE%\.gemini\antigravity\daemon\hub_*.json + agentapi.bat + Win32 watchdogs).
This VM has agy CLI 1.6.5 (~/.gemini/antigravity-cli) whose shared server (`agy server start`,
daemon/cli-server.json) exposes the same LS-RPC endpoints + agentapi — a drop-in hub replacement.
Working on branch `linux-port`.

## Steps

- [x] 2026-12-29 23:36Z (hermes) Clone upstream, create linux-port branch
- [x] 2026-12-29 23:40Z (hermes) Map Windows-specific code; verify shared CLI server answers every RPC the gateway uses (healthz, GetAllCascadeTrajectories, SendUserCascadeMessage, CancelCascadeInvocation, GetCascadeModelConfigData) + agentapi JSON envelope + transcript layout
- [x] 2026-12-29 23:52Z (hermes) Port gateway.py (platform paths, cli-server.json hub discovery + auto-start, direct agentapi, fast/strong→flash/pro model map, POSIX drives/roots); mcp_bridge.py needed zero changes
- [x] 2026-12-29 23:58Z (hermes) venv + deps + scripts/make_config.py (random auth_token, 127.0.0.1:18900, roots=~/Projects)
- [x] 2026-12-30 00:05Z (hermes) Local tests: smoke_test.py 9/9 (incl. real dispatched task w/ file creation, project_path routing verified); mcp_oauth_test.py 9/9 (discovery→register→PKCE→token→11 tools→tools/call→401 enforcement)
- [x] 2026-12-30 00:10Z (hermes) cloudflared quick tunnel up (proc_b925145eb601); public-HTTPS verification pending DNS propagation (NXDOMAIN from Cloudflare DoH at 00:09Z)
- [x] 2026-12-30 00:10Z (hermes) cloudflared quick tunnel attempted twice (quic + http2): tunnel
  registers at edge but hostname never publishes (NXDOMAIN via Cloudflare DoH + edge 530/1033) —
  the exact silent-tunnel failure upstream v1.2.0 works around; quick tunnels unreliable from this VM. Killed both.
- [x] 2026-12-30 00:25Z (hermes) Public-exposure options assessed; all need Josh's account action:
  (A) reuse his existing named tunnel cloudflared-ubuntu-vm.service (ubuntu-tui.kaspar.casa → :7317,
  supervised, config ~/.cloudflared/config.yml) — add agy-mcp hostname ingress; (B) Tailscale Funnel
  (needs one-time enable: https://login.tailscale.com/f/funnel?node=nzv1dUKn1221CNTRL); (C) quick
  tunnel (flaky, ephemeral). NOT touched: his live tunnel is his network config and he is away.
- [x] 2026-12-30 00:30Z (hermes) LINUX.md written (port rationale, setup, systemd unit, limits);
  scripts/: make_config.py, smoke_test.py, mcp_oauth_test.py
- [x] 2026-12-30 00:40Z (hermes) systemd user service agy-gemini-mcp.service installed + enabled;
  venv rebuilt with `uv` after discovering hermes-wrapper python3 makes non-isolated venvs
  (failed under systemd with ModuleNotFoundError; `env -i` import check now passes);
  both test suites re-run green against the service (9/9 + ALL PASS)
- [ ] ▶ Handoff to Josh: pick exposure option, add Gemini connector
  (gemini.google.com → Settings → Connected Apps → add https://<host>/mcp, authorize with
  server/config.json auth_token)

## Notes (continued)

- 2026-12-30 00:15Z (hermes) Discovered Josh's existing named tunnel: tunnel 27d65a09-7a12-4b1a-
  ad2c-e166126d4214, ingress ubuntu-tui.kaspar.casa → 127.0.0.1:7317, run by systemd user service
  cloudflared-ubuntu-vm.service. Cleanest prod path = add a second ingress hostname for :18900.
- 2026-12-30 00:18Z (hermes) `rm -rf ~/Projects/agy-port-test` (smoke-test artifact dir) was
  BLOCKED by approval gate (user away) — dir still exists; delete when Josh confirms.
- Gateway now runs under systemd user service agy-gemini-mcp.service (enabled, will survive
  session end; needs `loginctl enable-linger josh` to also survive reboots-without-login —
  Josh's call, not done).
- Smoke-test conversations left in agy history: port-test, linux-port-smoke, proj-path-test.

- 2026-12-29 23:36Z (hermes) Clarify timed out; chose Linux-port default since this VM has
  agy CLI and no Windows box was identified. Windows-setup walkthrough remains an option.
- Linux antigravity home = ~/.gemini/antigravity-cli (NOT ~/.gemini/antigravity — that's the
  Windows IDE dir the gateway hardcodes).
- Shared CLI server = Linux equivalent of the IDE hub: daemon/cli-server.json has port+csrfToken;
  gateway now auto-starts it (`agy server start`, 60s cooldown) when missing/dead.
- Keyring warning on `agy server start` (falls back to file token storage) — benign, auth ok.
- Task cwd semantics: agentapi runs with cwd=project dir; agent may still write under
  brain/<cid>/scratch when no project_path — project_path routing verified working.
- Quick-tunnel URL https://mothers-article-durham-dubai.trycloudflare.com registered+connected
  but DNS was NXDOMAIN at ~2min; quick tunnels can take minutes to propagate. URL changes on
  restart anyway — permanent use needs Josh's Cloudflare domain (named tunnel).
- Gateway running as background proc proc_2387feb7755b (port 18900). Not yet a systemd service —
  LINUX.md has the unit file ready for Josh to enable.
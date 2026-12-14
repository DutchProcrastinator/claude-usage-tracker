# HANDOFF.md

## Completed
- `6dde4b0`: added `haiku.py` (asks `claude -p --model haiku` for a haiku, appends to `data/haiku.jsonl`, exits 1 on failure). `dashboard.py` shows the latest haiku in a footer (`load_latest_haiku`, `haiku_html`, `HAIKU_CSS`). README documents the keepalive timer.
- Same feature pushed to `antigravity-usage-tracker` (agy needs a dummy `SSH_CONNECTION` env under systemd, else `agy -p` fails auth).
- Small-scripts host (`root@192.168.0.42`): added `claude-token-keepalive.timer` and `agy-token-keepalive.timer` (every 3h, system units in `/etc/systemd/system/`, not in the repo). Both run their repo's `haiku.py`. Repos in `/opt/` are owned by uid 1000, so pull with `git -c safe.directory=<path>`.
- Host token was refreshed by opening Claude there; tracker works again there.
- Verified: `tracker.py` exit 0, `dashboard.py --once` exit 0, footer renders on both host dashboards.

## Current State
- Working tree clean; `main` pushed through `6dde4b0` (this handoff commit follows).
- Unverified: whether the keepalive actually refreshes the OAuth token. Check `expiresAt` in `~/.claude/.credentials.json` on the host once it has under 3h left.
- `homelab-digest` on the host tries `codex,claude,agy` in order, so it does not reliably touch the Claude token.
- Port mismatch: `dashboard.py` defaults to 8766; README and CLAUDE.md say 8765.

## Next Step
- Resolve the port mismatch: `dashboard.py` (`DEFAULT_PORT`), `README.md`, `CLAUDE.md`.
- Confirm the keepalive refreshes the token (see above).

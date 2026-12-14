# CLAUDE.md

Handoff for a Claude agent. `AGENTS.md` holds the project rules; this file holds the context and current state.

## What this project is
A small Python 3 (standard library only) utility that records Claude usage-limit snapshots over time and charts them in a local dashboard. Public repo, GPL-3.0-or-later.

Two parts:
- `tracker.py` reads the OAuth token from `~/.claude/.credentials.json` (in memory only), calls `GET https://api.anthropic.com/api/oauth/usage` with header `anthropic-beta: oauth-2025-04-20`, and appends `{"timestamp": ..., "usage": {...}}` as one line to `data/claude_usage.jsonl`. `usage` holds only the `five_hour`, `seven_day`, `seven_day_opus`, and `seven_day_sonnet` windows. It exits 1 on token, network, or JSON errors.
- `dashboard.py` builds `dashboard.html` from `data/claude_usage.jsonl`, watches the file for changes, re-runs `tracker.py` every 120s (`--poll-interval`, 0 disables), and serves on port 8765 (port 8000 is rejected). Flags: `--once`, `--no-serve`, `--port`, `--interval`, `--poll-interval`. `snapshot_groups()` maps each Claude window into the group/bucket shape the chart uses.

`systemd/claude-usage-dashboard.service` runs `dashboard.py` as a user service. It is gitignored because its paths are machine-specific.

## Verified facts (2026-12-12)
- The endpoint returns 200. `utilization` and `utilization_precise` are percent used; `resets_at` is an ISO-8601 timestamp.
- The access token expires about 7 hours after issue. The refresh token lasts about 27 days.
- The tracker does not refresh the token. Claude Code owns refresh; when the access token has expired, the tracker exits 1 and asks the user to open Claude Code.

## Security rules
- Read the token only in memory. Never log, print, copy, or commit it.
- `data/`, `systemd/`, and `dashboard.html` are gitignored. Keep them that way: `dashboard.html` embeds usage numbers.
- Only the windows listed above are stored, so spend and account fields stay out of the log.

## Conventions (from AGENTS.md and DECISIONS.md)
- Python 3.10+, standard library only.
- Keep functions small, single-purpose, and documented.
- Never swallow errors silently. Log to stderr and exit non-zero.
- Keep snapshots as JSON Lines with ISO-8601 timestamps.

## Verification
- `python3 tracker.py` should exit 0 and append one line.
- `python3 dashboard.py --once` should exit 0 and report the snapshot count.
- Run both before any commit.

## Git and state
- Repo: `origin` is `https://github.com/DutchProcrastinator/claude-usage-tracker`, branch `main`.
- Commit small, atomic changes after verification, then push to `origin`.
- Keep `TASKS.md`, `DECISIONS.md`, `README.md`, and `HANDOFF.md` current. Keep `AGENTS.md` under 60 lines.
- Read `HANDOFF.md`, `TASKS.md`, and `DECISIONS.md` before exploring.

## Current state (as of 2026-12-12)
- Latest feature commit `6dde4b0` (keepalive haiku footer) is pushed to `origin/main`. See HANDOFF.md.
- The old agy history `data/usage.jsonl` was deleted on 2026-12-12.
- `haiku.py` (run by a 3h keepalive timer on the host) logs a haiku to `data/haiku.jsonl`; the dashboard footer shows the latest. See README.
- `tracker.py` also runs every 5 minutes from a user systemd timer (unit files in `systemd/`, gitignored; setup in README.md).

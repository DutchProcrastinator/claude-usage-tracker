# CLAUDE.md

Handoff for a Claude agent. The project already has `AGENTS.md`; this file adds the context a Claude-side version needs.

## What this project is
A small Python 3 (standard library only) utility that records usage-limit snapshots over time and charts them in a local dashboard.

Two parts exist today:
- `tracker.py` runs `agy usage --json` and appends `{"timestamp": ..., "usage": {...}}` as one line to `data/usage.jsonl`. It exits 1 on subprocess or JSON errors.
- `dashboard.py` builds `dashboard.html` from `data/usage.jsonl`, watches the file for changes, re-runs `tracker.py` every 300s (`--poll-interval`, 0 disables), and serves on port 8765 (port 8000 is rejected). Flags: `--once`, `--no-serve`, `--port`, `--interval`.
- `systemd/agy-usage-dashboard.service` runs `dashboard.py` as a user service. It is untracked.

## Goal for the Claude version
Track Claude usage the same way, with no extra login or configuration. The user's finding: Claude Code already stores an OAuth token at `~/.claude/.credentials.json`, and `GET https://api.anthropic.com/api/oauth/usage` returns usage. The planned version polls that endpoint every 2 minutes by default. Treat this as the design direction, not verified behavior. Confirm the endpoint's response shape and the token's expiry and refresh behavior before relying on them.

Suggested shape: a `claude_tracker.py` mirroring `tracker.py` (same JSONL format in a separate file, e.g. `data/claude_usage.jsonl`, so the two sources stay apart), plus dashboard support for it.

Security rules for this work:
- Read the token only in memory. Never log, print, copy, or commit it.
- `data/` is gitignored. Keep it that way.
- Do not commit or push the Claude version unless the user asks. The user plans to move it out of this folder.

## Conventions (from AGENTS.md and DECISIONS.md)
- Python 3.10+, standard library only (`subprocess`, `json`, `datetime`, `pathlib`, etc.).
- Keep functions small, single-purpose, and documented.
- Never swallow errors silently. Log to stderr or exit non-zero.
- Keep snapshots as JSON Lines with ISO-8601 timestamps.

## Verification
- `python3 tracker.py` (needs the `agy` CLI on PATH).
- `python3 dashboard.py --once` should exit 0 and report the snapshot count.
- Run these before any commit.

## Git and state
- Commit small, atomic changes after verification. Push to `origin` if a remote is configured.
- Keep `TASKS.md`, `DECISIONS.md`, `README.md`, and `HANDOFF.md` current. Keep `AGENTS.md` under 60 lines.
- Read `HANDOFF.md`, `TASKS.md`, and `DECISIONS.md` before exploring.

## Current state (as of 2026-12-12)
- `dashboard.py`, `dashboard.html` have uncommitted changes. `systemd/` is untracked.
- `data/usage.jsonl` has about 121 snapshots.
- `tracker.py` has no scheduler yet (TASKS.md: set up an hourly cron or systemd timer). The dashboard's built-in poller currently covers that.

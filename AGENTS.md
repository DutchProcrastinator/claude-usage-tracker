# AGENTS.md

A lightweight CLI/cron utility that polls Claude's usage endpoint with the OAuth token from Claude Code and appends timestamped snapshots to a local JSONL log, charted by `dashboard.py`.
Stack: Python 3 (standard library only).

## Cold-Start Rules
- Read `HANDOFF.md` (if present), `TASKS.md`, and `DECISIONS.md` before exploring or editing.

## Security Rules
- Read the OAuth token only in memory. Never log, print, copy, or commit it.
- Keep `data/` gitignored. Store only the usage windows (`tracker.WINDOW_KEYS`), not the full response.

## State-Sync Rules
- Verify scripts run cleanly before committing.
- Keep `TASKS.md`, `DECISIONS.md`, `README.md`, and `HANDOFF.md` current.
- Keep `AGENTS.md` strictly under 60 lines.

## Coding Standards
- Python 3.10+ using only the standard library.
- Keep functions small, single-purpose, and well-documented.
- Never swallow errors silently; log to stderr and exit non-zero on failure.

## Verification & Git Hygiene
- Test locally: `python3 tracker.py` and `python3 dashboard.py --once`.
- Make small, atomic commits after verified changes; push to `origin` when a remote is configured.

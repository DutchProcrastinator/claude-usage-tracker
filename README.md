# claude-usage-tracker

A lightweight utility that polls Claude's usage limits and appends timestamped snapshots to `data/claude_usage.jsonl`, with a local dashboard for charting them over time.

It reuses the OAuth token that Claude Code already stores in `~/.claude/.credentials.json`, so no extra login or configuration is needed.

## Tech Stack
- Python 3.10+ (standard library only)

## Usage
```bash
python3 tracker.py          # record one snapshot
python3 dashboard.py        # serve dashboard at http://127.0.0.1:8765/dashboard.html
python3 dashboard.py --once # rebuild dashboard.html and exit
```
`dashboard.py` also polls `tracker.py` every 120 seconds (`--poll-interval`, 0 disables).

If the token has expired, the tracker exits 1 and asks you to open Claude Code once to refresh it.

## Continuity Docs
See `AGENTS.md`, `TASKS.md`, `DECISIONS.md`, and `HANDOFF.md` for project state and conventions.

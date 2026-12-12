# HANDOFF.md

## Completed
- Deleted the old agy data `data/usage.jsonl` (no code read it).
- `transcript_stats.py` (new): incremental import of `~/.claude/projects/**/*.jsonl` into per-session `.stats.json` sidecars in `~/.claude/backup/projects/`. Re-parses only changed files (size, mtime, SHA-256). Dedupes streamed chunks by `requestId`. Schema v2 adds `per_project`. Reports orphans; `--prune` deletes them.
- `dashboard.py`: "Claude Code Activity" panel (totals, per-day and per-hour charts, tools, versions, tokens by model and project). Refreshes sidecars on each tracker poll and on `--once`.
- Docs updated: `AGENTS.md`, `README.md`, `TASKS.md`, `DECISIONS.md`.
- Commits pushed to `origin/main`: `6be3546` (importer and panel), `574fe2c` (handoff notes).
- The full importer spec is in git history: `git show 9d8cd7c:HANDOFF.md`.

## Current State
- Working tree clean; everything pushed.
- `python3 tracker.py` exited 1 with HTTP 429 (rate limit) when I checked before committing `6be3546`. `CLAUDE.md` requires exit 0, so that check is still outstanding. `tracker.py` is unchanged.
- Not checked in a real browser; the panel was only checked with `node --check` and a payload review.
- Not built: per-project per-day breakdown (spec item).
- Transcript sidecars refresh only when `dashboard.py` polls (`--poll-interval` > 0) or runs `--once`.
- Port mismatch: `dashboard.py` defaults to 8766; `README.md` and `CLAUDE.md` say 8765.
- `CLAUDE.md` "Current state" is stale (it names commit `a52a368`).

## Next Step
- Re-run `python3 tracker.py` until it exits 0, to close the outstanding `CLAUDE.md` check.
- Then pick from `TASKS.md`: hourly timer for `tracker.py` (`systemd/` or cron), or the usage stats report.
- Files: `tracker.py`, `transcript_stats.py`, `dashboard.py`.

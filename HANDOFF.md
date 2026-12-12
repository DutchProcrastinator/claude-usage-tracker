# HANDOFF.md

## Completed
- `ba0ba8e`: Usage Stats panel in `dashboard.py` (peak, average peak per window, windows seen, next reset, daily peaks). Five-hour window starts are dotted white lines; weekly starts are solid white lines. Starts are `resets_at` minus the window length, rounded to the minute.
- Earlier: transcript importer `transcript_stats.py` and the Claude Code Activity panel (`6be3546`, `574fe2c`).
- Verified: `tracker.py` exits 0 (the earlier HTTP 429 has cleared); `dashboard.py --once` exits 0.
- A 5-minute user timer for `tracker.py` is installed and enabled. Unit files are in `systemd/` (gitignored) and `~/.config/systemd/user/`.
- Docs updated: `README.md`, `DECISIONS.md`, `TASKS.md`, `CLAUDE.md`.

## Current State
- Working tree clean before this handoff commit; `main` pushed through `ba0ba8e`.
- Not checked in a real browser. Activity panel, Usage Stats panel, and white lines have only had `node --check` and output review.
- Port mismatch: `dashboard.py` defaults to 8766; README and CLAUDE.md say 8765.
- Not built: per-project per-day breakdown.
- Peaks come from snapshots only; sparse sampling can understate them.
- Transcript stats refresh only on tracker poll or `--once`.

## Next Step
- Run `python3 dashboard.py --once`, open `dashboard.html` in a browser, and check the white markers and both panels. Fix layout in `dashboard.py` (`ACTIVITY_CSS`, `USAGE_HTML`, `USAGE_JS`).
- Files: `dashboard.py`, `README.md`, `TASKS.md`.

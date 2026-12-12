# HANDOFF.md

## Completed
- Replaced the agy source with the Claude OAuth usage endpoint: `tracker.py` writes `data/claude_usage.jsonl`.
- `dashboard.py` maps the five-hour, weekly, Opus, and Sonnet windows into its chart model; polls every 120s.
- Created public GPL-3.0 repo `DutchProcrastinator/claude-usage-tracker`; pushed commit `a52a368`.
- Gitignored `systemd/` and `dashboard.html`; updated `CLAUDE.md` and continuity docs.
- Verified: `python3 tracker.py` and `python3 dashboard.py --once` both exit 0.

## Current State
- `CLAUDE.md` changes are committed in this session's handoff commit; no other uncommitted work.
- Dashboard not yet checked in a browser.
- Access token expires about 7 hours after issue; the tracker does not refresh it.

## Next Step
- Open `http://127.0.0.1:8765/dashboard.html` to confirm the chart renders; run `python3 dashboard.py`.
- Then add an hourly cron or systemd timer for `tracker.py`. Files: `tracker.py`, `systemd/claude-usage-dashboard.service`.

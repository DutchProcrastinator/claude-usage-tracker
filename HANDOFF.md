# HANDOFF.md

## Completed
- Tracker reads the Claude OAuth usage endpoint and writes `data/claude_usage.jsonl` (`tracker.py`).
- Dashboard charts five-hour, weekly, Opus, and Sonnet windows; polls every 120s (`dashboard.py`).
- Dashboard runs as a user systemd service (`~/.config/systemd/user/claude-usage-dashboard.service`), verified running.
- Added systemd install instructions to `README.md`. Commit `2989afe`, pushed to `origin/main`.
- `tracker.py` and `dashboard.py --once` both exit 0 (17 snapshots).

## Current State
- Working tree clean except untracked `HANDOFF-claude-usage-tracker.md`. The user wants to keep it for the next part; do not commit or delete it.
- No failing builds or known bugs.
- Access token expires about 7 hours after issue; the tracker does not refresh it and exits 1 when it has expired.
- No hourly timer for `tracker.py` yet; the dashboard poller covers it for now.

## Next Step
- Decide the next part with the user (see `HANDOFF-claude-usage-tracker.md`, which they are keeping for it).
- Candidate task: usage stats report from `data/claude_usage.jsonl`. Files: `tracker.py`, `dashboard.py`, `README.md`.
- Pending TASKS.md items: hourly timer for `tracker.py`; decide on old agy data in `data/usage.jsonl`.

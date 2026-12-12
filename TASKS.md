# TASKS.md — Project State & Continuity Tracker

## Current Focus
Claude usage tracking, based on the agy tracker boilerplate.

## Immediate Next Steps
- [ ] Set up hourly cron/systemd timer to run `tracker.py` (the dashboard poller covers this for now).
- [x] Delete the old agy data in `data/usage.jsonl` (done 2026-12-12).
- [ ] Incremental import of Claude Code transcripts into per-session sidecars (`transcript_stats.py`); not yet committed.
- [ ] Add a usage stats report (peak usage, reset timing, daily trends) from `data/claude_usage.jsonl`.

## Active Bugs / Blockers
- None known. The access token expires about 7 hours after issue and is not refreshed here; the tracker reports this and exits 1.

## Recently Completed
- [2026-12-12] Dashboard runs as a user systemd service (`~/.config/systemd/user/claude-usage-dashboard.service`); install steps added to `README.md` (commit `2989afe`).
- [2026-12-12] Created public GPL-3.0 repo `claude-usage-tracker` and pushed the first commit.
- [2026-12-12] Switched `tracker.py` from `agy usage --json` to the Claude OAuth usage endpoint, writing `data/claude_usage.jsonl`.
- [2026-12-12] Updated `dashboard.py` to read Claude usage windows (5-hour, weekly, Opus, Sonnet) and poll every 120s.
- [2026-12-12] Renamed the project to claude-usage-tracker and the service file to `claude-usage-dashboard.service`.
- [2026-12-12] Fixed `dashboard.py` auto-polling, step-up `100%` reset projection, 60s auto-refresh, time-span presets, dynamic Y-axis zoom, and `localStorage` persistence.
- [2026-12-12] Added `dashboard.py` to generate `dashboard.html` from the usage log, watch for changes, and serve it on port 8765.
- [2026-12-12] Initialized project scaffold and repository.

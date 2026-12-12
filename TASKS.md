# TASKS.md — Project State & Continuity Tracker

## Current Focus
Claude usage tracking, based on the agy tracker boilerplate.

## Immediate Next Steps
- [ ] Set up hourly cron/systemd timer to run `tracker.py` (the dashboard poller covers this for now).
- [ ] Install `systemd/claude-usage-dashboard.service` (the installed copy under `~/.config/systemd/user/` may still point at the old agy path).
- [ ] Decide whether to delete or archive the old agy data in `data/usage.jsonl`.

## Active Bugs / Blockers
- None known. The access token expires about 7 hours after issue and is not refreshed here; the tracker reports this and exits 1.

## Recently Completed
- [2026-12-12] Created public GPL-3.0 repo `claude-usage-tracker` and pushed the first commit.
- [2026-12-12] Switched `tracker.py` from `agy usage --json` to the Claude OAuth usage endpoint, writing `data/claude_usage.jsonl`.
- [2026-12-12] Updated `dashboard.py` to read Claude usage windows (5-hour, weekly, Opus, Sonnet) and poll every 120s.
- [2026-12-12] Renamed the project to claude-usage-tracker and the service file to `claude-usage-dashboard.service`.
- [2026-12-12] Fixed `dashboard.py` auto-polling, step-up `100%` reset projection, 60s auto-refresh, time-span presets, dynamic Y-axis zoom, and `localStorage` persistence.
- [2026-12-12] Added `dashboard.py` to generate `dashboard.html` from the usage log, watch for changes, and serve it on port 8765.
- [2026-12-12] Initialized project scaffold and repository.

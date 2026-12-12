# TASKS.md — Project State & Continuity Tracker

## Current Focus
Claude usage tracking, based on the agy tracker boilerplate.

## Immediate Next Steps
- [ ] Check the dashboard in a real browser: white window markers, Usage Stats panel, Claude Code Activity panel.
- [ ] Fix the port mismatch: `dashboard.py` defaults to 8766; README and CLAUDE.md say 8765.
- [ ] Per-project per-day breakdown of transcript activity (spec in `git show 9d8cd7c:HANDOFF.md`).
- [x] Hourly timer for `tracker.py` (done 2026-12-12 as a 5-minute user timer; see README).
- [x] Delete the old agy data in `data/usage.jsonl` (done 2026-12-12).
- [x] Incremental import of Claude Code transcripts into per-session sidecars (`6be3546`).
- [x] Usage stats report: Usage Stats panel with daily peaks (`ba0ba8e`).

## Active Bugs / Blockers
- None known. The access token expires about 7 hours after issue and is not refreshed here; the tracker reports this and exits 1.
- One HTTP 429 from the usage endpoint on 2026-12-12 (rate limit). Not reproduced since.

## Recently Completed
- [2026-12-12] Usage Stats panel and white window-start markers (`ba0ba8e`).
- [2026-12-12] 5-minute user systemd timer for `tracker.py` (unit files in `systemd/`, gitignored).
- [2026-12-12] Dashboard runs as a user systemd service (`~/.config/systemd/user/claude-usage-dashboard.service`); install steps added to `README.md` (commit `2989afe`).
- [2026-12-12] Created public GPL-3.0 repo `claude-usage-tracker` and pushed the first commit.
- [2026-12-12] Switched `tracker.py` from `agy usage --json` to the Claude OAuth usage endpoint, writing `data/claude_usage.jsonl`.
- [2026-12-12] Updated `dashboard.py` to read Claude usage windows (5-hour, weekly, Opus, Sonnet) and poll every 120s.
- [2026-12-12] Renamed the project to claude-usage-tracker and the service file to `claude-usage-dashboard.service`.
- [2026-12-12] Fixed `dashboard.py` auto-polling, step-up `100%` reset projection, 60s auto-refresh, time-span presets, dynamic Y-axis zoom, and `localStorage` persistence.
- [2026-12-12] Added `dashboard.py` to generate `dashboard.html` from the usage log, watch for changes, and serve it on port 8765.
- [2026-12-12] Initialized project scaffold and repository.

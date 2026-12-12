# HANDOFF.md

## Completed
- Replaced the agy source with the Claude usage endpoint in `tracker.py`, writing `data/claude_usage.jsonl` (JSONL, same `{"timestamp", "usage"}` shape). Live run succeeded (HTTP 200).
- `dashboard.py` maps Claude's five-hour, weekly, Opus, and Sonnet windows into its chart model; default poll is now 120s; title and storage key renamed to Claude.
- Renamed the service file to `systemd/claude-usage-dashboard.service` with the new project path.
- Checked the error paths: missing file, malformed JSON, and expired token all exit 1 with a clear message.
- Verified `python3 tracker.py` (exit 0) and `python3 dashboard.py --once` (exit 0).

## Current State
- Nothing is committed. This folder is not a git repository yet.
- The old agy history in `data/usage.jsonl` is not read anymore.

## Next Step
- Confirm the dashboard renders the new data in a browser, then decide on git init and the first commit (license GPL-3.0-or-later).
- Update the installed systemd unit (`~/.config/systemd/user/`) to the new service name and path.

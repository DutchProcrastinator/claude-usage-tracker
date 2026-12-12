# DECISIONS.md — Architecture Decision Log

- [2026-12-12] Use Python 3 standard library only — Keeps the hourly tracker zero-dependency and easy to run via cron or systemd.
- [2026-12-12] Store snapshots as JSON Lines (`data/claude_usage.jsonl`) — Appending one JSON object per line with an ISO-8601 timestamp is atomic, human-readable, and easy to parse for charting later.
- [2026-12-12] Read Claude's OAuth token from `~/.claude/.credentials.json` at each run, without refreshing it — Claude Code owns the refresh flow; refreshing here could rotate the refresh token out from under it. The tracker fails with a clear message when the access token has expired (about 7 hours after issue).
- [2026-12-12] Endpoint: `GET https://api.anthropic.com/api/oauth/usage` with `anthropic-beta: oauth-2025-04-20` — Verified returning 200. `utilization` is percent used. Only `five_hour`, `seven_day`, `seven_day_opus`, `seven_day_sonnet` are stored, so account and spend fields stay out of the log.
- [2026-12-12] Replace the agy source with Claude; keep history separate — The tracker writes `data/claude_usage.jsonl`. The old `data/usage.jsonl` (agy) was deleted on 2026-12-12.
- [2026-12-12] Dashboard converts each Claude window into the group/bucket shape (`snapshot_groups`) — Keeps the chart and card JavaScript unchanged.
- [2026-12-12] Window starts are `resets_at` minus the window length (5 hours, 7 days), rounded to the minute — `resets_at` drifts by fractions of a second between snapshots. Unrounded, every snapshot counted as a new window.
- [2026-12-12] Record with a 5-minute user timer as well as the dashboard poller — The poller only runs while the dashboard is up.
- [2026-12-12] Transcript importer hashes every source file on every run — Size and mtime alone can miss a same-size, same-mtime edit, and the files are small enough to read each run. Sidecars live outside the repo in `~/.claude/backup/projects/` and hold counts only.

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
python3 transcript_stats.py # summarise Claude Code transcripts into ~/.claude/backup/projects/
```
`dashboard.py` also polls `tracker.py` every 120 seconds by default (`--poll-interval`, 0 disables). The usage endpoint rate-limits (HTTP 429) when polled too often, so run only one poller (the dashboard service uses `--poll-interval 300`).

## Claude Code activity
`transcript_stats.py` reads your Claude Code transcripts in `~/.claude/projects/` without modifying them. It writes one small `.stats.json` per session to `~/.claude/backup/projects/`, holding counts and metadata only, no message text. Unchanged transcripts are skipped. Removed transcripts are reported, and `--prune` deletes their summaries.

The dashboard shows these as a "Claude Code Activity" panel: totals, requests and output per day, requests by hour (UTC), top tools, and tokens by model and by project. The dashboard refreshes them on each `tracker.py` poll and with `--once`. Project paths appear in the local `dashboard.html`, which is gitignored.

If the token has expired, the tracker exits 1 and asks you to open Claude Code once to refresh it.

## Usage stats and window markers
The Usage Stats panel shows peak usage, the average peak per window, windows seen, the next reset, and daily peaks for the five-hour and weekly windows, all from `data/claude_usage.jsonl`. Peaks come only from snapshots, so sparse sampling can understate them. The chart draws a dotted white line at each five-hour window start and a solid white line at each weekly window start.

## Recording on a schedule
The dashboard polls `tracker.py` only while it runs. To record without the dashboard, run `tracker.py` from a user timer (do not run the timer and the dashboard poller together: the duplicate requests trigger 429s). Create `~/.config/systemd/user/claude-usage-tracker.service`:
```ini
[Unit]
Description=Log Claude usage snapshot

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /path/to/claude-usage-tracker/tracker.py
WorkingDirectory=/path/to/claude-usage-tracker
```

and `~/.config/systemd/user/claude-usage-tracker.timer`:
```ini
[Unit]
Description=Run claude-usage-tracker every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
Persistent=true

[Install]
WantedBy=timers.target
```

Enable it with `systemctl --user enable --now claude-usage-tracker.timer`. A failed run (expired token, network error) exits 1 and shows in `journalctl --user -u claude-usage-tracker.service`.

## Running as a user service (systemd)
To keep the dashboard running in the background and start it at login, create a user unit. Replace `/path/to/claude-usage-tracker` with your clone's location.

`~/.config/systemd/user/claude-usage-dashboard.service`:
```ini
[Unit]
Description=Claude Usage Tracker Dashboard

[Service]
ExecStart=/usr/bin/python3 /path/to/claude-usage-tracker/dashboard.py
Restart=on-failure

[Install]
WantedBy=default.target
```

Then enable and start it:
```bash
systemctl --user daemon-reload
systemctl --user enable --now claude-usage-dashboard.service
systemctl --user status claude-usage-dashboard.service   # check it is running
journalctl --user -u claude-usage-dashboard.service -f    # follow logs
```

To keep it running after logout, enable lingering once: `loginctl enable-linger $USER`.

## Continuity Docs
See `AGENTS.md`, `TASKS.md`, `DECISIONS.md`, and `HANDOFF.md` for project state and conventions.
A rate-limited run (HTTP 429) logs a warning to stderr and exits 0 without appending a snapshot.

**Multiple machines:** sidecars of other machines go in `~/.claude/backup/machines/<name>/` (e.g. rsynced in); the dashboard shows the shared usage stats once and a separate "Usage on <machine>" activity panel per machine.

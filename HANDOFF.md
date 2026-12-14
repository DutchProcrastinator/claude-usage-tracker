# HANDOFF.md

## Completed
- `b3a29d3`: `dashboard.py` no longer invents a 100% point/card after a window's `resets_at` passes with no newer snapshot (chart ends at last real point; card N/A).
- `5012049`: cards show N/A with "No data since <time>" when the newest snapshot is older than `STALE_AFTER` (20 min).
- Both deployed to the small-scripts host (`/opt/claude-usage-tracker`, `claude-usage-dashboard` restarted). Its uncommitted `dashboard.py` was identical to `4fea5ae`, so it was discarded before `git pull`.
- Earlier: per-machine stats and `--host` flag (`4fea5ae`), usage stats panel, transcript activity panel.
- Verified: `tracker.py` and `dashboard.py --once` exit 0 locally.

## Current State
- Working tree clean; `main` pushed through `5012049`.
- Small-scripts host: OAuth token expired, so `tracker.py` exits 1 and no snapshots since 2026-12-14 07:03 UTC. Cards there show N/A until Claude Code is opened once on that host.
- The stale/N/A card display was not viewed in a browser.
- A genuine API reading of five_hour 0% with `resets_at: null` (no active window) still shows 100% when fresh; that is intended.
- Port mismatch: `dashboard.py` defaults to 8766; README and CLAUDE.md say 8765.

## Next Step
- Refresh the token on the small-scripts host, then check claude.rjenvoogt.nl shows live cards.
- Resolve the port mismatch in `dashboard.py` / `README.md` / `CLAUDE.md`.

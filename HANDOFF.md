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

## Session 2026-12-12 (later)
- Deleted the old agy history `data/usage.jsonl` (no code read it).
- Added `transcript_stats.py`: incremental import of `~/.claude/projects/**/*.jsonl` into `~/.claude/backup/projects/**/<session>.stats.json` sidecars (spec below). Uncommitted.
- Verified on a frozen copy of the transcripts: sidecar token totals equal an independent calculation (dedupe by `requestId`). Second run re-parses only the transcript still being written.
- Real run done: 13 sidecars created in `~/.claude/backup/projects/`.
- Notes: the spec's 12-file totals (202 input, etc.) are out of date; the transcripts have grown. Sidecar hashes are computed on every run, so a same-size, same-mtime edit is caught. The spec names `~/.claude/backup/`, but the folder already present is `~/.claude/backups/`; the importer uses `backup/` as the spec says.

- Dashboard now has a "Claude Code Activity" panel built from the sidecars: session/request/token tiles, requests and output per day, requests by hour (UTC), top tools, versions and entrypoints, tokens by model. `dashboard.py` runs the transcript sync after each tracker poll (only when `--poll-interval` > 0) and on `--once`. Uncommitted; not checked in a real browser (only `node --check` on the generated script).

## Next Step
- Decide with the user whether to commit `transcript_stats.py` and the `dashboard.py` change (run `python3 tracker.py` and `python3 dashboard.py --once` first, per CLAUDE.md).
- Still open: `--prune` is off by default; decide whether orphan sidecars should be removed automatically.
- Build usage-tracker views and aggregates from the sidecars (not the raw jsonl).
- Pending TASKS.md items: hourly timer for `tracker.py`.


---

# Handoff: claude-usage-tracker — incremental import of Claude Code transcripts

Target project: `/home/arjen/Documents/Projects/claude-usage-tracker`
Source data: `~/.claude/projects/**/*.jsonl` (Claude Code session transcripts)
Cache/backup: `~/.claude/backup/projects/` (new; this task creates it)

## Goal

Extract usage stats from the Claude Code transcripts, but only re-read the files that are new or have changed since the last run. Store each file's extracted stats as a small JSON "sidecar" in the backup folder, so later runs can skip unchanged files.

## Source format (verified on 12 transcript files, 2026-12-12)

Each `.jsonl` line is one JSON record. Parse each line independently and skip lines that fail to parse. Record types seen: `assistant`, `user`, `attachment`, `system`, `api-request`, `api-request-blob`, `api-request-route`, `data-flow-records`, `queue-operation`, `last-prompt`, `ai-title`, `custom-title`, `agent-name`, `cost-state`, `permission-mode`, `mode`, `session-owner`, `tools-used`, `file-history-snapshot`, `file-history-delta`, `atis-latch`, `api-request-shape`.

Useful fields:

- `type` — record type.
- `sessionId` — session UUID. Present on most records.
- `timestamp` — ISO 8601 UTC, e.g. `2026-12-12T17:39:00.429Z`. Present on about half the records.
- `version` — Claude Code version, e.g. `2.1.346`.
- `entrypoint` — `claude-vscode`, `claude-desktop`, `cli`.
- `cwd`, `gitBranch` — working directory and git branch (on `user`/`assistant` records).
- `message.model` — model ID on assistant messages. Also `requestedModel` on the record.
- `message.usage` — token counts on assistant messages:
  - `input_tokens`, `output_tokens`
  - `cache_creation_input_tokens` (cache writes)
  - `cache_read_input_tokens` (cache reads)
  - `cache_creation.ephemeral_1h_input_tokens` / `ephemeral_5m_input_tokens` (cache write by TTL)
  - `output_tokens_details.thinking_tokens`
  - `server_tool_use.web_search_requests` / `web_fetch_requests`
- `requestId` — **the Anthropic request ID. The same usage appears on several streamed chunks, so dedupe by `requestId` before summing tokens.** Without this, totals are inflated.
- `message.content[]` blocks with `type: "tool_use"` → `name` gives the tool used. Counting these from assistant messages is the simplest tool-usage stat (it may undercount).
- `cost-state` records contain `totalCostUSD`, `totalDuration`, `totalLinesAdded`, `totalLinesRemoved`, `modelUsage`. Many are 0 in the current data, so don't rely on them.

Stats that are reliably derivable:

- Sessions, records per session, first/last timestamp → session duration (median and total).
- Tokens per model, per project (`cwd`), per day: input, output, cache write, cache read.
- Requests per model, per day, per hour of day (UTC).
- Tool-use counts by name.
- Version and entrypoint distribution.
- Thinking tokens.

Project folder names encode the cwd with `/` replaced by `-`. Prefer the `cwd` field over the folder name.

## Change detection (this is the important part)

Transcripts are appended to, so a file can grow after it was last imported. Use all three checks, not only mtime:

1. **Size** (`st_size`) — a changed size means it grew or was rewritten.
2. **mtime** (`st_mtime_ns`) — a cheap first check.
3. **SHA-256 of the full file contents** — the final check, run only when size or mtime differs from the sidecar, or when the sidecar has no hash. Run it on every file once after this is implemented, so a mismatch is caught.

A file is **unchanged** only if size, mtime and sha256 all match the sidecar. Anything else → re-parse it and rewrite the sidecar.

Optional later improvement: because files are append-only, store the byte offset of the last parsed line and only parse from there. Only do this if the simple version is too slow. The first version should re-parse the whole file when it changes.

## Sidecar file layout

Path mirrors the source, with the `.jsonl` extension replaced by `.stats.json`:

```
~/.claude/projects/<project-folder>/<session-uuid>.jsonl
→ ~/.claude/backup/projects/<project-folder>/<session-uuid>.stats.json
```

Create directories as needed. Write each sidecar atomically: write to `<name>.tmp`, then rename.

Sidecar contents:

```json
{
  "schema_version": 1,
  "source_path": "/home/arjen/.claude/projects/<project-folder>/<session-uuid>.jsonl",
  "source_size": 123456,
  "source_mtime_ns": 1797091289005000000,
  "source_sha256": "…",
  "parsed_at": "2026-12-12T18:00:00Z",
  "session_id": "<session-uuid>",
  "cwd": "…",
  "versions": ["2.1.346"],
  "entrypoints": ["cli"],
  "record_count": 1590,
  "first_timestamp": "…",
  "last_timestamp": "…",
  "models": { "claude-haiku-5-5": { "requests": 100, "input": 202, "output": 71024, "cache_write": 343099, "cache_read": 4995048 } },
  "tools": { "Bash": 11, "Write": 4 },
  "per_day": { "2026-12-12": { "requests": 216 } },
  "per_hour_utc": { "17": 155 },
  "thinking_tokens": 0
}
```

Field names are a suggestion; keep the structure consistent and bump `schema_version` if it changes.

## Algorithm

1. Walk `~/.claude/projects/**/*.jsonl`.
2. For each file, compute its size, mtime_ns and (if needed) sha256.
3. Load the matching sidecar if it exists. If the sidecar's size, mtime and sha256 all match, and `schema_version` is current, skip the file.
4. Otherwise parse the file, dedupe assistant usage by `requestId`, build the sidecar, and write it atomically.
5. Also delete sidecars whose source file no longer exists, or report them. Do not delete them silently.
6. Print a summary: scanned, skipped unchanged, re-parsed (new vs changed), removed.

Then build the usage-tracker views/aggregates from the sidecars, not from the raw jsonl. Aggregation should be a fast read over the small sidecar files.

## Things to watch

- Files may be open by a running session and be mid-write. If a trailing line fails to parse, ignore that line and do not record a hash for it, so the next run re-parses. Simplest approach: if the last byte is not `\n`, skip the trailing partial line, and record it as unparsed.
- Do not store prompt text or other message content in the sidecars. Only counts and metadata. These files contain private conversation data; only metadata belongs in the backup.
- Treat the transcript folder as read-only. Never modify or move files in `~/.claude/projects/`.
- Use Python standard library only, to match the existing stats script idea. Check the project's own language and conventions first and follow them if they differ.
- Test on a copy of the folder before pointing it at the real `~/.claude`.

## Verification checklist for the implementer

- [ ] First run creates one sidecar per `.jsonl`.
- [ ] Second run with no changes re-parses nothing.
- [ ] Appending one line to a transcript (on a copy) triggers a re-parse of that file only.
- [ ] Changing a byte without changing size (on a copy) is still detected by sha256.
- [ ] Token totals match the deduped totals from the reference script: 202 input, 71,024 output, 343,099 cache_write, 4,995,048 cache_read, 100 requests across 12 files (as of 2026-12-12).
- [ ] A deleted source file is reported.

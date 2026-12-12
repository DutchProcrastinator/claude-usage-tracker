#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarise Claude Code transcripts into small per-session stats sidecars.

Reads ~/.claude/projects/**/*.jsonl and writes one <session>.stats.json per transcript
under ~/.claude/backup/projects/, mirroring the folder layout. A transcript is re-parsed
only when its size, mtime or SHA-256 differs from its sidecar.

Only counts and metadata are stored; no prompt or message text. Transcripts are read-only.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

SCHEMA_VERSION = 2  # 2: added per_project (keyed by working directory)
SIDECAR_SUFFIX = ".stats.json"
DEFAULT_PROJECTS_DIR = Path.home() / ".claude" / "projects"
DEFAULT_BACKUP_DIR = Path.home() / ".claude" / "backup" / "projects"


def sha256_hex(data: bytes) -> str:
    """Return the SHA-256 hex digest of the given bytes."""
    return hashlib.sha256(data).hexdigest()


def as_int(value: object) -> int:
    """Return value as an int, or 0 when it is missing or not a number."""
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def parse_lines(data: bytes) -> tuple[list[dict], int, bool]:
    """Parse JSON Lines into (records, skipped_line_count, partial_tail).

    A final line without a trailing newline may be mid-write, so it is dropped and reported.
    """
    partial = bool(data) and not data.endswith(b"\n")
    lines = data.split(b"\n")[:-1]  # the last element is empty or the partial tail
    records: list[dict] = []
    skipped = 0
    for raw in lines:
        if not raw.strip():
            continue
        try:
            record = json.loads(raw)
        except ValueError:
            skipped += 1
            continue
        if isinstance(record, dict):
            records.append(record)
        else:
            skipped += 1
    return records, skipped, partial


def request_key(record: dict, index: int) -> str:
    """Return the key that groups streamed chunks of one API request."""
    return str(record.get("requestId") or f"line:{index}")


def pick_requests(records: list[dict]) -> dict[str, dict]:
    """Keep one assistant record per API request: the streamed chunk with the most output tokens."""
    chosen: dict[str, dict] = {}
    for index, record in enumerate(records):
        usage = (record.get("message") or {}).get("usage") if record.get("type") == "assistant" else None
        if not isinstance(usage, dict):
            continue
        key = request_key(record, index)
        best = chosen.get(key)
        if best is None or as_int(usage.get("output_tokens")) >= output_tokens(best):
            chosen[key] = record
    return chosen


def output_tokens(record: dict) -> int:
    """Return the output token count of an assistant record."""
    return as_int(((record.get("message") or {}).get("usage") or {}).get("output_tokens"))


def utc_parts(timestamp: object) -> tuple[str, str] | None:
    """Return (YYYY-MM-DD, HH) in UTC for an ISO-8601 timestamp, or None if it does not parse."""
    if not isinstance(timestamp, str):
        return None
    try:
        moment = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%d"), moment.strftime("%H")


def count_tools(records: list[dict]) -> dict[str, int]:
    """Count tool_use blocks by tool name, once per block id."""
    tools: dict[str, int] = defaultdict(int)
    seen: set[str] = set()
    for record in records:
        if record.get("type") != "assistant":
            continue
        content = (record.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            block_id = block.get("id")
            if block_id is not None:
                if block_id in seen:
                    continue
                seen.add(block_id)
            tools[str(block.get("name", "unknown"))] += 1
    return dict(sorted(tools.items()))


def empty_bucket() -> dict[str, int]:
    """Return a zeroed token bucket with a request count."""
    return {"requests": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0}


def summarise(source: Path, records: list[dict], skipped: int, partial: bool,
              size: int, mtime_ns: int, sha256: str) -> dict:
    """Build the sidecar dict for one transcript from its parsed records."""
    timestamps = sorted(r["timestamp"] for r in records if isinstance(r.get("timestamp"), str))
    models: dict[str, dict[str, int]] = defaultdict(empty_bucket)
    projects: dict[str, dict[str, int]] = defaultdict(empty_bucket)
    per_day: dict[str, dict[str, int]] = defaultdict(empty_bucket)
    per_hour: dict[str, int] = defaultdict(int)
    thinking = 0
    session_cwd = next((r["cwd"] for r in records if isinstance(r.get("cwd"), str)), None)
    for record in pick_requests(records).values():
        message = record.get("message") or {}
        usage = message.get("usage") or {}
        project = record.get("cwd") if isinstance(record.get("cwd"), str) else session_cwd
        buckets = [models[str(message.get("model") or "unknown")], projects[project or "unknown"]]
        parts = utc_parts(record.get("timestamp"))
        if parts:
            buckets.append(per_day[parts[0]])
            per_hour[parts[1]] += 1
        values = {
            "input": as_int(usage.get("input_tokens")),
            "output": as_int(usage.get("output_tokens")),
            "cache_write": as_int(usage.get("cache_creation_input_tokens")),
            "cache_read": as_int(usage.get("cache_read_input_tokens")),
        }
        for bucket in buckets:
            bucket["requests"] += 1
            for name, value in values.items():
                bucket[name] += value
        thinking += as_int((usage.get("output_tokens_details") or {}).get("thinking_tokens"))
    return {
        "schema_version": SCHEMA_VERSION,
        "source_path": str(source),
        "source_size": size,
        "source_mtime_ns": mtime_ns,
        "source_sha256": sha256,
        "parsed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session_id": source.stem,
        "cwd": session_cwd,
        "versions": sorted({r["version"] for r in records if isinstance(r.get("version"), str)}),
        "entrypoints": sorted({r["entrypoint"] for r in records if isinstance(r.get("entrypoint"), str)}),
        "record_count": len(records),
        "skipped_lines": skipped,
        "partial_tail": partial,
        "first_timestamp": timestamps[0] if timestamps else None,
        "last_timestamp": timestamps[-1] if timestamps else None,
        "models": dict(sorted(models.items())),
        "per_project": dict(sorted(projects.items())),
        "tools": count_tools(records),
        "per_day": dict(sorted(per_day.items())),
        "per_hour_utc": dict(sorted(per_hour.items())),
        "thinking_tokens": thinking,
    }


def load_sidecar(path: Path) -> dict | None:
    """Return the sidecar dict at path, or None if it is missing or unreadable (a warning is printed)."""
    if not path.exists():
        return None
    try:
        sidecar = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"warning: ignoring unreadable sidecar {path} ({exc.__class__.__name__})", file=sys.stderr)
        return None
    return sidecar if isinstance(sidecar, dict) else None


def is_unchanged(sidecar: dict | None, size: int, mtime_ns: int, sha256: str) -> bool:
    """Return True only if the sidecar matches the current schema, size, mtime and SHA-256."""
    return (
        sidecar is not None
        and sidecar.get("schema_version") == SCHEMA_VERSION
        and sidecar.get("source_size") == size
        and sidecar.get("source_mtime_ns") == mtime_ns
        and bool(sidecar.get("source_sha256"))
        and sidecar.get("source_sha256") == sha256
    )


def write_sidecar(path: Path, stats: dict) -> None:
    """Write stats to path atomically via a .tmp file and rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def sidecar_path(source: Path, projects_dir: Path, backup_dir: Path) -> Path:
    """Map a transcript path to its sidecar path under backup_dir."""
    relative = source.relative_to(projects_dir)
    return backup_dir / relative.parent / (source.stem + SIDECAR_SUFFIX)


def process_transcript(source: Path, sidecar: Path, report: dict) -> None:
    """Re-parse one transcript if it changed, and update report counts."""
    report["scanned"] += 1
    try:
        mtime_ns = source.stat().st_mtime_ns
        data = source.read_bytes()
    except OSError as exc:
        report["errors"].append(f"{source}: {exc}")
        return
    digest = sha256_hex(data)
    if is_unchanged(load_sidecar(sidecar), len(data), mtime_ns, digest):
        report["unchanged"] += 1
        return
    status = "changed" if sidecar.exists() else "new"
    records, skipped, partial = parse_lines(data)
    stats = summarise(source, records, skipped, partial, len(data), mtime_ns, digest)
    if partial:
        stats["source_sha256"] = None  # no hash, so the next run re-parses once the line is complete
    try:
        write_sidecar(sidecar, stats)
    except OSError as exc:
        report["errors"].append(f"{sidecar}: {exc}")
        return
    report[status] += 1


def find_orphans(projects_dir: Path, backup_dir: Path) -> list[Path]:
    """Return sidecars whose source transcript no longer exists."""
    if not backup_dir.is_dir():
        return []
    orphans = []
    for sidecar in sorted(backup_dir.rglob("*" + SIDECAR_SUFFIX)):
        relative = sidecar.relative_to(backup_dir)
        name = relative.name[: -len(SIDECAR_SUFFIX)] + ".jsonl"
        if not (projects_dir / relative.parent / name).exists():
            orphans.append(sidecar)
    return orphans


def sync(projects_dir: Path, backup_dir: Path, prune: bool) -> dict:
    """Bring every sidecar up to date and report what changed."""
    report = {"scanned": 0, "unchanged": 0, "new": 0, "changed": 0, "errors": [], "orphans": []}
    if projects_dir.is_dir():
        for source in sorted(projects_dir.rglob("*.jsonl")):
            process_transcript(source, sidecar_path(source, projects_dir, backup_dir), report)
    report["orphans"] = find_orphans(projects_dir, backup_dir)
    if prune:
        for orphan in report["orphans"]:
            orphan.unlink()
    return report


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, sync sidecars, print a summary, and return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--projects-dir", type=Path, default=DEFAULT_PROJECTS_DIR)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--prune", action="store_true", help="delete orphaned sidecars (default: report only)")
    args = parser.parse_args(argv)
    try:
        report = sync(args.projects_dir, args.backup_dir, args.prune)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        f"scanned {report['scanned']}: unchanged {report['unchanged']}, "
        f"new {report['new']}, changed {report['changed']}, "
        f"orphaned sidecars {len(report['orphans'])}"
        + (" (deleted)" if args.prune and report["orphans"] else "")
    )
    for orphan in report["orphans"]:
        print(f"orphan: {orphan}")
    for error in report["errors"]:
        print(f"error: {error}", file=sys.stderr)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())

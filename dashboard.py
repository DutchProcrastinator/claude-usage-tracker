#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate dashboard.html from data/claude_usage.jsonl and transcript sidecars, watch for changes, and serve it."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import html as htmllib
import json
from pathlib import Path
import re
import socket
import statistics
import subprocess
import sys
import threading
import time

import transcript_stats

ROOT_DIR = Path(__file__).resolve().parent
DATA_FILE = ROOT_DIR / "data" / "claude_usage.jsonl"
OUTPUT_FILE = ROOT_DIR / "dashboard.html"
BACKUP_DIR = transcript_stats.DEFAULT_BACKUP_DIR
DEFAULT_PORT = 8766
DEFAULT_POLL_INTERVAL = 120.0
STALE_AFTER = timedelta(minutes=20)  # newest snapshot older than this: cards show N/A
# Claude usage windows from tracker.py, in display order: (key, label).
WINDOW_LABELS = (
    ("five_hour", "Five Hour Limit"),
    ("seven_day", "Weekly Limit"),
    ("seven_day_opus", "Weekly Opus Limit"),
    ("seven_day_sonnet", "Weekly Sonnet Limit"),
)


# Length of each window that has reset markers; the window starts at resets_at minus this.
WINDOW_DURATIONS = {"five_hour": timedelta(hours=5), "seven_day": timedelta(days=7)}


def window_start(reset_iso: str, key: str) -> datetime | None:
    """Return when the window ending at reset_iso began, or None if the timestamp is unusable.

    resets_at drifts by fractions of a second between snapshots, so the result is rounded to the
    nearest minute; otherwise one window would be counted once per snapshot.
    """
    try:
        reset_dt = datetime.fromisoformat(reset_iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    start = reset_dt - WINDOW_DURATIONS[key] + timedelta(seconds=30)
    return start.replace(second=0, microsecond=0)


def snapshot_groups(snap: dict) -> list[dict]:
    """Convert one Claude snapshot into the group/bucket shape the chart code uses.

    `utilization` is the percent used, so remaining_fraction is 1 - utilization / 100.
    """
    usage = snap.get("usage", {})
    buckets = []
    for key, label in WINDOW_LABELS:
        window = usage.get(key)
        if not isinstance(window, dict):
            continue
        used = window.get("utilization_precise", window.get("utilization"))
        if used is None:
            continue
        buckets.append(
            {
                "id": key,
                "name": label,
                "remaining_fraction": max(0.0, 1.0 - float(used) / 100.0),
                "reset_time": window.get("resets_at") or "",
            }
        )
    return [{"name": "Claude", "buckets": buckets}] if buckets else []


def load_snapshots(data_path: Path = DATA_FILE) -> list[dict]:
    """Read and parse valid JSONL snapshots from data_path."""
    if not data_path.exists():
        return []
    snapshots: list[dict] = []
    with data_path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                snapshots.append(json.loads(line))
            except json.JSONDecodeError as exc:
                print(f"Skipping malformed JSONL line {line_no}: {exc}", file=sys.stderr)
    return snapshots


def extract_series(snapshots: list[dict]) -> tuple[list[dict], dict[str, dict]]:
    """Extract time-series points and latest bucket metadata from snapshots."""
    series_map: dict[str, dict] = {}
    latest_cards: list[dict] = []
    window_starts: dict[str, set[str]] = {key: set() for key in WINDOW_DURATIONS}

    for snap in snapshots:
        ts = snap.get("timestamp")
        groups = snapshot_groups(snap)
        if not ts or not groups:
            continue
        for group in groups:
            g_name = group.get("name", "Unknown")
            for bucket in group.get("buckets", []):
                b_id = bucket.get("id") or f"{g_name}-{bucket.get('name', 'bucket')}"
                b_name = bucket.get("name", b_id)
                frac = bucket.get("remaining_fraction")
                if frac is None:
                    continue
                pct = round(float(frac) * 100.0, 2)
                if b_id not in series_map:
                    series_map[b_id] = {
                        "id": b_id,
                        "group": g_name,
                        "name": b_name,
                        "points": [],
                        "_last_reset": None,
                    }
                entry = series_map[b_id]
                points = entry["points"]
                prev_reset = entry["_last_reset"]
                if points and prev_reset:
                    try:
                        prev_dt = datetime.fromisoformat(points[-1]["t"])
                        curr_dt = datetime.fromisoformat(ts)
                        reset_dt = datetime.fromisoformat(prev_reset.replace("Z", "+00:00"))
                        if prev_dt < reset_dt < curr_dt:
                            pre_reset_dt = reset_dt - timedelta(seconds=1)
                            if points[-1]["v"] < 100.0 and pre_reset_dt > prev_dt:
                                points.append({"t": pre_reset_dt.isoformat(), "v": points[-1]["v"]})
                            points.append({"t": reset_dt.isoformat(), "v": 100.0})
                    except ValueError:
                        pass
                points.append({"t": ts, "v": pct})
                reset_val = bucket.get("reset_time")
                start = window_start(reset_val, b_id) if reset_val and b_id in WINDOW_DURATIONS else None
                if start is not None:
                    window_starts[b_id].add(start.isoformat())
                entry["_last_reset"] = reset_val

    now_dt = datetime.now(timezone.utc)

    if snapshots:
        last_groups = snapshot_groups(snapshots[-1])
        stale_since = None
        try:
            last_ts = datetime.fromisoformat(snapshots[-1]["timestamp"])
            if now_dt - last_ts > STALE_AFTER:
                stale_since = last_ts.isoformat()
        except (KeyError, ValueError, TypeError):
            pass
        for group in last_groups:
            g_name = group.get("name", "Unknown")
            for bucket in group.get("buckets", []):
                frac = bucket.get("remaining_fraction")
                pct = round(float(frac) * 100.0, 1) if frac is not None else None
                reset_time = bucket.get("reset_time", "")
                if reset_time:
                    try:
                        if datetime.fromisoformat(reset_time.replace("Z", "+00:00")) <= now_dt:
                            pct = None  # window ended with no newer snapshot: usage unknown, not 100%
                    except ValueError:
                        pass
                if stale_since:
                    pct = None  # tracker has not recorded lately: the last value is not current
                latest_cards.append(
                    {
                        "stale_since": stale_since,
                        "id": bucket.get("id", ""),
                        "group": g_name,
                        "name": bucket.get("name", ""),
                        "pct": pct,
                        "reset_time": reset_time,
                        "description": bucket.get("description", ""),
                    }
                )

    return latest_cards, series_map, {key: sorted(starts) for key, starts in window_starts.items()}


def usage_stats(snapshots: list[dict]) -> dict:
    """Summarize peak usage, windows seen and daily peaks for the five-hour and weekly windows.

    A window is identified by its start (resets_at minus its length). Its peak is the highest
    value seen in snapshots taken during it, so sparse sampling can understate it.
    """
    window_peaks: dict[str, dict[str, float]] = {key: {} for key in WINDOW_DURATIONS}
    next_reset: dict[str, str] = {}
    daily: dict[str, dict[str, float]] = {}
    for snap in snapshots:
        ts = snap.get("timestamp")
        try:
            day = datetime.fromisoformat(ts).astimezone().date().isoformat()
        except (ValueError, TypeError):
            continue
        for key in WINDOW_DURATIONS:
            window = snap.get("usage", {}).get(key)
            if not isinstance(window, dict):
                continue
            used = window.get("utilization_precise", window.get("utilization"))
            if used is None:
                continue
            used = float(used)
            day_peaks = daily.setdefault(day, {})
            day_peaks[key] = max(used, day_peaks.get(key, 0.0))
            reset = window.get("resets_at")
            start = window_start(reset, key) if reset else None
            if start is None:
                continue
            cycle = start.isoformat()
            window_peaks[key][cycle] = max(used, window_peaks[key].get(cycle, 0.0))
            next_reset[key] = reset

    windows = {}
    for key, label in WINDOW_LABELS:
        if key not in WINDOW_DURATIONS:
            continue
        peaks = list(window_peaks[key].values())
        windows[key] = {
            "label": label,
            "seen": len(peaks),
            "peak": max(peaks) if peaks else None,
            "avgPeak": sum(peaks) / len(peaks) if peaks else None,
            "nextReset": next_reset.get(key, ""),
        }
    days = [
        {"day": day, "five_hour": daily[day].get("five_hour"), "seven_day": daily[day].get("seven_day")}
        for day in sorted(daily)
    ]
    return {"windows": windows, "daily": days}


TOKEN_KEYS = ("requests", "input", "output", "cache_write", "cache_read")


def load_sidecars(backup_dir: Path = BACKUP_DIR) -> list[dict]:
    """Return every current-schema transcript sidecar under backup_dir."""
    if not backup_dir.is_dir():
        return []
    sidecars = []
    for path in sorted(backup_dir.rglob("*" + transcript_stats.SIDECAR_SUFFIX)):
        sidecar = transcript_stats.load_sidecar(path)
        if sidecar and sidecar.get("schema_version") == transcript_stats.SCHEMA_VERSION:
            sidecars.append(sidecar)
    return sidecars


def machine_dirs(backup_dir: Path = BACKUP_DIR) -> list[Path]:
    """Return the sidecar folders of other machines: <backup_dir>/../machines/<name>/ (synced in by rsync)."""
    root = backup_dir.parent / "machines"
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []


def load_machines(backup_dir: Path = BACKUP_DIR) -> list[tuple[str, list[dict]]]:
    """Return [(machine name, sidecars)]: this host first, then every synced machine. Empty machines are hidden."""
    machines = [(socket.gethostname(), load_sidecars(backup_dir))]
    machines += [(path.name, load_sidecars(path)) for path in machine_dirs(backup_dir)]
    return [m for m in machines if m[1]] or machines[:1]


def activity_signature(backup_dir: Path = BACKUP_DIR) -> tuple[int, int]:
    """Return (sidecar count, newest mtime_ns) so the watcher notices when the sidecars change."""
    mtimes = []
    for folder in [backup_dir, *machine_dirs(backup_dir)]:
        if not folder.is_dir():
            continue
        for path in folder.rglob("*" + transcript_stats.SIDECAR_SUFFIX):
            try:
                mtimes.append(path.stat().st_mtime_ns)
            except FileNotFoundError:
                continue  # removed between listing and stat; the next poll sees the change
    return (len(mtimes), max(mtimes, default=0))


def add_counts(total: dict, bucket: dict) -> None:
    """Add the request and token counts of one sidecar bucket into total."""
    for key in TOKEN_KEYS:
        total[key] = total.get(key, 0) + int(bucket.get(key, 0))


def session_minutes(sidecar: dict) -> float | None:
    """Return the session length in minutes from its first to last timestamp, or None."""
    try:
        start = datetime.fromisoformat(sidecar["first_timestamp"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(sidecar["last_timestamp"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, ValueError):
        return None
    return (end - start).total_seconds() / 60.0


def aggregate_transcripts(sidecars: list[dict]) -> dict:
    """Combine per-session sidecars into the totals, breakdowns and series the activity panel shows.

    Only counts and metadata are read; no paths or message text reach the dashboard.
    """
    totals = {key: 0 for key in TOKEN_KEYS}
    models: dict[str, dict] = {}
    projects: dict[str, dict] = {}
    per_day: dict[str, dict] = {}
    per_hour = [0] * 24
    tools: Counter = Counter()
    versions: Counter = Counter()
    entrypoints: Counter = Counter()
    thinking = 0
    durations: list[float] = []
    firsts: list[str] = []
    lasts: list[str] = []
    for sidecar in sidecars:
        for name, bucket in (sidecar.get("models") or {}).items():
            add_counts(models.setdefault(name, {}), bucket)
            add_counts(totals, bucket)
        for name, bucket in (sidecar.get("per_project") or {}).items():
            add_counts(projects.setdefault(name, {}), bucket)
        for day, bucket in (sidecar.get("per_day") or {}).items():
            add_counts(per_day.setdefault(day, {}), bucket)
        for hour, count in (sidecar.get("per_hour_utc") or {}).items():
            per_hour[int(hour)] += int(count)
        tools.update(sidecar.get("tools") or {})
        versions.update(sidecar.get("versions") or [])
        entrypoints.update(sidecar.get("entrypoints") or [])
        thinking += int(sidecar.get("thinking_tokens") or 0)
        minutes = session_minutes(sidecar)
        if minutes is not None:
            durations.append(minutes)
        if sidecar.get("first_timestamp"):
            firsts.append(sidecar["first_timestamp"])
        if sidecar.get("last_timestamp"):
            lasts.append(sidecar["last_timestamp"])
    totals["sessions"] = len(sidecars)
    totals["thinking"] = thinking
    return {
        "totals": totals,
        "models": dict(sorted(models.items(), key=lambda kv: -kv[1]["requests"])),
        "projects": dict(sorted(projects.items(), key=lambda kv: -kv[1]["requests"])),
        "perDay": dict(sorted(per_day.items())),
        "perHour": per_hour,
        "tools": tools.most_common(12),
        "versions": dict(versions.most_common()),
        "entrypoints": dict(entrypoints.most_common()),
        "sessionMinutesMedian": statistics.median(durations) if durations else None,
        "sessionMinutesTotal": sum(durations),
        "firstTimestamp": min(firsts) if firsts else None,
        "lastTimestamp": max(lasts) if lasts else None,
    }


ACTIVITY_CSS = r"""
    .tiles {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .tile { background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
    .tile-label { font-size: 0.72rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
    .tile-value { font-size: 1.2rem; font-weight: 700; margin-top: 4px; }
    .activity-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: 16px;
    }
    .section-title { font-weight: 600; font-size: 0.9rem; margin: 0 0 6px; }
    .activity-chart { width: 100%; height: 200px; display: block; }
    .activity-list { font-size: 0.85rem; color: var(--muted); line-height: 1.7; }
    table.models { width: 100%; border-collapse: collapse; font-size: 0.85rem; margin-top: 8px; }
    table.models th, table.models td {
      text-align: right;
      padding: 6px 8px;
      border-bottom: 1px solid var(--border);
    }
    table.models th:first-child, table.models td:first-child { text-align: left; }
    .activity-range { color: var(--muted); font-size: 0.8rem; }
"""

ACTIVITY_HTML = """
    <section class="chart-panel activity" style="margin-top: 24px;">
      <div class="chart-header">
        <strong>Usage on __MACHINE__ (from transcripts)</strong>
        <span class="activity-range" id="activityRange"></span>
      </div>
      <div class="tiles" id="activityTiles"></div>
      <div class="activity-grid">
        <div>
          <div class="section-title">Requests per day (UTC)</div>
          <canvas class="activity-chart" id="dayRequestsChart"></canvas>
        </div>
        <div>
          <div class="section-title">Output tokens per day (UTC)</div>
          <canvas class="activity-chart" id="dayOutputChart"></canvas>
        </div>
        <div>
          <div class="section-title">Requests by hour of day (UTC)</div>
          <canvas class="activity-chart" id="hourChart"></canvas>
        </div>
        <div>
          <div class="section-title">Top tools</div>
          <div class="activity-list" id="toolsList"></div>
          <div class="section-title" style="margin-top: 14px;">Versions and entrypoints</div>
          <div class="activity-list" id="versionsList"></div>
        </div>
      </div>
      <div class="section-title" style="margin-top: 18px;">Tokens by model</div>
      <table class="models" id="modelsTable"></table>
      <div class="section-title" style="margin-top: 18px;">Tokens by project (working directory)</div>
      <table class="models" id="projectsTable"></table>
    </section>
"""

ACTIVITY_JS = r"""
    (function renderTranscriptActivity() {
      const ACT = DATA.machines[__IDX__].activity;
      const byId = (id) => document.getElementById(id + "-__IDX__");
      const COLOR_REQUESTS = "#38bdf8";
      const COLOR_OUTPUT = "#a78bfa";
      const COLOR_HOURS = "#34d399";

      function esc(value) {
        return String(value).replace(/[&<>"']/g, (c) => ({
          "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
        })[c]);
      }
      function fmt(n) {
        return Math.round(n || 0).toLocaleString();
      }
      function compact(n) {
        n = n || 0;
        if (n >= 1e9) return (n / 1e9).toFixed(2) + "B";
        if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
        if (n >= 1e3) return (n / 1e3).toFixed(1) + "k";
        return String(Math.round(n));
      }

      function renderTiles() {
        const t = ACT.totals;
        const tiles = [
          ["Sessions", fmt(t.sessions)],
          ["Requests", fmt(t.requests)],
          ["Input tokens", compact(t.input)],
          ["Output tokens", compact(t.output)],
          ["Cache write", compact(t.cache_write)],
          ["Cache read", compact(t.cache_read)],
          ["Thinking tokens", compact(t.thinking)],
          ["Median session", ACT.sessionMinutesMedian == null ? "N/A" : Math.round(ACT.sessionMinutesMedian) + " min"],
          ["Total session time", ACT.sessionMinutesTotal == null ? "N/A" : (ACT.sessionMinutesTotal / 60).toFixed(1) + " h"],
        ];
        byId("activityTiles").innerHTML = tiles
          .map(([label, value]) => `<div class="tile"><div class="tile-label">${label}</div><div class="tile-value">${value}</div></div>`)
          .join("");
      }

      function drawBars(canvasId, labels, values, color) {
        const canvas = byId(canvasId);
        const dpr = window.devicePixelRatio || 1;
        const rect = canvas.getBoundingClientRect();
        canvas.width = rect.width * dpr;
        canvas.height = rect.height * dpr;
        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const w = rect.width;
        const h = rect.height;
        const pad = { top: 10, right: 8, bottom: 30, left: 52 };
        const plotW = w - pad.left - pad.right;
        const plotH = h - pad.top - pad.bottom;
        ctx.clearRect(0, 0, w, h);
        ctx.font = "11px sans-serif";
        ctx.fillStyle = "#94a3b8";
        ctx.strokeStyle = "#334155";
        ctx.lineWidth = 1;
        if (!values.length) {
          ctx.fillText("No data.", pad.left + 8, pad.top + 16);
          return;
        }
        const maxV = Math.max(1, ...values);
        for (let i = 0; i <= 4; i++) {
          const y = pad.top + plotH * (1 - i / 4);
          ctx.beginPath();
          ctx.moveTo(pad.left, y);
          ctx.lineTo(w - pad.right, y);
          ctx.stroke();
          ctx.fillText(compact((maxV * i) / 4), 4, y + 4);
        }
        const slot = plotW / values.length;
        const barW = Math.max(1, slot * 0.75);
        ctx.fillStyle = color;
        values.forEach((v, i) => {
          const bh = plotH * (v / maxV);
          const x = pad.left + i * slot + (slot - barW) / 2;
          ctx.fillRect(x, pad.top + plotH - bh, barW, bh);
        });
        ctx.fillStyle = "#94a3b8";
        const every = Math.max(1, Math.ceil(labels.length / 8));
        labels.forEach((label, i) => {
          if (i % every === 0) ctx.fillText(label, pad.left + i * slot, h - 10);
        });
      }

      function renderModelsTable() {
        const rows = Object.entries(ACT.models).map(([name, b]) =>
          `<tr><td>${esc(name)}</td><td>${fmt(b.requests)}</td><td>${compact(b.input)}</td>` +
          `<td>${compact(b.output)}</td><td>${compact(b.cache_write)}</td><td>${compact(b.cache_read)}</td></tr>`
        ).join("");
        byId("modelsTable").innerHTML =
          "<tr><th>Model</th><th>Requests</th><th>Input</th><th>Output</th><th>Cache write</th><th>Cache read</th></tr>" +
          (rows || '<tr><td colspan="6">No transcript data.</td></tr>');
      }

      function renderProjectsTable() {
        const rows = Object.entries(ACT.projects).map(([name, b]) =>
          `<tr><td>${esc(name)}</td><td>${fmt(b.requests)}</td><td>${compact(b.input)}</td>` +
          `<td>${compact(b.output)}</td><td>${compact(b.cache_write)}</td><td>${compact(b.cache_read)}</td></tr>`
        ).join("");
        byId("projectsTable").innerHTML =
          "<tr><th>Project</th><th>Requests</th><th>Input</th><th>Output</th><th>Cache write</th><th>Cache read</th></tr>" +
          (rows || '<tr><td colspan="6">No transcript data.</td></tr>');
      }

      function renderActivity() {
        renderTiles();
        const days = Object.keys(ACT.perDay);
        byId("activityRange").textContent =
          ACT.firstTimestamp ? `${ACT.firstTimestamp.slice(0, 10)} to ${ACT.lastTimestamp.slice(0, 10)}` : "No transcripts found";
        drawBars("dayRequestsChart", days.map((d) => d.slice(5)), days.map((d) => ACT.perDay[d].requests), COLOR_REQUESTS);
        drawBars("dayOutputChart", days.map((d) => d.slice(5)), days.map((d) => ACT.perDay[d].output), COLOR_OUTPUT);
        drawBars("hourChart", ACT.perHour.map((_, h) => String(h).padStart(2, "0")), ACT.perHour, COLOR_HOURS);
        byId("toolsList").innerHTML = ACT.tools.length
          ? ACT.tools.map(([name, count]) => `${esc(name)}: ${fmt(count)}`).join("<br>")
          : "No tool calls found.";
        const versions = Object.entries(ACT.versions).map(([v, c]) => `${esc(v)} (${c})`).join(", ") || "N/A";
        const entrypoints = Object.entries(ACT.entrypoints).map(([e, c]) => `${esc(e)} (${c})`).join(", ") || "N/A";
        byId("versionsList").innerHTML = `Versions: ${versions}<br>Entrypoints: ${entrypoints}`;
        renderModelsTable();
        renderProjectsTable();
      }

      renderActivity();
      window.addEventListener("resize", renderActivity);
    })();
"""


USAGE_HTML = """
    <section class="chart-panel usage" style="margin-top: 24px;">
      <div class="chart-header">
        <strong>Usage Stats (from snapshots)</strong>
        <span class="activity-range" id="usageRange"></span>
      </div>
      <div class="tiles" id="usageTiles"></div>
      <div class="section-title">Daily peak usage (blue: 5-hour, purple: weekly)</div>
      <canvas class="activity-chart" id="usageDailyChart" style="height: 220px;"></canvas>
    </section>
"""

USAGE_JS = r"""
    (function renderUsageStats() {
      const USE = DATA.usageStats;
      const COLORS = { five_hour: "#38bdf8", seven_day: "#a78bfa" };

      function pct(v) {
        return v == null ? "N/A" : v.toFixed(1) + "%";
      }
      function when(iso) {
        return iso ? new Date(iso).toLocaleString() : "N/A";
      }

      function renderTiles() {
        const tiles = [];
        for (const key of ["five_hour", "seven_day"]) {
          const s = USE.windows[key];
          if (!s) continue;
          const short = key === "five_hour" ? "5-hour" : "Weekly";
          tiles.push(
            [`${short} peak`, pct(s.peak)],
            [`${short} avg peak per window`, pct(s.avgPeak)],
            [`${short} windows seen`, String(s.seen)],
            [`${short} next reset`, when(s.nextReset)],
          );
        }
        document.getElementById("usageTiles").innerHTML = tiles
          .map(([label, value]) => `<div class="tile"><div class="tile-label">${label}</div><div class="tile-value">${value}</div></div>`)
          .join("");
      }

      function drawDaily() {
        const canvas = document.getElementById("usageDailyChart");
        const dpr = window.devicePixelRatio || 1;
        const rect = canvas.getBoundingClientRect();
        canvas.width = rect.width * dpr;
        canvas.height = rect.height * dpr;
        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const w = rect.width;
        const h = rect.height;
        const pad = { top: 10, right: 8, bottom: 30, left: 44 };
        const plotW = w - pad.left - pad.right;
        const plotH = h - pad.top - pad.bottom;
        ctx.clearRect(0, 0, w, h);
        ctx.font = "11px sans-serif";
        ctx.fillStyle = "#94a3b8";
        ctx.strokeStyle = "#334155";
        ctx.lineWidth = 1;
        const days = USE.daily;
        if (!days.length) {
          ctx.fillText("No data.", pad.left + 8, pad.top + 16);
          return;
        }
        for (let i = 0; i <= 4; i++) {
          const y = pad.top + plotH * (1 - i / 4);
          ctx.beginPath();
          ctx.moveTo(pad.left, y);
          ctx.lineTo(w - pad.right, y);
          ctx.stroke();
          ctx.fillText(`${i * 25}%`, 4, y + 4);
        }
        const slot = plotW / days.length;
        const barW = Math.max(1, (slot * 0.8) / 2);
        days.forEach((d, i) => {
          ["five_hour", "seven_day"].forEach((key, j) => {
            const v = d[key];
            if (v == null) return;
            const bh = plotH * (Math.min(100, v) / 100);
            ctx.fillStyle = COLORS[key];
            ctx.fillRect(pad.left + i * slot + slot * 0.1 + j * barW, pad.top + plotH - bh, barW, bh);
          });
        });
        ctx.fillStyle = "#94a3b8";
        const every = Math.max(1, Math.ceil(days.length / 8));
        days.forEach((d, i) => {
          if (i % every === 0) ctx.fillText(d.day.slice(5), pad.left + i * slot, h - 10);
        });
      }

      function renderUsage() {
        renderTiles();
        const days = USE.daily;
        document.getElementById("usageRange").textContent =
          days.length ? `${days[0].day} to ${days[days.length - 1].day} (local)` : "No usage snapshots";
        drawDaily();
      }

      renderUsage();
      window.addEventListener("resize", drawDaily);
    })();
"""


def machine_panels(machines: list[tuple[str, dict]]) -> tuple[str, str]:
    """Return (HTML, JS) with one activity panel per machine; element ids and data index are suffixed per machine."""
    panels, scripts = [], []
    for idx, (name, _) in enumerate(machines):
        panel = ACTIVITY_HTML.replace("__MACHINE__", htmllib.escape(name))
        panels.append(re.sub(r'id="(\w+)"', lambda m: f'id="{m.group(1)}-{idx}"', panel))
        scripts.append(ACTIVITY_JS.replace("__IDX__", str(idx)))
    return "".join(panels), "".join(scripts)


def render_html(snapshots: list[dict], machines: list[tuple[str, dict]] | None = None) -> str:
    """Render a self-contained dashboard.html string from parsed snapshots and per-machine transcript stats."""
    if not machines:
        machines = [(socket.gethostname(), aggregate_transcripts([]))]
    activity_html, activity_js = machine_panels(machines)
    haiku_block = haiku_html(load_latest_haiku())
    latest_cards, series_map, window_starts = extract_series(snapshots)
    last_ts = snapshots[-1].get("timestamp", "N/A") if snapshots else "No data yet"
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    payload = json.dumps(
        {
            "cards": latest_cards,
            "series": list(series_map.values()),
            "fiveHourStarts": window_starts["five_hour"],
            "weeklyStarts": window_starts["seven_day"],
            "usageStats": usage_stats(snapshots),
            "snapshotCount": len(snapshots),
            "lastTimestamp": last_ts,
            "generatedAt": generated_at,
            "machines": [{"name": name, "activity": activity} for name, activity in machines],
        }
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="refresh" content="60" />
  <title>Claude Usage Tracker</title>
  <style>
    :root {{
      --bg: #0f172a;
      --panel: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 24px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
    }}
    .container {{ max-width: 1100px; margin: 0 auto; }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      margin-bottom: 24px;
      border-bottom: 1px solid var(--border);
      padding-bottom: 16px;
    }}
    h1 {{ margin: 0; font-size: 1.5rem; }}
    .meta {{ color: var(--muted); font-size: 0.875rem; }}
{HAIKU_CSS}    .cards {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 16px;
      margin-bottom: 24px;
    }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
    }}
    .card.hidden {{ display: none; }}
    .card-info {{ min-width: 0; }}
    .card-group {{ font-size: 0.75rem; color: var(--accent); text-transform: uppercase; letter-spacing: 0.04em; }}
    .card-name {{ font-size: 0.95rem; margin: 4px 0 8px; color: var(--text); }}
    .card-pct {{ font-size: 1.65rem; font-weight: 700; }}
    .card-reset {{ font-size: 0.78rem; color: var(--muted); margin-top: 6px; }}
    .pie-wrap {{ flex-shrink: 0; width: 72px; height: 72px; }}
    .chart-panel {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px;
    }}
    .chart-header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
      margin-bottom: 12px;
    }}
    .legend {{ display: flex; flex-wrap: wrap; gap: 8px; font-size: 0.85rem; }}
    .legend-item {{
      display: flex;
      align-items: center;
      gap: 6px;
      color: var(--text);
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 4px 10px;
      cursor: pointer;
      user-select: none;
    }}
    .legend-item.off {{ opacity: 0.45; text-decoration: line-through; }}
    .swatch {{ width: 12px; height: 12px; border-radius: 3px; display: inline-block; }}
    .timespan-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px;
      margin-bottom: 12px;
    }}
    .timespan-btn {{
      background: var(--bg);
      color: var(--muted);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 4px 10px;
      font-size: 0.8rem;
      cursor: pointer;
    }}
    .timespan-btn.active {{
      color: var(--text);
      border-color: var(--accent);
      background: rgba(56, 189, 248, 0.12);
    }}
    .timespan-custom {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      margin-left: 4px;
    }}
    .timespan-input, .timespan-select {{
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 4px 8px;
      font-size: 0.8rem;
    }}
    .timespan-input {{ width: 72px; }}
    canvas {{ width: 100%; height: 340px; display: block; }}
{ACTIVITY_CSS}  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>Claude Usage Tracker</h1>
      <div class="meta" id="meta"></div>
    </header>
    <section class="cards" id="cards"></section>
    <section class="chart-panel">
      <div class="chart-header">
        <strong>Remaining Quota (%) Over Time</strong>
        <div class="legend" id="legend"></div>
      </div>
      <div class="timespan-bar" id="timespanBar">
        <button type="button" class="timespan-btn" data-ms="300000">5 min</button>
        <button type="button" class="timespan-btn" data-ms="1800000">30 min</button>
        <button type="button" class="timespan-btn" data-ms="3600000">1 hour</button>
        <button type="button" class="timespan-btn" data-ms="18000000">5 hours</button>
        <button type="button" class="timespan-btn" data-ms="86400000">24 hours</button>
        <button type="button" class="timespan-btn" data-ms="604800000">1 week</button>
        <button type="button" class="timespan-btn" data-ms="2592000000">1 month</button>
        <button type="button" class="timespan-btn" data-ms="31536000000">1 year</button>
        <button type="button" class="timespan-btn active" data-ms="all">All</button>
        <span class="timespan-custom">
          <input type="number" class="timespan-input" id="customSpanValue" min="1" placeholder="Custom" />
          <select class="timespan-select" id="customSpanUnit">
            <option value="60000">minutes</option>
            <option value="3600000" selected>hours</option>
            <option value="86400000">days</option>
            <option value="604800000">weeks</option>
            <option value="2592000000">months</option>
            <option value="31536000000">years</option>
          </select>
        </span>
      </div>
      <canvas id="chart"></canvas>
    </section>
{USAGE_HTML}{activity_html}{haiku_block}  </div>
  <script>
    const DATA = {payload};
    const COLORS = ["#38bdf8", "#a78bfa", "#34d399", "#fbbf24", "#f87171", "#f472b6"];
    const STORAGE_KEY = "claude_dashboard_state";
    const visible = new Set(DATA.series.map((s) => s.id));
    let selectedSpanMs = null;

    const spanButtons = document.querySelectorAll(".timespan-btn");
    const customSpanValue = document.getElementById("customSpanValue");
    const customSpanUnit = document.getElementById("customSpanUnit");

    function saveState() {{
      try {{
        const hiddenIds = DATA.series.filter((s) => !visible.has(s.id)).map((s) => s.id);
        localStorage.setItem(
          STORAGE_KEY,
          JSON.stringify({{
            hiddenIds,
            spanMs: selectedSpanMs,
            customValue: customSpanValue.value,
            customUnit: customSpanUnit.value,
          }})
        );
      }} catch (_e) {{}}
    }}

    (function loadState() {{
      try {{
        const raw = localStorage.getItem(STORAGE_KEY);
        if (!raw) return;
        const state = JSON.parse(raw);
        if (Array.isArray(state.hiddenIds)) {{
          state.hiddenIds.forEach((id) => visible.delete(id));
        }}
        if (state.customValue) customSpanValue.value = state.customValue;
        if (state.customUnit) customSpanUnit.value = state.customUnit;
        if (state.spanMs === null || typeof state.spanMs === "number") {{
          selectedSpanMs = state.spanMs;
          spanButtons.forEach((b) => {{
            const rawMs = b.dataset.ms;
            const bMs = rawMs === "all" ? null : Number(rawMs);
            b.classList.toggle("active", !state.customValue && bMs === selectedSpanMs);
          }});
        }}
      }} catch (_e) {{}}
    }})();

    spanButtons.forEach((btn) => {{
      btn.addEventListener("click", () => {{
        spanButtons.forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        customSpanValue.value = "";
        const raw = btn.dataset.ms;
        selectedSpanMs = raw === "all" ? null : Number(raw);
        saveState();
        drawChart();
      }});
    }});

    function applyCustomSpan() {{
      const val = Number(customSpanValue.value);
      if (!Number.isFinite(val) || val <= 0) return;
      spanButtons.forEach((b) => b.classList.remove("active"));
      selectedSpanMs = val * Number(customSpanUnit.value);
      saveState();
      drawChart();
    }}
    customSpanValue.addEventListener("input", applyCustomSpan);
    customSpanUnit.addEventListener("change", applyCustomSpan);

    document.getElementById("meta").textContent =
      `Snapshots: ${{DATA.snapshotCount}} | Last snapshot: ${{DATA.lastTimestamp}} | Built: ${{DATA.generatedAt}}`;

    function pieSvg(pct, color) {{
      if (pct === null) return "";
      const r = 28;
      const c = 2 * Math.PI * r;
      const filled = (Math.max(0, Math.min(100, pct)) / 100) * c;
      return `
        <svg class="pie-wrap" viewBox="0 0 72 72" aria-label="${{pct}}% remaining">
          <circle cx="36" cy="36" r="${{r}}" fill="none" stroke="#334155" stroke-width="10" />
          <circle cx="36" cy="36" r="${{r}}" fill="none" stroke="${{color}}" stroke-width="10"
            stroke-dasharray="${{filled.toFixed(2)}} ${{c.toFixed(2)}}"
            transform="rotate(-90 36 36)" />
        </svg>
      `;
    }}

    const cardsEl = document.getElementById("cards");
    function renderCards() {{
      cardsEl.innerHTML = "";
      if (!DATA.cards.length) {{
        cardsEl.innerHTML = '<div class="card">No usage snapshots found yet.</div>';
        return;
      }}
      DATA.cards.forEach((c, idx) => {{
        const color = COLORS[idx % COLORS.length];
        const div = document.createElement("div");
        div.className = "card" + (visible.has(c.id) ? "" : " hidden");
        const pctText = c.pct === null ? "N/A" : `${{c.pct}}%`;
        const resetText = c.stale_since ? `No data since ${{new Date(c.stale_since).toLocaleString()}}` : c.reset_time ? `Resets: ${{new Date(c.reset_time).toLocaleString()}}` : "No active reset window";
        div.innerHTML = `
          <div class="card-info">
            <div class="card-group">${{c.group}}</div>
            <div class="card-name">${{c.name}}</div>
            <div class="card-pct">${{pctText}}</div>
            <div class="card-reset">${{resetText}}</div>
          </div>
          ${{pieSvg(c.pct, color)}}
        `;
        cardsEl.appendChild(div);
      }});
    }}

    const legendEl = document.getElementById("legend");
    DATA.series.forEach((s, idx) => {{
      const color = COLORS[idx % COLORS.length];
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = visible.has(s.id) ? "legend-item" : "legend-item off";
      btn.innerHTML = `<span class="swatch" style="background:${{color}}"></span>${{s.group}} — ${{s.name}}`;
      btn.addEventListener("click", () => {{
        if (visible.has(s.id)) {{
          visible.delete(s.id);
          btn.classList.add("off");
        }} else {{
          visible.add(s.id);
          btn.classList.remove("off");
        }}
        saveState();
        renderCards();
        drawChart();
      }});
      legendEl.appendChild(btn);
    }});

    function drawChart() {{
      const canvas = document.getElementById("chart");
      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      canvas.width = rect.width * dpr;
      canvas.height = rect.height * dpr;
      const ctx = canvas.getContext("2d");
      ctx.scale(dpr, dpr);

      const w = rect.width;
      const h = rect.height;
      const pad = {{ top: 16, right: 20, bottom: 34, left: 44 }};
      const plotW = w - pad.left - pad.right;
      const plotH = h - pad.top - pad.bottom;

      ctx.clearRect(0, 0, w, h);
      ctx.strokeStyle = "#334155";
      ctx.fillStyle = "#94a3b8";
      ctx.font = "12px sans-serif";
      ctx.lineWidth = 1;

      const allTimes = DATA.series.flatMap((s) => s.points.map((p) => new Date(p.t).getTime()));
      if (!allTimes.length) {{
        ctx.fillText("No time-series data to plot.", pad.left + 12, pad.top + 24);
        return;
      }}
      const maxT = Math.max(...allTimes);
      const minT = selectedSpanMs ? maxT - selectedSpanMs : Math.min(...allTimes);
      const spanT = Math.max(1, maxT - minT);

      const visibleSeries = DATA.series
        .map((s, idx) => ({{
          s,
          idx,
          pts: visible.has(s.id)
            ? s.points.filter((p) => {{
                const t = new Date(p.t).getTime();
                return t >= minT && t <= maxT;
              }})
            : [],
        }}))
        .filter((item) => item.pts.length > 0);

      const visibleVals = visibleSeries.flatMap((item) => item.pts.map((p) => p.v));
      let minY = 0;
      let maxY = 100;
      if (visibleVals.length) {{
        const rawMin = Math.min(...visibleVals);
        const rawMax = Math.max(...visibleVals);
        if (rawMax === rawMin) {{
          minY = Math.max(0, Math.floor(rawMin - 5));
          maxY = Math.min(100, Math.ceil(rawMax + 5));
          if (maxY === minY) {{
            minY = 0;
            maxY = 100;
          }}
        }} else {{
          minY = Math.max(0, Math.floor(rawMin));
          maxY = Math.min(100, Math.ceil(rawMax));
        }}
      }}
      const spanY = Math.max(1, maxY - minY);

      for (let i = 0; i <= 4; i++) {{
        const pct = minY + (spanY * i) / 4;
        const y = pad.top + plotH * (1 - (pct - minY) / spanY);
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(w - pad.right, y);
        ctx.stroke();
        ctx.fillText(`${{Math.round(pct)}}%`, 6, y + 4);
      }}

      ctx.fillText(new Date(minT).toLocaleTimeString(), pad.left, h - 10);
      if (maxT > minT) {{
        const endLabel = new Date(maxT).toLocaleTimeString();
        ctx.fillText(endLabel, w - pad.right - ctx.measureText(endLabel).width, h - 10);
      }}

      // Dotted white vertical lines at each 5-hour window start
      ctx.save();
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1;
      ctx.setLineDash([2, 4]);
      (DATA.fiveHourStarts || []).forEach((iso) => {{
        const t = new Date(iso).getTime();
        if (t >= minT && t <= maxT) {{
          const x = pad.left + ((t - minT) / spanT) * plotW;
          ctx.beginPath();
          ctx.moveTo(x, pad.top);
          ctx.lineTo(x, pad.top + plotH);
          ctx.stroke();
        }}
      }});
      ctx.restore();

      // Solid white vertical lines at each weekly window start
      ctx.save();
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([]);
      (DATA.weeklyStarts || []).forEach((iso) => {{
        const t = new Date(iso).getTime();
        if (t >= minT && t <= maxT) {{
          const x = pad.left + ((t - minT) / spanT) * plotW;
          ctx.beginPath();
          ctx.moveTo(x, pad.top);
          ctx.lineTo(x, pad.top + plotH);
          ctx.stroke();
        }}
      }});
      ctx.restore();

      visibleSeries.forEach(({{ pts, idx }}) => {{
        const color = COLORS[idx % COLORS.length];
        ctx.strokeStyle = color;
        ctx.fillStyle = color;
        ctx.lineWidth = 2;
        ctx.beginPath();
        pts.forEach((p, i) => {{
          const t = new Date(p.t).getTime();
          const x = pad.left + ((t - minT) / spanT) * plotW;
          const y = pad.top + plotH * (1 - (p.v - minY) / spanY);
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }});
        ctx.stroke();

        pts.forEach((p) => {{
          const t = new Date(p.t).getTime();
          const x = pad.left + ((t - minT) / spanT) * plotW;
          const y = pad.top + plotH * (1 - (p.v - minY) / spanY);
          ctx.beginPath();
          ctx.arc(x, y, 3, 0, Math.PI * 2);
          ctx.fill();
        }});
      }});
    }}

    renderCards();
    drawChart();
    window.addEventListener("resize", drawChart);
{activity_js}{USAGE_JS}  </script>
</body>
</html>
"""


def load_latest_haiku(path: Path = ROOT_DIR / "data" / "haiku.jsonl") -> dict | None:
    """Return the newest {timestamp, text} entry from the haiku log, or None."""
    if not path.exists():
        return None
    latest = None
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict) and entry.get("text"):
            latest = entry
    return latest


def haiku_html(entry: dict | None) -> str:
    """Render the latest haiku as a footer block; empty when there is none."""
    if not entry:
        return ""
    when = str(entry.get("timestamp", ""))[:16].replace("T", " ")
    lines = "<br>".join(htmllib.escape(part) for part in str(entry["text"]).splitlines())
    return f'<footer class="haiku"><p>{lines}</p><span>keepalive haiku, {when} UTC</span></footer>'


HAIKU_CSS = """
    .haiku { margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--border); text-align: center; color: var(--muted); font-style: italic; }
    .haiku p { margin: 0 0 6px; }
    .haiku span { font-size: 0.75rem; font-style: normal; }
"""


def build_dashboard(
    data_path: Path = DATA_FILE,
    output_path: Path = OUTPUT_FILE,
    backup_dir: Path = BACKUP_DIR,
) -> None:
    """Regenerate output_path from the usage snapshots and the transcript sidecars."""
    snapshots = load_snapshots(data_path)
    machines = [(name, aggregate_transcripts(sidecars)) for name, sidecars in load_machines(backup_dir)]
    output_path.write_text(render_html(snapshots, machines), encoding="utf-8")
    sessions = ", ".join(f"{name}: {activity['totals']['sessions']}" for name, activity in machines)
    print(f"Generated {output_path.name} ({len(snapshots)} snapshots, transcript sessions {sessions})")


def watch_loop(
    data_path: Path,
    output_path: Path,
    interval: float,
    stop_event: threading.Event,
    backup_dir: Path = BACKUP_DIR,
) -> None:
    """Poll the usage file and the transcript sidecars, and rebuild output_path when either changes."""
    last_sig: tuple | None = None
    while not stop_event.is_set():
        if data_path.exists():
            stat = data_path.stat()
            sig: tuple = (stat.st_mtime_ns, stat.st_size)
        else:
            sig = (0, 0)
        sig = sig + activity_signature(backup_dir)
        if sig != last_sig:
            build_dashboard(data_path, output_path, backup_dir)
            last_sig = sig
        stop_event.wait(interval)


def sync_transcripts() -> None:
    """Refresh the transcript sidecars from ~/.claude/projects and report any errors on stderr."""
    try:
        report = transcript_stats.sync(transcript_stats.DEFAULT_PROJECTS_DIR, BACKUP_DIR, prune=False)
    except OSError as exc:
        print(f"Transcript sync failed: {exc}", file=sys.stderr)
        return
    for error in report["errors"]:
        print(f"Transcript sync error: {error}", file=sys.stderr)


def tracker_loop(interval: float, stop_event: threading.Event) -> None:
    """Run tracker.py and the transcript sync immediately, then every `interval` seconds."""
    tracker_script = ROOT_DIR / "tracker.py"
    while not stop_event.is_set():
        try:
            result = subprocess.run(
                [sys.executable, str(tracker_script)],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                err = (result.stderr or result.stdout).strip()
                print(f"tracker.py exited {result.returncode}: {err}", file=sys.stderr)
        except OSError as exc:
            print(f"Failed to run tracker.py: {exc}", file=sys.stderr)
        sync_transcripts()
        stop_event.wait(interval)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build, watch, and serve Claude usage dashboard.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1; use 0.0.0.0 for LAN access)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"HTTP port (default: {DEFAULT_PORT}, not 8000)")
    parser.add_argument("--interval", type=float, default=1.0, help="Watch poll interval in seconds (default: 1.0)")
    parser.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL, help=f"Tracker poll interval in seconds (default: {DEFAULT_POLL_INTERVAL:g}, 0 to disable)")
    parser.add_argument("--once", action="store_true", help="Generate dashboard.html once and exit")
    parser.add_argument("--no-serve", action="store_true", help="Watch and regenerate dashboard.html without starting HTTP server")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.port == 8000:
        print("Port 8000 is disallowed; use a different port (e.g. 8765).", file=sys.stderr)
        return 1

    if args.once:
        sync_transcripts()
        build_dashboard(DATA_FILE, OUTPUT_FILE, BACKUP_DIR)
        return 0

    stop_event = threading.Event()
    if args.poll_interval > 0:
        poller = threading.Thread(
            target=tracker_loop,
            args=(args.poll_interval, stop_event),
            daemon=True,
        )
        poller.start()

    if args.no_serve:
        try:
            watch_loop(DATA_FILE, OUTPUT_FILE, args.interval, stop_event)
        except KeyboardInterrupt:
            stop_event.set()
        return 0

    watcher = threading.Thread(
        target=watch_loop,
        args=(DATA_FILE, OUTPUT_FILE, args.interval, stop_event),
        daemon=True,
    )
    watcher.start()

    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT_DIR))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Serving dashboard at http://{args.host}:{args.port}/dashboard.html (watching {DATA_FILE.name})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        stop_event.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

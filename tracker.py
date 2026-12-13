#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fetch Claude usage limits and append a timestamped snapshot to data/claude_usage.jsonl.

Uses the OAuth token that Claude Code stores in ~/.claude/.credentials.json.
The token is read into memory only and is never logged or written anywhere.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

ROOT_DIR = Path(__file__).resolve().parent
DATA_FILE = ROOT_DIR / "data" / "claude_usage.jsonl"
CREDENTIALS_FILE = Path.home() / ".claude" / ".credentials.json"
USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
BETA_HEADER = "oauth-2025-04-20"
REQUEST_TIMEOUT = 20
# Only these windows are stored, so account details in the response are not logged.
WINDOW_KEYS = ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet")


class TrackerError(Exception):
    """A failure that stops this run; main() prints it and exits 1."""


class RateLimited(TrackerError):
    """The usage endpoint answered 429; this run is skipped and the next poll retries."""


def load_access_token(path: Path = CREDENTIALS_FILE) -> str:
    """Return the Claude Code access token, or raise if it is missing, malformed, or expired."""
    try:
        oauth = json.loads(path.read_text(encoding="utf-8"))["claudeAiOauth"]
        token = oauth["accessToken"]
        expires_at_ms = float(oauth["expiresAt"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise TrackerError(f"cannot read OAuth token from {path} ({exc.__class__.__name__})") from None
    if datetime.now(timezone.utc).timestamp() * 1000 >= expires_at_ms:
        raise TrackerError("OAuth access token has expired; open Claude Code once to refresh it")
    return token


def fetch_usage(token: str) -> dict:
    """Call the usage endpoint with the given token and return the parsed JSON object."""
    request = urllib.request.Request(
        USAGE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": BETA_HEADER,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            retry_after = exc.headers.get("Retry-After")
            hint = f"; server asks to retry after {retry_after}s" if retry_after else ""
            raise RateLimited(f"usage request rate-limited (HTTP 429){hint}; skipping this run") from None
        raise TrackerError(f"usage request failed: {exc}") from None
    except OSError as exc:
        # URLError is an OSError subclass (HTTPError is handled above); the message has no token.
        raise TrackerError(f"usage request failed: {exc}") from None
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise TrackerError(f"usage response is not valid JSON: {exc}") from None
    if not isinstance(payload, dict):
        raise TrackerError("usage response is not a JSON object")
    return payload


def pick_windows(payload: dict) -> dict:
    """Keep only the known usage windows that are present and non-null."""
    return {key: payload[key] for key in WINDOW_KEYS if isinstance(payload.get(key), dict)}


def append_snapshot(usage: dict, output_path: Path = DATA_FILE) -> None:
    """Append a timestamped usage snapshot as a single JSON line."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "usage": usage,
    }
    with output_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def main() -> int:
    """Record one snapshot. Returns 0 on success or a rate-limit skip, 1 on any other failure."""
    try:
        usage = pick_windows(fetch_usage(load_access_token()))
        if not usage:
            raise TrackerError("usage response contained no known limit windows")
        append_snapshot(usage)
    except RateLimited as exc:
        print(f"Warning: {exc}", file=sys.stderr)
        return 0
    except TrackerError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

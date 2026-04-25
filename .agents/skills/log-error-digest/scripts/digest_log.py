#!/usr/bin/env python3
"""
digest_log.py — Parse a log file and produce a structured JSON digest.

Usage:
    python digest_log.py <logfile> [--window 60] [--top 5] [--level WARNING]

Supported formats (auto-detected):
    - Python logging:  2024-01-15 10:23:45,123 - ERROR - module - message
    - Apache/Nginx:    127.0.0.1 - - [15/Jan/2024:10:23:45 +0000] "GET /path" 500 ...
    - Generic bracket: [ERROR] 2024-01-15 10:23:45 message
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta

LEVEL_ORDER = {"DEBUG": 0, "INFO": 1, "WARNING": 2, "WARN": 2, "ERROR": 3, "CRITICAL": 4, "FATAL": 4}

# --- Format patterns ---

_PY_LOG = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[,\.]\d+)?)"
    r"\s*[-|]\s*(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL|FATAL)"
    r"\s*[-|].*?[-|]\s*(?P<msg>.+)$",
    re.IGNORECASE,
)

_PY_LOG_SHORT = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[,\.]\d+)?)"
    r"\s*[-|]\s*(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL|FATAL)"
    r"\s*[-|]\s*(?P<msg>.+)$",
    re.IGNORECASE,
)

_APACHE = re.compile(
    r"^\S+\s+\S+\s+\S+\s+\[(?P<ts>\d{2}/\w+/\d{4}:\d{2}:\d{2}:\d{2})\s[^\]]*\]"
    r'\s+"[^"]+"\s+(?P<status>\d{3})',
)

_BRACKET = re.compile(
    r"^\[(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL|FATAL)\]"
    r"(?:\s+(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[,\.]\d+)?))?"
    r"\s*(?P<msg>.+)$",
    re.IGNORECASE,
)

_SYSLOG = re.compile(
    r"^(?P<ts>\w{3}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+\S+\s+\S+:\s*(?P<msg>.+)$"
)


def _http_status_to_level(status: int) -> str:
    if status >= 500:
        return "ERROR"
    if status >= 400:
        return "WARNING"
    return "INFO"


def _parse_ts(raw: str) -> datetime | None:
    formats = [
        "%Y-%m-%d %H:%M:%S,%f",
        "%Y-%m-%dT%H:%M:%S,%f",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%d/%b/%Y:%H:%M:%S",
        "%b %d %H:%M:%S",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(raw.strip(), fmt)
        except ValueError:
            continue
    return None


def parse_line(line: str) -> tuple[datetime | None, str, str] | None:
    """Return (timestamp_or_None, level, message) or None if unparseable."""
    line = line.rstrip()
    if not line:
        return None

    for pattern in (_PY_LOG, _PY_LOG_SHORT):
        m = pattern.match(line)
        if m:
            ts = _parse_ts(m.group("ts"))
            return ts, m.group("level").upper(), m.group("msg").strip()

    m = _BRACKET.match(line)
    if m:
        ts = _parse_ts(m.group("ts")) if m.group("ts") else None
        return ts, m.group("level").upper(), m.group("msg").strip()

    m = _APACHE.match(line)
    if m:
        ts = _parse_ts(m.group("ts"))
        status = int(m.group("status"))
        level = _http_status_to_level(status)
        return ts, level, f"HTTP {status} — {line[line.index('"'):line.rindex('"')+1]}"

    m = _SYSLOG.match(line)
    if m:
        ts = _parse_ts(m.group("ts"))
        return ts, "INFO", m.group("msg").strip()

    return None


# --- Message normalization (deduplication key) ---

_NORMALIZE = [
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),  # UUID
    re.compile(r"\b0x[0-9a-fA-F]+\b"),       # hex address
    re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"),  # IP address
    re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[,\.]\d+)?\b"),  # embedded timestamp
    re.compile(r"\b\d+\b"),                  # plain numbers
]


def normalize_msg(msg: str) -> str:
    key = msg
    for pattern in _NORMALIZE:
        key = pattern.sub("<N>", key)
    key = re.sub(r"\s+", " ", key).strip()
    return key[:120]


# --- Time windowing ---

def bucket_key(ts: datetime, window_minutes: int) -> datetime:
    total_minutes = ts.hour * 60 + ts.minute
    slot = (total_minutes // window_minutes) * window_minutes
    return ts.replace(hour=slot // 60, minute=slot % 60, second=0, microsecond=0)


# --- Main ---

def main():
    parser = argparse.ArgumentParser(description="Produce a structured digest of a log file.")
    parser.add_argument("logfile", help="Path to the log file")
    parser.add_argument("--window", type=int, default=60, metavar="MINUTES",
                        help="Time-window size in minutes (default: 60)")
    parser.add_argument("--top", type=int, default=5, metavar="N",
                        help="Number of top error/warning types to return (default: 5)")
    parser.add_argument("--level", default="WARNING",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                        help="Minimum log level to include (default: WARNING)")
    args = parser.parse_args()

    min_level = LEVEL_ORDER.get(args.level.upper(), 2)

    try:
        with open(args.logfile, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except FileNotFoundError:
        print(json.dumps({"error": f"File not found: {args.logfile}"}))
        sys.exit(1)
    except OSError as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)

    total_lines = len(lines)
    parsed_count = 0
    level_counts: dict[str, int] = defaultdict(int)

    # {normalized_key: {count, first_seen, last_seen, sample_msg}}
    msg_stats: dict[str, dict] = {}

    # {bucket_datetime: {ERROR: int, WARNING: int}}
    windows: dict[datetime, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    has_timestamps = False

    for raw in lines:
        result = parse_line(raw)
        if result is None:
            continue
        ts, level, msg = result
        parsed_count += 1

        level_upper = level.upper()
        level_rank = LEVEL_ORDER.get(level_upper, 1)

        if level_rank < min_level:
            continue

        level_counts[level_upper] += 1

        if ts is not None:
            has_timestamps = True
            bk = bucket_key(ts, args.window)
            windows[bk][level_upper] += 1

        key = normalize_msg(msg)
        if key not in msg_stats:
            msg_stats[key] = {
                "message": msg[:200],
                "count": 0,
                "first_seen": ts.isoformat() if ts else None,
                "last_seen": ts.isoformat() if ts else None,
            }
        entry = msg_stats[key]
        entry["count"] += 1
        if ts is not None:
            if entry["first_seen"] is None or ts.isoformat() < entry["first_seen"]:
                entry["first_seen"] = ts.isoformat()
            if entry["last_seen"] is None or ts.isoformat() > entry["last_seen"]:
                entry["last_seen"] = ts.isoformat()

    top_errors = sorted(msg_stats.values(), key=lambda x: x["count"], reverse=True)[: args.top]

    window_list = []
    hottest = None
    if has_timestamps and windows:
        for bk in sorted(windows):
            w = windows[bk]
            entry = {
                "window_start": bk.isoformat(),
                "window_end": (bk + timedelta(minutes=args.window)).isoformat(),
                "errors": w.get("ERROR", 0) + w.get("CRITICAL", 0) + w.get("FATAL", 0),
                "warnings": w.get("WARNING", 0) + w.get("WARN", 0),
            }
            window_list.append(entry)
        hottest = max(window_list, key=lambda x: x["errors"])

    summary = {
        "total_lines": total_lines,
        "parsed": parsed_count,
        "errors": level_counts.get("ERROR", 0) + level_counts.get("CRITICAL", 0) + level_counts.get("FATAL", 0),
        "warnings": level_counts.get("WARNING", 0) + level_counts.get("WARN", 0),
        "has_timestamps": has_timestamps,
        "window_minutes": args.window,
    }

    output = {
        "summary": summary,
        "top_errors": top_errors,
        "time_windows": window_list,
        "hottest_window": hottest,
    }

    print(json.dumps(output, indent=2, default=str))


if __name__ == "__main__":
    main()

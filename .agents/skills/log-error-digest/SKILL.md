---
name: log-error-digest
description: >
  Parses application or server log files, extracts error and warning events,
  groups them by time window, ranks the most frequent error messages, and
  produces a short structured digest. Use when the user wants to understand
  what is going wrong in their logs, find the most frequent errors, or
  identify time windows with unusually high error rates.
---

# log-error-digest

Analyzes a log file by running `scripts/digest_log.py`, then interprets and presents the results in plain language.

## When to use

- The user asks to "analyze", "inspect", "audit", or "summarize" a log file
- The user wants to know what errors are most common, or when errors spiked
- The user pastes a log file path and asks "what's going wrong?"
- The user wants to understand error frequency or patterns over time

## When NOT to use

- The user only wants to view raw log contents (use Read instead)
- The user asks to fix code or application bugs (this skill only reports, never edits)
- The log file is binary, compressed, or in a proprietary format
- The user asks about logs from a running process in real time (this skill processes static files)

## Expected inputs

| Input | Required | Description |
|-------|----------|-------------|
| `logfile` | Yes | Path to the log file to analyze |
| `--window N` | No | Time-window size in minutes (default: 60) |
| `--top N` | No | Number of top error types to show (default: 5) |
| `--level LEVEL` | No | Minimum log level to report: DEBUG / INFO / WARNING / ERROR (default: WARNING) |

Supported log formats (auto-detected):
- **Python logging:** `2024-01-15 10:23:45,123 - ERROR - module - message`
- **Apache/Nginx access:** `127.0.0.1 - - [15/Jan/2024:10:23:45 +0000] "GET /path" 500 1234`
- **Generic bracket:** `[ERROR] 2024-01-15 10:23:45 message`

## Steps

1. **Confirm the log file path** exists and is readable. If the user did not provide a path, ask for it before proceeding.

2. **Run the script:**
   ```
   python .agents/skills/log-error-digest/scripts/digest_log.py <logfile> [--window N] [--top N] [--level LEVEL]
   ```

3. **Parse the JSON output.** The script writes a single JSON object to stdout. If the script exits non-zero, report the error message from stderr to the user and stop.

4. **Present the digest** in this order:
   - **Summary line:** total lines parsed, error count, warning count
   - **Top errors table:** rank, message (truncated to 80 chars), count, first/last seen
   - **Hottest time window** (if timestamps were found): window start, error count, what it likely means
   - **Time window table** (if more than 1 window exists): show all windows with ≥1 error
   - If no timestamps were found, note this and skip the time-window sections

5. **Add a brief interpretation:** 2–4 sentences explaining what the data suggests. Point out the most actionable finding (e.g., "DatabaseTimeout errors spike in the 02:00–02:05 window, suggesting a scheduled job may be overloading the database").

6. **Do not suggest fixes** unless the user explicitly asks. This skill diagnoses; it does not prescribe.

## Expected output format

```
## Log Digest: <filename>

**Summary:** 312 lines parsed — 47 errors, 23 warnings

### Top Errors
| # | Message | Count | First Seen | Last Seen |
|---|---------|-------|------------|-----------|
| 1 | Connection refused to db:5432 | 21 | 02:01:03 | 02:04:58 |
...

### Hottest Window
02:00–03:00 — 38 errors (80% of all errors occurred here)

### Interpretation
Most errors are database connection failures concentrated between 02:00 and 03:00.
This pattern suggests a scheduled job or cron task is running at 02:00 and either
overwhelming the database or running while the database is unavailable.
```

## Limitations

- Only plain-text log files are supported. Binary, gzipped, or syslog-binary formats will fail.
- Message deduplication is heuristic: hex addresses, UUIDs, and numbers are normalized away. Highly dynamic messages may still appear as separate entries.
- If the log file has no recognizable timestamps, time-window analysis is skipped.
- The script does not read stdin; it requires a file path.
- Very large log files (>500 MB) may be slow. Consider filtering to a relevant time range first.

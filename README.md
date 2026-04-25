# HW5: log-error-digest

**Video demo:** https://youtu.be/hDgZWmDsfe0

---

## What the skill does

`log-error-digest` parses application or server log files, extracts error and warning events, ranks the most frequent error messages, and identifies time windows with unusually high error rates. It produces a short, structured digest that helps a developer quickly understand *what* is going wrong and *when* it happens — without manually reading thousands of log lines.

The skill supports three common log formats (Python `logging`, Apache/Nginx access logs, and generic `[LEVEL]` bracket format) and auto-detects the format line by line.

---

## Why I chose this task

Log analysis is a genuinely script-dependent task. A language model cannot reliably:

- Apply regex across hundreds or thousands of lines simultaneously
- Count occurrences of deduplicated error messages with precision
- Perform time-window arithmetic to find error rate spikes
- Normalize dynamic values (IDs, IP addresses, timestamps) out of messages to group semantically identical errors

These are all things that Python does deterministically and accurately. The model's job is to orchestrate (invoke the script, receive structured JSON, and explain the findings in plain language) — not to manually parse log files line by line.

---

## How to use it

### Setup
No external dependencies required — the script uses only Python standard library.

```
python --version   # requires Python 3.10+
```

### Direct script usage

```bash
# Normal analysis (warnings and above, 60-minute windows, top 5 errors)
python .agents/skills/log-error-digest/scripts/digest_log.py sample_logs/app.log

# Custom window size to zoom into an incident
python .agents/skills/log-error-digest/scripts/digest_log.py sample_logs/spike.log --window 5

# Only show errors, not warnings
python .agents/skills/log-error-digest/scripts/digest_log.py sample_logs/app.log --level ERROR

# Show top 10 most frequent issues
python .agents/skills/log-error-digest/scripts/digest_log.py sample_logs/app.log --top 10

# File with no timestamps (graceful degradation)
python .agents/skills/log-error-digest/scripts/digest_log.py sample_logs/no_timestamps.log
```

### Using in Claude Code

Trigger the skill by asking naturally:

> "Analyze sample_logs/app.log and tell me what's going wrong."
> "I think something crashed around 2 AM — can you check sample_logs/spike.log?"
> "Summarize the errors in my log file."

Claude Code will invoke the skill, run the script, and present a formatted digest with an interpretation.

---

## What the script does

`digest_log.py` is a single-file CLI tool. Given a log file path, it:

1. **Auto-detects** the log format using a set of compiled regex patterns.
2. **Parses** each line to extract: timestamp (if present), log level, and message.
3. **Normalizes** messages by stripping dynamic values (UUIDs, IP addresses, hex addresses, numbers) to produce a deduplication key that groups semantically identical errors.
4. **Counts** occurrences per normalized message key and ranks the top-N.
5. **Buckets** timestamped entries into time windows (configurable width) and counts errors per window.
6. **Identifies** the hottest window (highest error count).
7. **Outputs** a single JSON object to stdout.

Output schema:
```json
{
  "summary": {
    "total_lines": 50,
    "parsed": 50,
    "errors": 8,
    "warnings": 6,
    "has_timestamps": true,
    "window_minutes": 60
  },
  "top_errors": [
    {
      "message": "Token validation failed for user ...: signature mismatch",
      "count": 4,
      "first_seen": "2024-01-15T08:14:00",
      "last_seen": "2024-01-15T09:17:33"
    }
  ],
  "time_windows": [...],
  "hottest_window": { "window_start": "...", "errors": 5 }
}
```

---

## What worked well

- **Message normalization** works well for grouping errors that differ only in IDs or addresses — the most common real-world pattern.
- **Auto-detection** handles mixed-format logs gracefully; lines that don't match any pattern are simply skipped.
- **Graceful degradation** when timestamps are absent: the summary and top-error ranking still work, only time-window analysis is skipped.
- The skill's **description** is specific enough that Claude Code activates it reliably for log-related requests.

---

## Limitations

- Only plain-text, UTF-8 log files are supported. Binary, compressed (`.gz`), or syslog-binary formats are not supported.
- Message normalization is heuristic. Highly dynamic messages (e.g., free-form exception tracebacks) may still appear as separate entries.
- Apache/Nginx error logs (as opposed to access logs) use a different format and are not currently supported.
- Very large files (>500 MB) may be slow, as the entire file is read into memory. For large files, pre-filter to a relevant time range with `grep` first.
- The skill reports and interprets findings; it does not suggest code fixes or modify any files.

---

## Skill folder structure

```
.agents/
└── skills/
    └── log-error-digest/
        ├── SKILL.md
        ├── scripts/
        │   └── digest_log.py
        └── references/
            └── supported-formats.md

sample_logs/
├── app.log             # Normal case: mixed INFO/WARNING/ERROR traffic
├── spike.log           # Edge case: error burst at 02:00 AM
└── no_timestamps.log   # Caution case: no timestamps, graceful degradation
```

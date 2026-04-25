# Supported Log Formats

`digest_log.py` auto-detects the format on a line-by-line basis using the patterns below.
Lines that match none of the patterns are counted as unparseable and skipped.

---

## Format 1: Python `logging` module

**Pattern:**
```
YYYY-MM-DD HH:MM:SS,mmm - LEVEL - module - message
YYYY-MM-DD HH:MM:SS,mmm - LEVEL - message
```

**Regex (simplified):**
```
^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[,\.]\d+ \s*-\s* LEVEL \s*-\s* (.+)$
```

**Example:**
```
2024-01-15 10:23:45,123 - ERROR - app.db - Connection refused to db:5432
2024-01-15 10:24:01,456 - WARNING - app.cache - Cache miss rate above threshold: 0.82
```

**Notes:**
- Both comma and dot millisecond separators are supported.
- Module name field is optional; the pattern tries both with and without it.

---

## Format 2: Apache / Nginx access log (Combined Log Format)

**Pattern:**
```
IP - - [DD/Mon/YYYY:HH:MM:SS +ZZZZ] "METHOD /path HTTP/1.1" STATUS bytes
```

**Regex (simplified):**
```
^\S+ \s \S+ \s \S+ \s \[(\d{2}/\w+/\d{4}:\d{2}:\d{2}:\d{2})[^\]]*\] \s "[^"]+" \s (\d{3})
```

**Example:**
```
192.168.1.10 - alice [15/Jan/2024:10:23:45 +0000] "GET /api/users HTTP/1.1" 200 1024
10.0.0.1 - - [15/Jan/2024:02:01:33 +0000] "POST /api/orders HTTP/1.1" 500 512
```

**Level mapping:**
| HTTP status range | Mapped level |
|-------------------|--------------|
| 5xx | ERROR |
| 4xx | WARNING |
| 1xx–3xx | INFO |

---

## Format 3: Generic bracket prefix

**Pattern:**
```
[LEVEL] YYYY-MM-DD HH:MM:SS message
[LEVEL] message
```

**Regex (simplified):**
```
^\[LEVEL\] (\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})? \s* (.+)$
```

**Example:**
```
[ERROR] 2024-01-15 10:23:45 Failed to connect to upstream service
[WARNING] Retry attempt 3 of 5
[INFO] Server started on port 8080
```

**Notes:**
- Timestamp is optional in this format. If absent, the entry is still counted but excluded from time-window analysis.

---

## Format 4: Syslog (basic)

**Pattern:**
```
Mon DD HH:MM:SS hostname service[pid]: message
```

**Example:**
```
Jan 15 10:23:45 webserver nginx[1234]: connect() failed (111: Connection refused)
```

**Notes:**
- All syslog lines are mapped to INFO level. Keyword-based severity detection is not applied.
- Year is not present in standard syslog; the script uses the current year when parsing.

---

## Message Normalization

Before deduplication, messages are normalized to group dynamic variants of the same error:

| Pattern removed | Example before | Example after |
|-----------------|----------------|---------------|
| UUIDs | `request id=a1b2c3d4-...` | `request id=<N>` |
| Hex addresses | `at 0x7f3b2a1c` | `at <N>` |
| IP addresses | `from 10.0.0.42` | `from <N>` |
| Embedded timestamps | `at 2024-01-15 10:23:45` | `at <N>` |
| Plain numbers | `timeout after 30s` | `timeout after <N>s` |

This ensures that `Connection refused to db:5432` and `Connection refused to db:5433` are counted together.

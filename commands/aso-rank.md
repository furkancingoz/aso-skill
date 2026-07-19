# /aso-rank - Keyword Ranking Tracker

Track your app's App Store search ranking for keywords over time. Detects
drops between checks and reports trends. Uses the free iTunes Search API —
no credentials required.

## Usage

```bash
/aso-rank check                   # Check all tracked keywords
/aso-rank check "todo list,tasks" # Check specific keywords
/aso-rank history "todo list"     # Time series for one keyword
/aso-rank report                  # Trend report for all keywords
/aso-rank drops                   # Show ranking drops since last check
```

## Options

```bash
--app <name|id>                   # Target app (default: from ~/.aso context)
--country us                      # Storefront (default: us)
--threshold 3                     # Min positions dropped to alert (drops)
```

## Subcommands

### check - Record Current Rankings

Searches the App Store for each keyword (top 200 results) and records the
app's position as a timestamped snapshot.

```
/aso-rank check "todo list,task manager,daily planner"

📊 Ranking Check - MyApp (us)
─────────────────────────────────────────
Keyword            Rank    Prev    Δ
─────────────────────────────────────────
todo list          #12     #14     ▲ +2
task manager       #31     #29     ▼ -2
daily planner      #8      #8      ─ 0
habit tracker      —       #187    ⚠️ OUT
─────────────────────────────────────────
Snapshots saved to ~/.aso/rankings.json
```

### history - Keyword Time Series

```
/aso-rank history "todo list"

📈 "todo list" (us) — 6 snapshots
2026-07-01  #18
2026-07-05  #16
2026-07-08  #14
2026-07-12  #14
2026-07-15  #14
2026-07-19  #12   ▲ trending up
```

### report - Full Trend Report

```
/aso-rank report

📊 Ranking Report - MyApp
─────────────────────────────────────────
Best:     "daily planner" #8 (stable)
Rising:   "todo list" #12 (▲2 since last)
Falling:  "task manager" #31 (▼2)
Lost:     "habit tracker" (was #187)

Tracked: 4 keywords | 2 countries | 24 snapshots
```

### drops - Drop Alerts

Compares the last two snapshots per keyword and reports drops of
`--threshold` positions or more (default 3), worst first.

## Agent Behavior

1. **Resolve the app**: if `--app` is a name, look up the iTunes ID via
   `lib/itunes_api.py` search; confirm with the user on ambiguity.
2. **Default keyword set**: with no keywords given, re-check every keyword
   already tracked in `~/.aso/rankings.json`; if empty, offer to seed from
   the current keyword field (`/aso` output or ASC metadata).
3. **Use `lib/rank_tracker.py`** for all checks and storage — never scrape.
4. **Interpret, don't just dump**: after `check`, highlight meaningful moves
   (new top-10 entries, drops ≥3, fell out of results) and suggest actions.
5. **Rate limits**: iTunes Search API is unauthenticated — pause between
   many keywords (~20/min is safe).

## Python API

```python
from lib.rank_tracker import RankTracker

tracker = RankTracker()

# Check + record snapshots
results = tracker.check_rankings("572688855", ["todo list", "tasks"], country="us")

# Drops since previous check (≥3 positions)
drops = tracker.detect_drops("572688855", threshold=3)

# Trend report
report = tracker.report("572688855")
```

## Notes

- Rank = position in iTunes Search API results, which closely mirrors but is
  not identical to on-device App Store search. Treat as directional.
- Apps below position 200 are recorded as unranked (`—`).
- Snapshots accumulate locally; pair with `/aso-watch` (roadmap) or a cron
  job for scheduled checks.

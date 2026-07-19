# /aso-watch - Competitor Monitoring

Watch competitor apps for metadata changes: new versions, price moves,
description/keyword edits, rating shifts, screenshot refreshes. v1 uses the
free iTunes Lookup API — no credentials, no scraping.

## Usage

```bash
/aso-watch add "Todoist"          # Add competitor (name or iTunes ID)
/aso-watch check                  # Snapshot all + show changes
/aso-watch report                 # Watch list status
/aso-watch remove <id>            # Stop watching
```

## Subcommands

### add - Watch a Competitor

```
/aso-watch add "Todoist"

🔍 Found: Todoist: To-Do List & Planner (572688855)
   ⭐ 4.8 (312k) | Free | Productivity
✅ Watching. First snapshot recorded.
```

Name lookups resolve via iTunes search; on multiple matches, the agent shows
the top 3 and asks.

### check - Detect Changes

```
/aso-watch check

📸 Snapshot: 4/4 apps checked
─────────────────────────────────────────
⚠️ Todoist — 2 changes
   📝 Description updated
      + added: "AI-powered scheduling", "calendar sync"
      - removed: "location reminders"
   🔢 Version: 8.3.1 → 8.4.0

⚠️ Any.do — 1 change
   💰 Price: Free → $2.99

✅ TickTick — no changes
✅ Things 3 — no changes
─────────────────────────────────────────
💡 Todoist is pushing AI keywords — consider "ai planner"
   coverage in your keyword field (/aso-rank check "ai planner").
```

### report - Watch List Status

```
/aso-watch report

👀 Watching 4 competitors
─────────────────────────────────────────
App          Ver     Price   ⭐      Last Check    Δ
Todoist      8.4.0   Free    4.8    2h ago        2
Any.do       6.1.2   $2.99   4.6    2h ago        1
TickTick     7.0.0   Free    4.7    2h ago        0
Things 3     3.19    $9.99   4.9    2h ago        0
```

## Agent Behavior

1. **Use `lib/competitor_watch.py`** for all storage and diffing — the store
   lives at `~/.aso/competitors.json`.
2. **Resolve names to IDs** via `lib/itunes_api.py` search; confirm on
   ambiguity.
3. **Interpret description diffs**: don't dump raw 4000-char diffs — extract
   added/removed phrases and flag likely keyword strategy changes
   (`extract_keywords_from_description` helps).
4. **Always end `check` with insight**: what the changes mean for the user's
   app and one concrete suggested action.
5. **Scheduling**: for recurring checks, suggest `/loop` or a cron job
   calling `python3 lib/competitor_watch.py check`.

## Python API

```python
from lib.competitor_watch import CompetitorWatch

watch = CompetitorWatch()
watch.add("572688855", label="Todoist")
watch.snapshot_all()          # fetch + record all watched apps
changes = watch.diff_all()    # Change objects, description edits first
report = watch.report()
```

## Notes & Limits

- iTunes Lookup API exposes public listing data only: no keyword field, no
  subtitle, no download numbers. Description edits are the best proxy for
  keyword strategy changes.
- Subtitle/screenshot-level visual tracking needs Playwright scraping —
  planned as v2 (see roadmap). Note: the Lookup API currently returns empty
  `screenshotUrls` for many apps, so `screenshot_count` diffs are unreliable
  until v2.
- Rating changes below 0.05 are filtered as noise; rating_count growth is
  never reported as a "change".

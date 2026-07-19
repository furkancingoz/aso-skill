# /aso-pages - Custom Product Pages & In-App Events

Manage the two modern ASO levers beyond default metadata: Custom Product
Pages (up to 35 alternate product pages for ad/link targeting) and In-App
Events (time-limited events surfaced in App Store search and editorial).

## Usage

```bash
/aso-pages list                   # List CPPs and events
/aso-pages cpp create "Fitness Angle"
/aso-pages cpp publish <id>       # Make CPP visible
/aso-pages event create           # Interactive event wizard
/aso-pages event list
```

## Custom Product Pages

### Why CPPs Matter
- Each CPP gets its own URL (`?ppid=...`) for ads, social, email
- Different screenshots/promo text per audience — same binary
- Apple Search Ads can target ad variations to specific CPPs
- Conversion data per page in App Analytics

### Commands

```bash
/aso-pages cpp list               # List pages + visibility + URLs
/aso-pages cpp create "Name"      # Create draft page
/aso-pages cpp publish <id>       # visible=true
/aso-pages cpp hide <id>          # visible=false
/aso-pages cpp delete <id>
```

### Workflow

```
/aso-pages cpp create "Yoga Audience"

📄 Created CPP: "Yoga Audience" (hidden draft)
─────────────────────────────────────────
Next steps:
1. /aso-assets screenshots --cpp <id>   # Audience-specific screenshots
2. Set promo text for the draft version
3. /aso-pages cpp publish <id>
4. Use URL in ads: https://apps.apple.com/app/id123?ppid=<uuid>
─────────────────────────────────────────
```

## In-App Events

### Event Metadata Limits

| Field | Limit |
|-------|-------|
| Name | 30 |
| Short description | 50 |
| Long description | 120 |

### Badges
`LIVE_EVENT` `CHALLENGE` `COMPETITION` `NEW_SEASON` `MAJOR_UPDATE`
`SPECIAL_EVENT` `PREMIERE`

### Commands

```bash
/aso-pages event list             # List events + states
/aso-pages event create           # Interactive: badge, dates, copy
/aso-pages event localize <id> tr,de
/aso-pages event delete <id>      # Draft/rejected only
```

### Interactive Create

```
/aso-pages event create

🎪 New In-App Event
─────────────────────────────────────────
1. Reference name: Summer Challenge 2026
2. Badge: CHALLENGE
3. Event window: 2026-08-01 → 2026-08-14 (USA, GBR)
4. Publish start: 2026-07-25 (visible before start)
5. Deep link: myapp://challenge/summer
6. Copy (generated, within limits):
   Name (24/30):  Summer Step Challenge
   Short (43/50): Walk 100k steps in two weeks. Join now!
   Long (98/120): Compete with friends, earn exclusive badges,
                  and unlock the summer theme. Free for all users.

[1] Create draft  [2] Edit  [3] Cancel
```

## Agent Behavior

1. **Use `lib/asc_api.py`** — CPP: `list/create/update/delete_custom_product_page`,
   `get_custom_product_page_versions`; Events: `list_app_events`,
   `create_app_event`, `create_app_event_localization`, `delete_app_event`.
2. **Validate limits before create**: event copy limits (30/50/120) are hard
   API errors — generate copy within limits, show char counts.
3. **Generate copy with keyword awareness**: event name/short description are
   indexed for App Store search — pull high-priority keywords from
   `/aso-rank` data or keyword engine output where natural.
4. **Dates are ISO 8601 with timezone**; publishStart must precede eventStart.
5. **Preview before create** — show the full payload summary and confirm.
6. **CPP screenshots** reuse the `/aso-assets screenshots` pipeline against
   the CPP version's localization instead of the default page.

## Python API

```python
from lib.asc_api import ASCClient

client = ASCClient()

# Custom Product Pages
pages = client.list_custom_product_pages(app_id)
page = client.create_custom_product_page(app_id, "Yoga Audience")
client.update_custom_product_page(page["data"]["id"], visible=True)

# In-App Events
event = client.create_app_event(
    app_id,
    reference_name="Summer Challenge 2026",
    badge="CHALLENGE",
    territory_schedules=[{
        "territories": ["USA", "GBR"],
        "publishStart": "2026-07-25T00:00:00Z",
        "eventStart": "2026-08-01T00:00:00Z",
        "eventEnd": "2026-08-14T00:00:00Z",
    }],
    deep_link="myapp://challenge/summer",
)
client.create_app_event_localization(
    event["data"]["id"], "en-US",
    name="Summer Step Challenge",
    short_description="Walk 100k steps in two weeks. Join now!",
    long_description="Compete with friends, earn exclusive badges, and unlock the summer theme. Free for all users.",
)
```

## Notes

- Max 35 CPPs per app; events need App Review approval before going live.
- Event submission for review happens via the version-independent review
  submission flow in App Store Connect (UI) — the API creates drafts and
  localizations; check state with `/aso-pages event list`.

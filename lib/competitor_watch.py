#!/usr/bin/env python3
"""
Competitor Watch for ASO

Monitors competitor apps for metadata changes via the iTunes Lookup API.
Each check stores a snapshot; diffs between the last two snapshots surface
version bumps, price changes, description/keyword edits, rating shifts and
screenshot updates.

Storage: ~/.aso/competitors.json

Usage:
    from lib.competitor_watch import CompetitorWatch

    watch = CompetitorWatch()
    watch.add("572688855", label="Todoist")
    watch.snapshot_all()
    changes = watch.diff("572688855")
"""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from lib.itunes_api import iTunesAPI, AppData
except ImportError:
    from itunes_api import iTunesAPI, AppData


DEFAULT_STORE_PATH = "~/.aso/competitors.json"

# Fields captured per snapshot (from AppData)
SNAPSHOT_FIELDS = [
    "app_name", "version", "price", "currency", "rating", "rating_count",
    "description", "primary_genre", "genres",
]

# Rating shifts smaller than this are noise, not a change
RATING_EPSILON = 0.05


@dataclass
class Change:
    """A detected change between two snapshots."""
    app_id: str
    label: str
    field: str
    old: Any
    new: Any
    detected_at: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "app_id": self.app_id,
            "label": self.label,
            "field": self.field,
            "old": self.old,
            "new": self.new,
            "detected_at": self.detected_at,
        }


class CompetitorWatch:
    """Track competitor app metadata over time and detect changes."""

    def __init__(self, store_path: str = DEFAULT_STORE_PATH, country: str = "us"):
        self.store_path = Path(os.path.expanduser(store_path))
        self.country = country
        self._store = self._load_store()

    # -------------------------------------------------------------------------
    # Storage
    # -------------------------------------------------------------------------

    def _load_store(self) -> Dict[str, Any]:
        if self.store_path.exists():
            try:
                with open(self.store_path) as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                return {}
        return {"watched": {}, "snapshots": {}}

    def _save_store(self) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.store_path, "w") as f:
            json.dump(self._store, f, indent=2, ensure_ascii=False)

    # -------------------------------------------------------------------------
    # Watch list
    # -------------------------------------------------------------------------

    def add(self, app_id: str, label: str = "") -> None:
        """Add an app to the watch list."""
        self._store.setdefault("watched", {})[str(app_id)] = label or str(app_id)
        self._save_store()

    def remove(self, app_id: str) -> None:
        """Remove an app and its snapshot history."""
        self._store.get("watched", {}).pop(str(app_id), None)
        self._store.get("snapshots", {}).pop(str(app_id), None)
        self._save_store()

    def watched(self) -> Dict[str, str]:
        """Map of watched app_id → label."""
        return dict(self._store.get("watched", {}))

    # -------------------------------------------------------------------------
    # Snapshots
    # -------------------------------------------------------------------------

    def _app_to_snapshot(self, app: AppData) -> Dict[str, Any]:
        data = app.to_dict()
        snap = {field: data.get(field) for field in SNAPSHOT_FIELDS}
        snap["screenshot_count"] = len(data.get("screenshots") or [])
        snap["date"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return snap

    def record_snapshot(self, app_id: str, snap: Dict[str, Any]) -> None:
        """Append a prepared snapshot (also used by tests/offline flows)."""
        series = self._store.setdefault("snapshots", {}).setdefault(str(app_id), [])
        series.append(snap)
        self._save_store()

    def snapshot_all(self) -> Dict[str, Optional[Dict[str, Any]]]:
        """Fetch and record a snapshot for every watched app.

        Returns app_id → snapshot (None when the lookup failed).
        """
        ids = list(self.watched().keys())
        if not ids:
            return {}

        api = iTunesAPI(country=self.country)
        apps = {str(a.app_id): a for a in api.get_apps_by_ids(ids)}

        results: Dict[str, Optional[Dict[str, Any]]] = {}
        for app_id in ids:
            app = apps.get(app_id)
            if app is None:
                results[app_id] = None
                continue
            snap = self._app_to_snapshot(app)
            self.record_snapshot(app_id, snap)
            results[app_id] = snap
        return results

    # -------------------------------------------------------------------------
    # Diffing
    # -------------------------------------------------------------------------

    def diff(self, app_id: str) -> List[Change]:
        """Changes between the last two snapshots of one app."""
        series = self._store.get("snapshots", {}).get(str(app_id), [])
        if len(series) < 2:
            return []

        prev, curr = series[-2], series[-1]
        label = self.watched().get(str(app_id), str(app_id))
        detected_at = curr.get("date", "")
        changes: List[Change] = []

        for field in SNAPSHOT_FIELDS + ["screenshot_count"]:
            old, new = prev.get(field), curr.get(field)
            if old == new:
                continue
            # Rating noise filter
            if field == "rating" and old is not None and new is not None:
                if abs(float(new) - float(old)) < RATING_EPSILON:
                    continue
            # rating_count always grows; only meaningful as context, skip
            if field == "rating_count":
                continue
            changes.append(Change(str(app_id), label, field, old, new, detected_at))

        return changes

    def diff_all(self) -> List[Change]:
        """Changes across all watched apps, description edits first."""
        all_changes: List[Change] = []
        for app_id in self.watched():
            all_changes.extend(self.diff(app_id))

        priority = {"description": 0, "app_name": 1, "version": 2, "price": 3}
        all_changes.sort(key=lambda c: priority.get(c.field, 9))
        return all_changes

    def report(self) -> Dict[str, Any]:
        """Summary: latest snapshot + pending changes per watched app."""
        rows = []
        for app_id, label in self.watched().items():
            series = self._store.get("snapshots", {}).get(app_id, [])
            latest = series[-1] if series else None
            rows.append({
                "app_id": app_id,
                "label": label,
                "snapshots": len(series),
                "last_checked": latest.get("date") if latest else None,
                "version": latest.get("version") if latest else None,
                "price": latest.get("price") if latest else None,
                "rating": latest.get("rating") if latest else None,
                "changes_since_previous": len(self.diff(app_id)),
            })
        return {"watched": len(rows), "apps": rows}


def main():
    """CLI:
    python3 competitor_watch.py add <app_id> [label]
    python3 competitor_watch.py check
    python3 competitor_watch.py report
    """
    import sys

    if len(sys.argv) < 2:
        print(main.__doc__)
        sys.exit(1)

    watch = CompetitorWatch()
    cmd = sys.argv[1]

    if cmd == "add" and len(sys.argv) >= 3:
        label = sys.argv[3] if len(sys.argv) > 3 else ""
        watch.add(sys.argv[2], label)
        print(f"✅ Watching {sys.argv[2]} {label}")
    elif cmd == "check":
        snaps = watch.snapshot_all()
        print(f"📸 Snapshotted {sum(1 for s in snaps.values() if s)}/{len(snaps)} apps")
        changes = watch.diff_all()
        if not changes:
            print("No changes since last check.")
        for c in changes:
            print(f"⚠️  {c.label}: {c.field} changed")
    elif cmd == "report":
        print(json.dumps(watch.report(), indent=2, ensure_ascii=False))
    else:
        print(main.__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Keyword Ranking Tracker for ASO

Tracks an app's search ranking position for keywords over time using the
iTunes Search API. Snapshots are stored as a local time series so rank
changes and drops can be detected between checks.

Storage: ~/.aso/rankings.json

Usage:
    from lib.rank_tracker import RankTracker

    tracker = RankTracker()
    results = tracker.check_rankings("572688855", ["todo list", "tasks"], country="us")
    drops = tracker.detect_drops("572688855", threshold=3)
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from lib.itunes_api import iTunesAPI
except ImportError:
    from itunes_api import iTunesAPI


DEFAULT_STORE_PATH = "~/.aso/rankings.json"
MAX_SEARCH_DEPTH = 200  # iTunes Search API max results per query


@dataclass
class RankResult:
    """Ranking result for a single keyword check."""
    keyword: str
    rank: Optional[int]        # 1-based position, None = not in top MAX_SEARCH_DEPTH
    country: str
    checked_at: str            # ISO 8601 UTC
    previous_rank: Optional[int] = None

    @property
    def delta(self) -> Optional[int]:
        """Positive = improved (moved up), negative = dropped."""
        if self.rank is None or self.previous_rank is None:
            return None
        return self.previous_rank - self.rank

    def to_dict(self) -> Dict[str, Any]:
        return {
            "keyword": self.keyword,
            "rank": self.rank,
            "country": self.country,
            "checked_at": self.checked_at,
            "previous_rank": self.previous_rank,
            "delta": self.delta,
        }


@dataclass
class RankDrop:
    """A detected ranking drop between the last two checks."""
    keyword: str
    country: str
    from_rank: int
    to_rank: Optional[int]     # None = fell out of results entirely
    dropped_by: Optional[int]  # None when app fell out of results

    def to_dict(self) -> Dict[str, Any]:
        return {
            "keyword": self.keyword,
            "country": self.country,
            "from_rank": self.from_rank,
            "to_rank": self.to_rank,
            "dropped_by": self.dropped_by,
        }


class RankTracker:
    """Track keyword rankings over time via the iTunes Search API."""

    def __init__(self, store_path: str = DEFAULT_STORE_PATH):
        self.store_path = Path(os.path.expanduser(store_path))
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
        return {}

    def _save_store(self) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.store_path, "w") as f:
            json.dump(self._store, f, indent=2, ensure_ascii=False)

    def _series(self, app_id: str, keyword: str, country: str) -> List[Dict[str, Any]]:
        """Get (creating if needed) the snapshot list for app/keyword/country."""
        app_entry = self._store.setdefault(str(app_id), {})
        key = f"{keyword.lower().strip()}|{country.lower()}"
        return app_entry.setdefault(key, [])

    # -------------------------------------------------------------------------
    # Checking
    # -------------------------------------------------------------------------

    def check_keyword(
        self,
        app_id: str,
        keyword: str,
        country: str = "us",
        depth: int = MAX_SEARCH_DEPTH,
    ) -> RankResult:
        """
        Check the app's current rank for one keyword and record a snapshot.

        Args:
            app_id: iTunes app ID (numeric string)
            keyword: search term to check
            country: two-letter storefront code
            depth: how deep to search (max 200)

        Returns:
            RankResult with current and previous rank
        """
        api = iTunesAPI(country=country)
        results = api.search_apps(keyword, limit=min(depth, MAX_SEARCH_DEPTH))

        rank: Optional[int] = None
        for position, app in enumerate(results, start=1):
            if str(app.app_id) == str(app_id):
                rank = position
                break

        series = self._series(app_id, keyword, country)
        previous_rank = series[-1]["rank"] if series else None

        checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        series.append({"date": checked_at, "rank": rank})
        self._save_store()

        return RankResult(
            keyword=keyword,
            rank=rank,
            country=country,
            checked_at=checked_at,
            previous_rank=previous_rank,
        )

    def check_rankings(
        self,
        app_id: str,
        keywords: List[str],
        country: str = "us",
    ) -> List[RankResult]:
        """Check rank for multiple keywords, recording snapshots for each."""
        return [self.check_keyword(app_id, kw, country) for kw in keywords]

    # -------------------------------------------------------------------------
    # Analysis
    # -------------------------------------------------------------------------

    def history(
        self,
        app_id: str,
        keyword: str,
        country: str = "us",
    ) -> List[Dict[str, Any]]:
        """Return the recorded time series for one keyword (oldest first)."""
        return list(self._series(app_id, keyword, country))

    def tracked_keywords(self, app_id: str) -> List[Dict[str, str]]:
        """List keyword/country pairs with recorded history for an app."""
        entries = []
        for key in self._store.get(str(app_id), {}):
            keyword, _, country = key.rpartition("|")
            entries.append({"keyword": keyword, "country": country})
        return entries

    def detect_drops(self, app_id: str, threshold: int = 3) -> List[RankDrop]:
        """
        Find keywords that dropped between the last two snapshots.

        Args:
            app_id: iTunes app ID
            threshold: minimum positions dropped to report

        Returns:
            List of RankDrop, worst drops first
        """
        drops: List[RankDrop] = []
        for key, series in self._store.get(str(app_id), {}).items():
            if len(series) < 2:
                continue
            prev, curr = series[-2]["rank"], series[-1]["rank"]
            if prev is None:
                continue  # was not ranked before; nothing to drop from
            keyword, _, country = key.rpartition("|")
            if curr is None:
                drops.append(RankDrop(keyword, country, prev, None, None))
            elif curr - prev >= threshold:
                drops.append(RankDrop(keyword, country, prev, curr, curr - prev))

        # Fell-out-of-results first, then largest numeric drops
        drops.sort(key=lambda d: (d.to_rank is not None, -(d.dropped_by or 0)))
        return drops

    def report(self, app_id: str) -> Dict[str, Any]:
        """Summary report: latest rank + trend per tracked keyword."""
        rows = []
        for key, series in self._store.get(str(app_id), {}).items():
            if not series:
                continue
            keyword, _, country = key.rpartition("|")
            latest = series[-1]
            previous = series[-2]["rank"] if len(series) >= 2 else None
            delta = None
            if latest["rank"] is not None and previous is not None:
                delta = previous - latest["rank"]
            rows.append({
                "keyword": keyword,
                "country": country,
                "rank": latest["rank"],
                "previous_rank": previous,
                "delta": delta,
                "checked_at": latest["date"],
                "snapshots": len(series),
            })

        rows.sort(key=lambda r: (r["rank"] is None, r["rank"] or 0))
        return {"app_id": str(app_id), "keywords": rows}


def main():
    """CLI: python3 rank_tracker.py <app_id> <keyword> [country]"""
    import sys

    if len(sys.argv) < 3:
        print("Usage: python3 rank_tracker.py <app_id> <keyword> [country]")
        print("       python3 rank_tracker.py <app_id> --report")
        sys.exit(1)

    app_id = sys.argv[1]
    tracker = RankTracker()

    if sys.argv[2] == "--report":
        print(json.dumps(tracker.report(app_id), indent=2, ensure_ascii=False))
        return

    keyword = sys.argv[2]
    country = sys.argv[3] if len(sys.argv) > 3 else "us"
    result = tracker.check_keyword(app_id, keyword, country)
    print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

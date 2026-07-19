"""Tests for lib/competitor_watch.py — offline, injected snapshots only."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lib.competitor_watch import CompetitorWatch


BASE_SNAP = {
    "app_name": "Todoist",
    "version": "8.3.1",
    "price": 0.0,
    "currency": "USD",
    "rating": 4.8,
    "rating_count": 312000,
    "description": "The best todo list app.",
    "primary_genre": "Productivity",
    "genres": ["Productivity", "Business"],
    "screenshot_count": 8,
    "date": "2026-07-01T00:00:00+00:00",
}


class CompetitorWatchTestCase(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.store.close()
        Path(self.store.name).unlink()
        self.watch = CompetitorWatch(store_path=self.store.name)
        self.watch.add("111", label="Todoist")

    def tearDown(self):
        Path(self.store.name).unlink(missing_ok=True)

    def _snap(self, **overrides):
        snap = dict(BASE_SNAP)
        snap.update(overrides)
        return snap


class TestWatchList(CompetitorWatchTestCase):
    def test_add_and_list(self):
        self.assertEqual(self.watch.watched(), {"111": "Todoist"})

    def test_remove_clears_history(self):
        self.watch.record_snapshot("111", self._snap())
        self.watch.remove("111")
        self.assertEqual(self.watch.watched(), {})
        self.assertEqual(self.watch.diff("111"), [])


class TestDiff(CompetitorWatchTestCase):
    def test_no_changes(self):
        self.watch.record_snapshot("111", self._snap())
        self.watch.record_snapshot("111", self._snap(date="d2"))
        self.assertEqual(self.watch.diff("111"), [])

    def test_version_bump_detected(self):
        self.watch.record_snapshot("111", self._snap())
        self.watch.record_snapshot("111", self._snap(version="8.4.0"))
        changes = self.watch.diff("111")
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0].field, "version")
        self.assertEqual(changes[0].old, "8.3.1")
        self.assertEqual(changes[0].new, "8.4.0")

    def test_price_change_detected(self):
        self.watch.record_snapshot("111", self._snap())
        self.watch.record_snapshot("111", self._snap(price=2.99))
        fields = [c.field for c in self.watch.diff("111")]
        self.assertIn("price", fields)

    def test_description_edit_detected(self):
        self.watch.record_snapshot("111", self._snap())
        self.watch.record_snapshot(
            "111", self._snap(description="AI-powered todo list app.")
        )
        fields = [c.field for c in self.watch.diff("111")]
        self.assertIn("description", fields)

    def test_rating_noise_filtered(self):
        self.watch.record_snapshot("111", self._snap(rating=4.80))
        self.watch.record_snapshot("111", self._snap(rating=4.83))
        self.assertEqual(self.watch.diff("111"), [])

    def test_rating_real_shift_detected(self):
        self.watch.record_snapshot("111", self._snap(rating=4.8))
        self.watch.record_snapshot("111", self._snap(rating=4.5))
        fields = [c.field for c in self.watch.diff("111")]
        self.assertIn("rating", fields)

    def test_rating_count_growth_never_reported(self):
        self.watch.record_snapshot("111", self._snap(rating_count=100))
        self.watch.record_snapshot("111", self._snap(rating_count=200))
        self.assertEqual(self.watch.diff("111"), [])

    def test_single_snapshot_no_diff(self):
        self.watch.record_snapshot("111", self._snap())
        self.assertEqual(self.watch.diff("111"), [])


class TestDiffAllOrdering(CompetitorWatchTestCase):
    def test_description_changes_sort_first(self):
        self.watch.add("222", label="Any.do")
        self.watch.record_snapshot("111", self._snap())
        self.watch.record_snapshot("111", self._snap(version="9.0"))
        self.watch.record_snapshot("222", self._snap(app_name="Any.do"))
        self.watch.record_snapshot(
            "222", self._snap(app_name="Any.do", description="New copy.")
        )
        changes = self.watch.diff_all()
        self.assertEqual(changes[0].field, "description")


class TestReport(CompetitorWatchTestCase):
    def test_report_counts(self):
        self.watch.record_snapshot("111", self._snap())
        self.watch.record_snapshot("111", self._snap(version="8.4.0"))
        report = self.watch.report()
        self.assertEqual(report["watched"], 1)
        row = report["apps"][0]
        self.assertEqual(row["snapshots"], 2)
        self.assertEqual(row["changes_since_previous"], 1)
        self.assertEqual(row["version"], "8.4.0")


if __name__ == "__main__":
    unittest.main()

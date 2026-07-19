"""Tests for lib/rank_tracker.py — offline, injected snapshots only."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lib.rank_tracker import RankTracker


class RankTrackerTestCase(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.store.close()
        Path(self.store.name).unlink()  # tracker should handle missing file
        self.tracker = RankTracker(store_path=self.store.name)

    def tearDown(self):
        Path(self.store.name).unlink(missing_ok=True)

    def _inject(self, app_id, keyword, country, ranks):
        series = self.tracker._series(app_id, keyword, country)
        series.extend({"date": f"d{i}", "rank": r} for i, r in enumerate(ranks))
        self.tracker._save_store()


class TestDropDetection(RankTrackerTestCase):
    def test_drop_at_threshold_reported(self):
        self._inject("1", "alpha", "us", [5, 8])  # dropped 3
        drops = self.tracker.detect_drops("1", threshold=3)
        self.assertEqual(len(drops), 1)
        self.assertEqual(drops[0].dropped_by, 3)

    def test_drop_below_threshold_ignored(self):
        self._inject("1", "alpha", "us", [5, 7])  # dropped 2
        self.assertEqual(self.tracker.detect_drops("1", threshold=3), [])

    def test_improvement_not_reported(self):
        self._inject("1", "alpha", "us", [10, 4])
        self.assertEqual(self.tracker.detect_drops("1", threshold=1), [])

    def test_fell_out_of_results(self):
        self._inject("1", "alpha", "us", [40, None])
        drops = self.tracker.detect_drops("1")
        self.assertEqual(len(drops), 1)
        self.assertIsNone(drops[0].to_rank)

    def test_never_ranked_is_not_a_drop(self):
        self._inject("1", "alpha", "us", [None, None])
        self.assertEqual(self.tracker.detect_drops("1"), [])

    def test_fell_out_sorts_before_numeric_drops(self):
        self._inject("1", "alpha", "us", [5, 20])     # big numeric drop
        self._inject("1", "beta", "us", [100, None])  # fell out
        drops = self.tracker.detect_drops("1")
        self.assertEqual(drops[0].keyword, "beta")
        self.assertEqual(drops[1].keyword, "alpha")

    def test_single_snapshot_no_drop(self):
        self._inject("1", "alpha", "us", [5])
        self.assertEqual(self.tracker.detect_drops("1"), [])


class TestReport(RankTrackerTestCase):
    def test_report_sorted_ranked_first(self):
        self._inject("1", "unranked", "us", [None])
        self._inject("1", "third", "us", [3])
        self._inject("1", "tenth", "us", [10])
        rows = self.tracker.report("1")["keywords"]
        self.assertEqual([r["keyword"] for r in rows], ["third", "tenth", "unranked"])

    def test_delta_positive_means_improved(self):
        self._inject("1", "alpha", "us", [10, 4])
        row = self.tracker.report("1")["keywords"][0]
        self.assertEqual(row["delta"], 6)

    def test_keyword_case_normalized(self):
        self._inject("1", "Todo List", "US", [5])
        history = self.tracker.history("1", "todo list", "us")
        self.assertEqual(len(history), 1)


class TestPersistence(RankTrackerTestCase):
    def test_store_survives_reload(self):
        self._inject("1", "alpha", "us", [5, 8])
        reloaded = RankTracker(store_path=self.store.name)
        self.assertEqual(len(reloaded.history("1", "alpha", "us")), 2)

    def test_corrupt_store_returns_empty(self):
        Path(self.store.name).write_text("{not json")
        tracker = RankTracker(store_path=self.store.name)
        self.assertEqual(tracker.history("1", "alpha", "us"), [])


if __name__ == "__main__":
    unittest.main()

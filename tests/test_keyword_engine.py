"""Tests for lib/keyword_engine.py — validation rules and volume provider."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from lib.keyword_engine import KeywordEngine, Priority


class FakeVolumeProvider:
    """Deterministic provider: real data for one keyword only."""

    def volume_for(self, keyword):
        return "low" if keyword == "todo list" else None


class TestVolumeEstimation(unittest.TestCase):
    def test_provider_overrides_heuristic(self):
        engine = KeywordEngine(volume_provider=FakeVolumeProvider())
        # Heuristic would say "high" (productivity category); provider says low
        self.assertEqual(engine._estimate_volume("todo list", "productivity"), "low")

    def test_provider_none_falls_back_to_heuristic(self):
        engine = KeywordEngine(volume_provider=FakeVolumeProvider())
        no_provider = KeywordEngine()
        for kw in ["task manager", "obscure phrase", "fitness plan"]:
            self.assertEqual(
                engine._estimate_volume(kw, "productivity"),
                no_provider._estimate_volume(kw, "productivity"),
            )

    def test_no_provider_uses_heuristic(self):
        engine = KeywordEngine()
        self.assertEqual(engine._estimate_volume("todo list", "productivity"), "high")


class TestAnalyzeKeywords(unittest.TestCase):
    def setUp(self):
        self.engine = KeywordEngine()
        self.analysis = self.engine.analyze_keywords(
            seed_keywords=["todo list", "task manager"],
            app_features=["reminders", "projects", "calendar sync"],
            app_name="TaskFlow",
            category="productivity",
        )

    def test_keyword_field_within_apple_limit(self):
        self.assertLessEqual(len(self.analysis.apple_keyword_field), 100)

    def test_keyword_field_no_space_after_comma(self):
        self.assertNotIn(", ", self.analysis.apple_keyword_field)

    def test_title_within_limit(self):
        self.assertLessEqual(len(self.analysis.apple_title_suggestion), 30)

    def test_subtitle_within_limit(self):
        self.assertLessEqual(len(self.analysis.apple_subtitle_suggestion), 30)

    def test_google_title_within_limit(self):
        self.assertLessEqual(len(self.analysis.google_title_suggestion), 50)

    def test_no_duplicate_words_between_title_and_keywords(self):
        title_words = {
            w.lower().strip(":-,")
            for w in self.analysis.apple_title_suggestion.split()
        }
        field_keywords = {
            k for k in self.analysis.apple_keyword_field.split(",") if k
        }
        self.assertFalse(
            title_words & field_keywords,
            f"overlap: {title_words & field_keywords}",
        )

    def test_priorities_are_valid(self):
        for kw in self.analysis.primary_keywords:
            self.assertIn(kw.priority, list(Priority))


if __name__ == "__main__":
    unittest.main()

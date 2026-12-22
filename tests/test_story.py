import calendar
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import constellation as C  # noqa: E402

SPACE = {"made": 1797551400, "kp": {"now": 5.3, "storm": "G1", "forecast_max_24h": 6.0},
         "wind": {"speed_kms": 612.0}, "mag": {"bz_nt": -8.2}}
PLAN = {"bpm": 128.4, "tonic": "A", "mode": "minor"}
CHECK = {"heard": {"bpm": 128.4, "key": "A minor"}, "match": True}


class KpWeek(unittest.TestCase):
    def test_observed_rows_only_and_not_after_made(self):
        made = calendar.timegm(time.strptime("2026-12-21T12:00", "%Y-%m-%dT%H:%M"))
        feeds = {"made": made, "space": {"kp": [["2026-12-21T06:00:00", 2.33, "o"], ["2026-12-21T09:00:00", 3.0, "e"],
                                                ["2026-12-21T12:00:00", 4.0, "o"], ["2026-12-21T15:00:00", 5.0, "o"]]}}
        self.assertEqual(C.kp_week(feeds), [[made - 6 * 3600, 2.33], [made, 4.0]])


class Story(unittest.TestCase):
    def test_city_numbers_add_up_and_storm_is_named(self):
        city = {"population": 856, "ticks": 150, "survivors": 199, "infected": 396, "drowned": 261, "fastest_tick": 104}
        s = C.story(SPACE, PLAN, CHECK, None, city, "X" * 79)
        self.assertIn("storm-struck", s["STORY_SKY"])
        self.assertIn("south", s["STORY_SKY"])
        self.assertIn("856 people", s["STORY_CITY"])
        self.assertIn("The storm cut the radios", s["STORY_CITY"])
        self.assertIn("exactly what was planted", s["STORY_SONG"])
        self.assertIn("skipped", s["STORY_MOOD"])

    def test_mismatch_says_the_build_failed(self):
        s = C.story(SPACE, PLAN, {"heard": {"bpm": 100.0, "key": "D major"}, "match": False}, None, None, "")
        self.assertIn("this build failed", s["STORY_SONG"])


if __name__ == "__main__":
    unittest.main()

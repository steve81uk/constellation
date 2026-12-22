"""sonify.py: fixed, deterministic mapping from a sky to a song (numpy only, no network)."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sonify  # noqa: E402


def sky(speed, bz, kp):
    rows = [[f"2026-12-21T{h:02d}:{m:02d}", speed, 3.0] for h in range(24) for m in (0, 30)]
    mag = [[r[0], 5.0, bz, 0.0] for r in rows]
    return {"wind": rows, "mag": mag, "kp": [[f"2026-12-21T{h:02d}:00", kp, "o"] for h in range(0, 24, 3)]}


class SonifyTests(unittest.TestCase):
    def test_quiet_sky_is_slow_and_major(self):
        p = sonify.plan(sky(300, 1.0, 2.0))
        self.assertEqual((p["bpm"], p["mode"], p["tonic"]), (84.0, "major", "A"))
        self.assertEqual(len(p["wind_kms"]), sonify.BARS)

    def test_storm_sky_is_fast_and_minor(self):
        p = sonify.plan(sky(700, -8.0, 6.0))
        self.assertEqual((p["bpm"], p["mode"]), (140.0, "minor"))

    def test_tempo_is_clamped(self):
        self.assertEqual(sonify.plan(sky(1500, 0, 1))["bpm"], 150.0)

    def test_predicted_kp_is_ignored(self):
        s = sky(400, 0, 2.0)
        s["kp"].append(["2026-12-22T00:00", 8.0, "p"])
        self.assertEqual(sonify.plan(s)["mode"], "major")

    def test_render_is_deterministic_and_stems_sum_to_mix(self):
        p = sonify.plan(sky(500, -4.0, 4.0))
        a, b = sonify.render(p), sonify.render(p)
        self.assertTrue(np.array_equal(a["mix"], b["mix"]))
        self.assertTrue(np.allclose(a["drums"] + a["bass"] + a["synth"], a["mix"]))
        self.assertLessEqual(np.abs(a["mix"]).max(), 0.9)
        self.assertAlmostEqual(len(a["mix"]) / sonify.SR, sonify.BARS * 4 * 60 / p["bpm"] + 1, places=2)


if __name__ == "__main__":
    unittest.main()

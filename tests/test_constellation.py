#!/usr/bin/env python3
"""Self-tests for Constellation self-building verified state loop."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "scripts" / "generate_state.py"


def find_vendor(name: str) -> Path:
    for base in (ROOT / ".vendor" / name, ROOT.parent / name):
        if base.is_dir():
            return base
    raise RuntimeError(f"Vendor directory for {name} not found")


def run_gen(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GEN), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_quiet_and_storm_hysteresis() -> None:
    rmx_dir = find_vendor("relicmix")
    rf_dir = find_vendor("relic-forge")
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        sky_quiet = t / "sky_quiet.json"
        sky_quiet.write_text(json.dumps({
            "schema": "yggdrasil.space/1",
            "made": 1800000000,
            "kp": {"now": 0.8, "nowcast": 0.8, "forecast_max_24h": 2.3, "storm": "G0"},
            "wind": {"speed_kms": 360.0},
            "mag": {"bz_nt": 1.2},
            "aurora": {"max_pct": 12},
        }), encoding="utf-8")

        r1 = run_gen([
            "--root", str(t), "--sky", str(sky_quiet),
            "--relicmix-dir", str(rmx_dir), "--relic-forge-dir", str(rf_dir),
            "--now", "1800000000", "--moments", "250",
        ])
        assert r1.returncode == 0, f"quiet run failed: {r1.stderr}"
        vs = json.loads((t / "state" / "verified_state.json").read_text(encoding="utf-8"))
        assert vs["schema"] == "constellation.verified-state/1"
        assert vs["provenance"]["verified"] is True
        assert vs["provenance"]["targets"] == ["assembly", "algol", "lisp"]
        assert vs["mood"] == "happy"
        assert vs["stage"] == 2
        assert vs["ronin"]["tier"] == "Shizuka"

        bul = json.loads((t / "out" / "bulletin.json").read_text(encoding="utf-8"))
        assert bul["schema"] == "constellation.bulletin/2"
        assert bul["song"]["round_trip"]["match"] is True
        assert bul["city"]["population"] == 500

        reel = json.loads((t / "out" / "night_reel.json").read_text(encoding="utf-8"))
        assert reel["schema"] == "constellation.night-reel/1"
        assert reel["resolution"]["width"] == 1080 and reel["resolution"]["height"] == 1920
        assert reel["frames"][-1]["type"] == "end_card"
        assert (t / "out" / "card.svg").is_file()
        for i in range(1, len(reel["frames"])):
            assert reel["frames"][i]["t_start"] >= reel["frames"][i - 1]["t_start"]

        raw_text = (t / "state" / "verified_state.json").read_text(encoding="utf-8")
        for forbidden in ("STATE_KEY", "TG_CHAT", "TG_TOKEN", "vault.gpg", "sleep_hours"):
            assert forbidden not in raw_text, f"forbidden token {forbidden} leaked"

        sky_storm = t / "sky_storm.json"
        sky_storm.write_text(json.dumps({
            "schema": "yggdrasil.space/1",
            "made": 1800014400,
            "kp": {"now": 6.67, "nowcast": 6.67, "forecast_max_24h": 7.0, "storm": "G3"},
            "wind": {"speed_kms": 640.0},
            "mag": {"bz_nt": -11.5},
            "aurora": {"max_pct": 88},
        }), encoding="utf-8")
        r2 = run_gen([
            "--root", str(t), "--sky", str(sky_storm),
            "--relicmix-dir", str(rmx_dir), "--relic-forge-dir", str(rf_dir),
            "--now", "1800014400", "--moments", "900",
        ])
        assert r2.returncode == 0, f"storm run failed: {r2.stderr}"
        vs2 = json.loads((t / "state" / "verified_state.json").read_text(encoding="utf-8"))
        assert vs2["mood"] == "stormy"
        assert vs2["stage"] == 3
        assert vs2["kp"]["level"] == "storm"
        assert vs2["wing_tempo_bpm"] > vs["wing_tempo_bpm"]


def test_fail_closed_when_verifier_missing_or_tampered() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        bad_rmx = t / "bad_relicmix"
        bad_rmx.mkdir()
        (bad_rmx / "relicmix.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
        (bad_rmx / "remix.py").write_text("print('C MISMATCH: states differ')\n", encoding="utf-8")
        sky = t / "sky.json"
        sky.write_text(json.dumps({
            "schema": "yggdrasil.space/1", "made": 1800000000,
            "kp": {"now": 2.0, "storm": "G0"}, "wind": {"speed_kms": 400.0}, "mag": {"bz_nt": 0.0}
        }), encoding="utf-8")
        r = run_gen(["--root", str(t), "--sky", str(sky), "--relicmix-dir", str(bad_rmx), "--now", "1800000000"])
        assert r.returncode != 0, "expected fail-closed non-zero exit on mismatch"
        assert not (t / "state" / "verified_state.json").exists(), "must not write verified_state.json when verification fails"


if __name__ == "__main__":
    test_quiet_and_storm_hysteresis()
    test_fail_closed_when_verifier_missing_or_tampered()
    print("ALL CONSTELLATION TESTS PASSED")

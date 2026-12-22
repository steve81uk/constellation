#!/usr/bin/env python3
"""Self-tests for Constellation self-building verified state loop."""
from __future__ import annotations

import json
import os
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
        # Default: the zombie-apocalypse-sim city sidecar is OFF
        assert "city" not in bul and bul["sidecars"] == {"zombie": False}
        assert "city" not in vs and vs["sidecars"] == {"zombie": False}

        reel = json.loads((t / "out" / "night_reel.json").read_text(encoding="utf-8"))
        assert reel["schema"] == "constellation.night-reel/1"
        assert reel["resolution"]["width"] == 1080 and reel["resolution"]["height"] == 1920
        assert reel["frames"][-1]["type"] == "end_card"
        assert (t / "out" / "card.svg").is_file()
        assert reel["gates"]["identical_two_renders"] is True
        assert len(reel["rendered_frames"]) == len(reel["frames"])
        import hashlib
        for rf in reel["rendered_frames"]:
            fp = t / rf["path"]
            assert fp.is_file()
            assert hashlib.sha256(fp.read_bytes()).hexdigest() == rf["sha256"]
        assert (t / "space.json").is_file() and (t / "out" / "space.json").is_file()
        assert "neon-drifter/?space=" in vs["neon_drifter_url"]
        sl = json.loads((t / "out" / "shot_list.json").read_text(encoding="utf-8"))
        assert sl["schema"] == "wolf-engine/scene@0.1"
        assert sl["resolution"] == {"width": 1080, "height": 1920}
        assert len(sl["shots"]) == len(reel["frames"]) and len(sl["events"]) >= len(reel["frames"])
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


CITY_WORDS = ("cambridge", "survivor", "outbreak", "panic")  # the "zombie" sidecar flag itself is expected


def _city_leaks(root: Path) -> list[str]:
    """Return public output files that mention city-sidecar data while the sidecar is off."""
    leaks = []
    for rel in ("state/verified_state.json", "out/bulletin.json", "bulletin.json", "out/night_reel.json",
                "out/shot_list.json", "out/night_state.rmx", "out/card.txt"):
        f = root / rel
        if not f.is_file():
            continue
        text = f.read_text(encoding="utf-8").lower()
        if any(w in text for w in CITY_WORDS) or '"city_curve"' in text or '"city"' in text:
            leaks.append(rel)
    return leaks


def _sky_fixture(t: Path) -> Path:
    sky = t / "sky.json"
    sky.write_text(json.dumps({
        "schema": "yggdrasil.space/1", "made": 1800000000,
        "kp": {"now": 3.0, "nowcast": 3.0, "forecast_max_24h": 4.0, "storm": "G0"},
        "wind": {"speed_kms": 420.0}, "mag": {"bz_nt": -2.0}, "aurora": {"max_pct": 20},
    }), encoding="utf-8")
    return sky


def test_city_sidecar_off_by_default() -> None:
    rmx_dir, rf_dir = find_vendor("relicmix"), find_vendor("relic-forge")
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        sky = _sky_fixture(t)
        r = run_gen(["--root", str(t), "--sky", str(sky), "--relicmix-dir", str(rmx_dir),
                     "--relic-forge-dir", str(rf_dir), "--now", "1800000000"])
        assert r.returncode == 0, f"default run failed: {r.stderr}"
        assert "city_sidecar=off" in r.stdout
        leaks = _city_leaks(t)
        assert not leaks, f"city sidecar data emitted while off: {leaks}"
        reel = json.loads((t / "out" / "night_reel.json").read_text(encoding="utf-8"))
        assert reel["sidecars"] == {"zombie": False}
        assert all("city_curve" not in fr.get("layers", {}) for fr in reel["frames"])
        assert reel["frames"][-1]["type"] == "end_card"


def test_city_sidecar_opt_in() -> None:
    rmx_dir, rf_dir = find_vendor("relicmix"), find_vendor("relic-forge")
    modes = [
        ["--with-sidecar", "zombie"],
        ["--enable-city-sidecar"],
        [],  # env var
    ]
    for i, extra in enumerate(modes):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            sky = _sky_fixture(t)
            env = dict(os.environ)
            env.pop("CONSTELLATION_ENABLE_CITY_SIDECAR", None)
            if not extra:
                env["CONSTELLATION_ENABLE_CITY_SIDECAR"] = "1"
            r = subprocess.run(
                [sys.executable, str(GEN), "--root", str(t), "--sky", str(sky), "--relicmix-dir", str(rmx_dir),
                 "--relic-forge-dir", str(rf_dir), "--now", "1800000000", *extra],
                capture_output=True, text=True, timeout=60, check=False, env=env,
            )
            assert r.returncode == 0, f"opt-in run {i} failed: {r.stderr}"
            assert "city_sidecar=on" in r.stdout
            vs = json.loads((t / "state" / "verified_state.json").read_text(encoding="utf-8"))
            bul = json.loads((t / "out" / "bulletin.json").read_text(encoding="utf-8"))
            root_bul = json.loads((t / "bulletin.json").read_text(encoding="utf-8"))
            reel = json.loads((t / "out" / "night_reel.json").read_text(encoding="utf-8"))
            assert vs["sidecars"] == {"zombie": True} and vs["city"]["population"] == 500 and vs["city"]["curve"]
            assert bul["sidecars"] == {"zombie": True} and bul["city"]["population"] == 500
            assert root_bul["city"]["population"] == 500
            assert reel["sidecars"] == {"zombie": True}
            scenes = [fr for fr in reel["frames"] if fr["type"] == "scene"]
            assert scenes and all(fr["layers"]["city_curve"]["population"] == 500 for fr in scenes)
            assert reel["frames"][-1]["type"] == "end_card"

    # An unknown sidecar name fails closed
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        sky = _sky_fixture(t)
        r = run_gen(["--root", str(t), "--sky", str(sky), "--relicmix-dir", str(rmx_dir),
                     "--with-sidecar", "nope", "--now", "1800000000"])
        assert r.returncode != 0, "unknown sidecar should fail"
        assert not (t / "state" / "verified_state.json").exists()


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
    test_city_sidecar_off_by_default()
    test_city_sidecar_opt_in()
    test_fail_closed_when_verifier_missing_or_tampered()
    print("ALL CONSTELLATION TESTS PASSED")

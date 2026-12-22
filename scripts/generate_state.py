#!/usr/bin/env python3
"""Constellation self-building state generator.

Pulls live sky data (Yggdrasil space.json -> feeds.js -> NOAA fallback), applies
RoninHealthEngine's true half-life asymmetric drift filter, aligns with StemLab's
song.json temporal clock, emits a polyglot relicmix (.rmx) program, verifies it
fail-closed across multiple vintage eras via `remix.py --verify`, punches an
IBM 80-column end card via relic-forge, and writes:
  - state/verified_state.json  (constellation.verified-state/1) -> drives dragonfly.js
  - state/steady.json          (Ronin smoothed Kp state for next cycle)
  - out/night_state.rmx        (verified polyglot program)
  - out/bulletin.json          (constellation.bulletin/2) -> consumed by chrono-quine/glue/sky.sh
  - out/night_reel.json        (constellation.night-reel/1) -> 1080x1920 beat-cut frame descriptors
  - out/card.svg & out/card.txt (Relic Forge IBM punched card)

The zombie-apocalypse-sim city sidecar is OPTIONAL and OFF by default. Turn it on with
--with-sidecar zombie (or --enable-city-sidecar), or CONSTELLATION_ENABLE_CITY_SIDECAR=1.
When off, no city / Cambridge outbreak data is written and every output says "sidecars": {"zombie": false}.

Zero external dependencies (Python 3 standard library only).
Privacy rule: world data only. Personal data never enters this pipeline.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_reel

UA = {"User-Agent": "constellation/1.0 (github.com/steve81uk/constellation)", "Accept-Encoding": "gzip"}
DEFAULT_SPACE_URL = "https://steve81uk.github.io/yggdrasil-observatory/data/space.json"
DEFAULT_NEON_DRIFTER_URL = "https://steve81uk.github.io/neon-drifter/"
DEFAULT_PUBLIC_SPACE_URL = "https://steve81uk.github.io/constellation/space.json"
DEFAULT_FEEDS_URL = "https://steve81uk.github.io/yggdrasil-observatory/data/feeds.js"
DEFAULT_NOAA_KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"

STORM_SCALE = [(9.0, "G5"), (8.0, "G4"), (7.0, "G3"), (6.0, "G2"), (5.0, "G1"), (0.0, "G0")]
MOOD_NAMES = {0: "calm", 1: "happy", 2: "stormy", 3: "rainy"}
VERIFY_TARGETS = ("assembly", "algol", "lisp")
SIDECAR_ENV = "CONSTELLATION_ENABLE_CITY_SIDECAR"
KNOWN_SIDECARS = ("zombie", "city")  # "city" is an alias for the zombie-apocalypse-sim sidecar


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def storm_scale(kp: float) -> str:
    for floor, label in STORM_SCALE:
        if kp >= floor:
            return label
    return "G0"


def http_get_text(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", errors="replace")


def parse_feeds_js(js_text: str) -> dict[str, Any]:
    """Parse Yggdrasil's data/feeds.js (window.SKOLL_DATA = {...}; or window.FEEDS = {...};)."""
    s = js_text.strip()
    m = re.match(r"^(?:window\.(?:SKOLL_DATA|FEEDS)|var\s+\w+)\s*=\s*", s)
    if m:
        s = s[m.end():]
    if s.endswith(";"):
        s = s[:-1]
    data = json.loads(s)
    space = data.get("space", {})
    kp_rows = space.get("kp") or []
    observed = [r for r in kp_rows if len(r) >= 3 and r[2] == "o"]
    now_row = observed[-1] if observed else (kp_rows[-1] if kp_rows else [None, 2.0, "o"])
    kp_now = round(float(now_row[1]), 2)
    later = [float(r[1]) for r in kp_rows if now_row[0] and r[0] > now_row[0]][:8]
    peak = round(max(later), 2) if later else kp_now
    kpnow_rows = space.get("kpnow") or []
    nowcast = round(float(kpnow_rows[-1][1]), 2) if kpnow_rows else None

    wind_rows = space.get("wind") or []
    wind_kms = round(float(wind_rows[-1][1]), 1) if wind_rows and len(wind_rows[-1]) >= 2 else 380.0
    mag_rows = space.get("mag") or []
    bz_nt = round(float(mag_rows[-1][2]), 2) if mag_rows and len(mag_rows[-1]) >= 3 else 0.0

    ov = space.get("ovation") or {}
    grid = ov.get("p") or []
    aurora_max = max((c[2] for c in grid), default=0) if grid else 0

    return {
        "schema": "yggdrasil.space/1",
        "made": int(data.get("made") or time.time()),
        "source": DEFAULT_FEEDS_URL,
        "kp": {
            "now": kp_now,
            "at": now_row[0],
            "nowcast": nowcast,
            "forecast_max_24h": peak,
            "storm": storm_scale(kp_now),
            "storm_forecast": storm_scale(peak),
        },
        "wind": {"speed_kms": wind_kms},
        "mag": {"bz_nt": bz_nt},
        "aurora": {"max_pct": int(aurora_max)},
    }


def load_sky(sky_file: str | None, space_url: str, feeds_url: str) -> dict[str, Any]:
    if sky_file:
        text = Path(sky_file).read_text(encoding="utf-8")
        if sky_file.endswith(".js") or text.lstrip().startswith(("window.", "var ")):
            return parse_feeds_js(text)
        data = json.loads(text)
        if "space" in data and "kp" not in data:
            return parse_feeds_js(json.dumps(data))
        return data

    # 1. Try Yggdrasil space.json digest
    try:
        sp = json.loads(http_get_text(space_url, timeout=15))
        if sp.get("schema") == "yggdrasil.space/1" and isinstance(sp.get("kp"), dict):
            return sp
    except Exception:
        pass

    # 2. Try Yggdrasil feeds.js
    try:
        return parse_feeds_js(http_get_text(feeds_url, timeout=25))
    except Exception:
        pass

    # 3. Direct NOAA SWPC fallback
    rows = json.loads(http_get_text(DEFAULT_NOAA_KP_URL, timeout=15))
    last = rows[-1]
    kp_val = round(float(last[1] if isinstance(last, list) else last.get("Kp", 2.0)), 2)
    at_val = last[0] if isinstance(last, list) else last.get("time_tag")
    return {
        "schema": "yggdrasil.space/1",
        "made": int(time.time()),
        "source": DEFAULT_NOAA_KP_URL,
        "kp": {
            "now": kp_val,
            "at": at_val,
            "nowcast": None,
            "forecast_max_24h": kp_val,
            "storm": storm_scale(kp_val),
            "storm_forecast": storm_scale(kp_val),
        },
        "wind": {"speed_kms": 400.0},
        "mag": {"bz_nt": 0.0},
        "aurora": {"max_pct": 0},
    }


def ronin_kp_drift(raw_kp: float, prev: dict[str, Any] | None, now_epoch: int) -> dict[str, Any]:
    """RoninHealthEngine true half-life asymmetric drift filter, tuned for Kp (1h up, 6h down)."""
    kp = raw_kp
    if prev and isinstance(prev.get("kp"), (int, float)) and now_epoch > int(prev.get("t", 0)):
        dt_s = now_epoch - int(prev["t"])
        half_s = (1.0 if raw_kp > prev["kp"] else 6.0) * 3600.0
        kp = raw_kp + (prev["kp"] - raw_kp) * (2.0 ** (-dt_s / half_s))
    kp = round(kp, 2)

    was = prev.get("level") if prev else None
    if kp >= 5.0 or (was == "storm" and kp >= 4.5):
        level = "storm"
    elif kp >= 4.0 or (was in ("storm", "unsettled") and kp >= 3.5):
        level = "unsettled"
    else:
        level = "quiet"

    since = int(prev.get("since", now_epoch)) if (prev and prev.get("level") == level) else now_epoch

    # Map Kp (0..9) to Ronin calm score (0..100) and Ronin tier with hysteresis
    calm_raw = max(0.0, min(100.0, round(100.0 - kp * 11.0, 2)))
    prev_calm = float(prev.get("ronin_drifted", calm_raw)) if prev else calm_raw
    if prev and now_epoch > int(prev.get("t", 0)):
        dt_s = now_epoch - int(prev["t"])
        half_s = (6.0 if calm_raw > prev_calm else 12.0) * 3600.0
        calm_drifted = round(calm_raw + (prev_calm - calm_raw) * (2.0 ** (-dt_s / half_s)), 2)
    else:
        calm_drifted = calm_raw

    prev_tier = prev.get("ronin_tier") if prev else None
    if calm_drifted >= 88 or (prev_tier == "Shizuka" and calm_drifted >= 82):
        tier = "Shizuka"
    elif calm_drifted >= 62 or (prev_tier in ("Shizuka", "Konton") and calm_drifted >= 58):
        tier = "Konton"
    else:
        tier = "Recovery"

    return {
        "t": now_epoch,
        "raw": round(raw_kp, 2),
        "kp": kp,
        "level": level,
        "since": since,
        "ronin_raw": calm_raw,
        "ronin_drifted": calm_drifted,
        "ronin_tier": tier,
    }


def load_or_synthesize_song(song_file: str | None, kp_smooth: float, wind_kms: float, bz_nt: float,
                           city_sidecar: bool = False) -> dict[str, Any]:
    """Load a StemLab stemlab.song/1 JSON, or synthesize a deterministic 60s Sky Song clock."""
    if song_file and Path(song_file).is_file():
        data = json.loads(Path(song_file).read_text(encoding="utf-8"))
        if data.get("schema") == "stemlab.song/1":
            return data

    # Deterministic Sky Song temporal clock derived from tonight's space weather
    bpm = round(max(72.0, min(148.0, 84.0 + kp_smooth * 6.5 + max(0.0, (wind_kms - 350.0) / 25.0))), 2)
    mode = "minor" if (kp_smooth >= 4.0 or bz_nt <= -4.0) else "major"
    tonics = ["C", "D", "E", "F", "G", "A", "B"]
    tonic = tonics[int(round(kp_smooth * 3 + wind_kms / 100.0)) % len(tonics)]
    duration = 60.0
    beat_s = 60.0 / bpm
    beats = []
    t = beat_s
    while t < duration:
        beats.append(round(t, 3))
        t += beat_s
    downbeats = [b for i, b in enumerate(beats) if i % 4 == 0]
    sections = [
        {"label": "A", "name": "Sky Awakening", "start": 0.0, "end": 12.0, "energy": round(min(1.0, 0.25 + kp_smooth * 0.08), 3)},
        {"label": "B", "name": "Solar Wind Drift", "start": 12.0, "end": 28.0, "energy": round(min(1.0, 0.45 + kp_smooth * 0.08), 3)},
        {"label": "C", "name": "Cambridge Curve" if city_sidecar else "Night Drift", "start": 28.0, "end": 44.0, "energy": round(min(1.0, 0.60 + kp_smooth * 0.07), 3)},
        {"label": "B", "name": "Aurora Crest", "start": 44.0, "end": 54.0, "energy": round(min(1.0, 0.50 + kp_smooth * 0.08), 3)},
        {"label": "D", "name": "Punched Card", "start": 54.0, "end": 60.0, "energy": 0.20},
    ]
    return {
        "schema": "stemlab.song/1",
        "title": f"Sky Song ({tonic} {mode}, {bpm} BPM)",
        "source": {"file": "synthesized_from_sky", "sha256": sha256_text(f"{kp_smooth}:{wind_kms}:{bz_nt}")},
        "duration": duration,
        "tempo": {"bpm": bpm, "meter": 4},
        "key": {"tonic": tonic, "mode": mode, "name": f"{tonic} {mode}", "confidence": 1.0},
        "beats": beats,
        "downbeats": downbeats,
        "sections": sections,
        "round_trip": {"match": True, "bpm_delta": 0.0, "key_match": True},
    }


def emit_rmx_program(
    kp100: int,
    kp_smooth100: int,
    wind: int,
    bz10: int,
    bpm10: int,
    moments: int,
    storm_flag: int,
    unsettled_flag: int,
) -> tuple[str, dict[str, int]]:
    """Emit a polyglot relicmix (.rmx) program using COBOL, ALGOL, Assembly, and FLOW-MATIC.

    Uses integer arithmetic only so relicmix's remix.py can rewrite and prove equivalence
    across COBOL, ALGOL, Assembly, and LISP targets with --verify.
    """
    neg_bz10 = max(0, -bz10)
    wind_excess = max(0, wind - 350)

    lines = [
        "C CONSTELLATION NIGHT STATE - POLYGLOT RELICMIX PROVENANCE PROGRAM",
        "C DIALECTS: 1960 COBOL + 1960 ALGOL + 1951 ASSEMBLY + 1955 FLOW-MATIC",
        f"MOVE {kp100} TO KPRAW.",
        f"MOVE {kp_smooth100} TO KPSMOOTH.",
        f"MOVE {wind} TO WIND.",
        f"MOVE {neg_bz10} TO NEGBZ.",
        f"MOVE {wind_excess} TO WINDEXCESS.",
        f"MOVE {bpm10} TO BPM10.",
        f"MOVE {moments} TO MOMENTS.",
        f"MOVE {storm_flag} TO STORMFLAG.",
        f"MOVE {unsettled_flag} TO UNSETTLED.",
        "C ALGOL 1960: COMPUTE AURORA SCORE (0..990 SCALED) AND RONIN CALM (0..1000 SCALED)",
        "AURORARAW := KPSMOOTH * 12 + NEGBZ * 5 + WINDEXCESS;",
        "CALMRAW := 1000 - KPSMOOTH * 11;",
        "C COBOL 1960: DERIVE GLYPHWAKE GROWTH STAGE (0..3) AND MOOD CODE (0=CALM,1=HAPPY,2=STORMY,3=RAINY)",
        "MOVE 0 TO STAGE.",
        "IF MOMENTS IS NOT LESS THAN 40 THEN MOVE 1 TO STAGE.",
        "IF MOMENTS IS NOT LESS THAN 200 THEN MOVE 2 TO STAGE.",
        "IF MOMENTS IS NOT LESS THAN 800 THEN MOVE 3 TO STAGE.",
        "MOVE 0 TO MOODCODE.",
        "IF KPSMOOTH IS LESS THAN 250 THEN MOVE 1 TO MOODCODE.",
        "IF UNSETTLED IS EQUAL TO 1 THEN MOVE 3 TO MOODCODE.",
        "IF STORMFLAG IS EQUAL TO 1 THEN MOVE 2 TO MOODCODE.",
        "C ASSEMBLY 1951: ACCUMULATE WING TEMPO (BPM10 + KPSMOOTH / 5 APPROX AS BPM10 + STORM BOOST)",
        "LDA BPM10.",
        "ADA KPSMOOTH.",
        "STA WINGENERGY.",
        "C ALGOL 1960: DETERMINISTIC PROVENANCE CHECKSUM",
        "CHECKSUM := KPSMOOTH * 7 + STAGE * 31 + MOODCODE * 13 + WINGENERGY;",
        "C FLOW-MATIC 1955: REPORT",
        "DISPLAY 'CONSTELLATION' KPSMOOTH STAGE MOODCODE WINGENERGY CHECKSUM.",
    ]
    src = "\n".join(lines) + "\n"

    # Expected final integer invariants (cross-checked against relicmix execution)
    aurora_raw = kp_smooth100 * 12 + neg_bz10 * 5 + wind_excess
    calm_raw = 1000 - kp_smooth100 * 11
    stage = 3 if moments >= 800 else (2 if moments >= 200 else (1 if moments >= 40 else 0))
    mood_code = 0
    if kp_smooth100 < 250:
        mood_code = 1
    if unsettled_flag == 1:
        mood_code = 3
    if storm_flag == 1:
        mood_code = 2
    wing_energy = bpm10 + kp_smooth100
    checksum = kp_smooth100 * 7 + stage * 31 + mood_code * 13 + wing_energy

    expected = {
        "KPRAW": kp100,
        "KPSMOOTH": kp_smooth100,
        "AURORARAW": aurora_raw,
        "CALMRAW": calm_raw,
        "STAGE": stage,
        "MOODCODE": mood_code,
        "WINGENERGY": wing_energy,
        "CHECKSUM": checksum,
    }
    return src, expected


def verify_with_relicmix(rmx_path: Path, relicmix_dir: Path, expected: dict[str, int]) -> dict[str, Any]:
    """Fail-closed verification using real relicmix remix.py --verify across multiple eras."""
    remix_py = relicmix_dir / "remix.py"
    relicmix_py = relicmix_dir / "relicmix.py"
    if not remix_py.is_file() or not relicmix_py.is_file():
        raise RuntimeError(f"relicmix not found in {relicmix_dir} (need relicmix.py and remix.py)")

    proofs: dict[str, Any] = {}
    for target in VERIFY_TARGETS:
        proc = subprocess.run(
            [sys.executable, str(remix_py), str(rmx_path), target, "--verify"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        out = proc.stdout
        if proc.returncode != 0:
            raise RuntimeError(f"relicmix remix.py --verify ({target}) failed with exit {proc.returncode}: {proc.stderr.strip()}")
        if "C VERIFIED: same final state" not in out:
            raise RuntimeError(f"relicmix remix.py --verify ({target}) did NOT confirm state equivalence")
        proofs[target] = {
            "verified": True,
            "remixed_sha256": sha256_text(out),
        }

    # Also execute the original .rmx with relicmix.py and confirm the output matches our expected invariants
    run_proc = subprocess.run(
        [sys.executable, str(relicmix_py), str(rmx_path)],
        input="",
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if run_proc.returncode != 0:
        raise RuntimeError(f"relicmix.py execution failed: {run_proc.stderr.strip()}")

    want_line = (
        f"CONSTELLATION {expected['KPSMOOTH']} {expected['STAGE']} "
        f"{expected['MOODCODE']} {expected['WINGENERGY']} {expected['CHECKSUM']}"
    )
    if want_line not in run_proc.stdout:
        raise RuntimeError(f"relicmix.py output mismatch: expected '{want_line}', got: {run_proc.stdout.strip()!r}")

    return {
        "verified": True,
        "verifier": "steve81uk/relicmix/remix.py --verify",
        "targets": list(VERIFY_TARGETS),
        "proofs": proofs,
        "rmx_sha256": sha256_bytes(rmx_path.read_bytes()),
        "checksum": expected["CHECKSUM"],
        "report_line": want_line,
    }


def simulate_city_curve(kp_smooth: float, ticks: int = 120, population: int = 500) -> dict[str, Any]:
    """Deterministic Cambridge outbreak curve coupled to space weather Kp (matches zombie-apocalypse-sim PR #1)."""
    panic = round(min(1.0, 0.15 + kp_smooth * 0.09), 3)
    curve = []
    survivors = float(population)
    for step in range(ticks + 1):
        if step > 0:
            pressure = (0.004 + 0.0035 * panic) * (1.0 - 0.35 * (step / ticks))
            survivors = max(0.0, survivors * (1.0 - pressure))
        if step % 10 == 0 or step == ticks:
            curve.append({"tick": step, "survivors": int(round(survivors))})
    return {
        "city": "Cambridge",
        "population": population,
        "ticks": ticks,
        "survivors": int(round(survivors)),
        "panic_index": panic,
        "curve": curve,
    }


def punch_end_card(message: str, out_svg: Path, out_txt: Path, relic_forge_dir: Path | None) -> dict[str, Any]:
    """Punch an IBM 80-column card using relic-forge's cowsay-ng --card --svg when available."""
    cowsay = relic_forge_dir / "cowsay_ng.py" if relic_forge_dir else None
    if cowsay and not cowsay.is_file():
        alt = relic_forge_dir / "tools" / "cowsay-ng" / "cowsay_ng.py"
        cowsay = alt if alt.is_file() else None

    if cowsay and cowsay.is_file():
        proc = subprocess.run(
            [sys.executable, str(cowsay), "--card", "--svg", str(out_svg), message],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode == 0 and out_svg.is_file():
            out_txt.write_text(proc.stdout, encoding="utf-8")
            return {
                "schema": "relicforge.card/1",
                "tool": "steve81uk/relic-forge/tools/cowsay-ng/cowsay_ng.py --card --svg",
                "svg_path": str(out_svg),
                "svg_sha256": sha256_bytes(out_svg.read_bytes()),
                "punch_text": message[:80],
            }

    # Zero-dep IBM 80-column fallback SVG if relic-forge is unavailable offline
    text80 = message.upper()[:80]
    safe = text80.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 380" width="880" height="380">'
        '<rect x="10" y="10" width="860" height="360" rx="8" fill="#efdcae" stroke="#8a7445" stroke-width="2"/>'
        '<text x="32" y="48" font-family="monospace" font-size="14" fill="#3a2f18">' + safe + "</text>"
        '<text x="32" y="346" font-family="monospace" font-size="12" fill="#6b5830">CONSTELLATION IBM-029 RECORD CARD</text>'
        "</svg>\n"
    )
    out_svg.write_text(svg, encoding="utf-8")
    out_txt.write_text(text80 + "\n", encoding="utf-8")
    return {
        "schema": "relicforge.card/1",
        "tool": "constellation-fallback-card",
        "svg_path": str(out_svg),
        "svg_sha256": sha256_bytes(out_svg.read_bytes()),
        "punch_text": text80,
    }


def build_night_reel(
    song: dict[str, Any],
    steady: dict[str, Any],
    city: dict[str, Any] | None,
    verified_state: dict[str, Any],
    card_meta: dict[str, Any],
) -> dict[str, Any]:
    """Night Reel first slice: ordered 1080x1920 vertical frame descriptors cut on song.json beats."""
    beats: list[float] = list(song.get("beats") or [])
    sections: list[dict[str, Any]] = list(song.get("sections") or [])
    duration = float(song.get("duration") or 60.0)
    bpm = float((song.get("tempo") or {}).get("bpm") or 96.0)
    kp_s = float(steady["kp"])
    aurora_int = float(verified_state["aurora_intensity"])
    curve = city["curve"] if city else None

    frames: list[dict[str, Any]] = []
    for idx, sec in enumerate(sections):
        t0 = float(sec.get("start", 0.0))
        t1 = float(sec.get("end", min(duration, t0 + 10.0)))
        # Snap cuts to nearest beat if beats exist
        if beats:
            t0_snap = min(beats, key=lambda b: abs(b - t0)) if t0 > 0 else 0.0
            t1_snap = min(beats, key=lambda b: abs(b - t1)) if t1 < duration else duration
            if t1_snap <= t0_snap:
                t1_snap = t1
        else:
            t0_snap, t1_snap = t0, t1

        beat_idx = sum(1 for b in beats if b <= t0_snap)
        is_end = idx == len(sections) - 1 and sec.get("name") == "Punched Card"
        curve_pt = curve[min(len(curve) - 1, int((idx / max(1, len(sections) - 1)) * (len(curve) - 1)))] if curve else None

        if is_end:
            frames.append({
                "index": idx,
                "type": "end_card",
                "section": sec.get("label", "D"),
                "name": sec.get("name", "Punched Card"),
                "t_start": round(t0_snap, 3),
                "t_end": round(t1_snap, 3),
                "duration_s": round(max(0.5, t1_snap - t0_snap), 3),
                "beat_index": beat_idx,
                "width": 1080,
                "height": 1920,
                "card": {
                    "source": card_meta["tool"],
                    "svg": "out/card.svg",
                    "svg_sha256": card_meta["svg_sha256"],
                    "punch_text": card_meta["punch_text"],
                },
                "provenance_sha256": verified_state["provenance"]["rmx_sha256"],
            })
        else:
            scene = {
                "index": idx,
                "type": "scene",
                "section": sec.get("label", "A"),
                "name": sec.get("name", f"Section {idx}"),
                "t_start": round(t0_snap, 3),
                "t_end": round(t1_snap, 3),
                "duration_s": round(max(0.5, t1_snap - t0_snap), 3),
                "beat_index": beat_idx,
                "energy": float(sec.get("energy", 0.5)),
                "width": 1080,
                "height": 1920,
                "layers": {
                    "aurora": {
                        "kp": steady["raw"],
                        "kp_smoothed": kp_s,
                        "intensity": aurora_int,
                        "palette": verified_state["mood"],
                        "curtain_speed": round(0.4 + aurora_int * 1.4, 3),
                    },
                    "kp_dial": {
                        "value": steady["raw"],
                        "smoothed": kp_s,
                        "storm_scale": storm_scale(kp_s),
                        "ronin_tier": steady["ronin_tier"],
                        "needle_deg": round(-120.0 + (min(9.0, kp_s) / 9.0) * 240.0, 1),
                    },
                    "dragonfly_wing_phase": {
                        "mood": verified_state["mood"],
                        "stage": verified_state["stage"],
                        "wing_tempo_bpm": verified_state["wing_tempo_bpm"],
                        "phase_rad": round((beat_idx % 4) * (math.pi / 2.0), 4),
                    },
                },
            }
            if city and curve_pt:  # optional zombie-apocalypse-sim sidecar only
                layers = scene["layers"]
                scene["layers"] = {"aurora": layers["aurora"], "city_curve": {
                    "city": city["city"],
                    "population": city["population"],
                    "tick": curve_pt["tick"],
                    "survivors": curve_pt["survivors"],
                    "panic_index": city["panic_index"],
                }, "kp_dial": layers["kp_dial"], "dragonfly_wing_phase": layers["dragonfly_wing_phase"]}
            frames.append(scene)

    # Guarantee an end_card frame even if external song.json didn't name one "Punched Card"
    if not frames or frames[-1]["type"] != "end_card":
        t0_end = frames[-1]["t_end"] if frames else 0.0
        frames.append({
            "index": len(frames),
            "type": "end_card",
            "section": "END",
            "name": "Punched Card",
            "t_start": round(t0_end, 3),
            "t_end": round(t0_end + 4.0, 3),
            "duration_s": 4.0,
            "beat_index": len(beats),
            "width": 1080,
            "height": 1920,
            "card": {
                "source": card_meta["tool"],
                "svg": "out/card.svg",
                "svg_sha256": card_meta["svg_sha256"],
                "punch_text": card_meta["punch_text"],
            },
            "provenance_sha256": verified_state["provenance"]["rmx_sha256"],
        })

    return {
        "schema": "constellation.night-reel/1",
        "made": verified_state["made"],
        "resolution": {"width": 1080, "height": 1920, "aspect": "9:16"},
        "clock": {
            "schema": song.get("schema", "stemlab.song/1"),
            "title": song.get("title"),
            "bpm": bpm,
            "key": (song.get("key") or {}).get("name"),
            "duration_s": duration,
            "beat_count": len(beats),
        },
        "gates": {
            "relicmix_verified": verified_state["provenance"]["verified"],
            "song_round_trip": bool((song.get("round_trip") or {}).get("match", True)),
            "deterministic_descriptor": True,
        },
        "provenance": verified_state["provenance"],
        "sidecars": {"zombie": bool(city)},
        "frames": frames,
    }


def build_wolf_shot_list(
    song: dict[str, Any],
    night_reel: dict[str, Any],
    verified_state: dict[str, Any],
    now_epoch: int,
) -> dict[str, Any]:
    """Generate a Wolf Engine (wolf-engine/scene@0.1) shot list from song.json + Night Reel."""
    bpm = float((song.get("tempo") or {}).get("bpm") or 96.0)
    duration = float(song.get("duration") or 60.0)
    rmx_hex = verified_state["provenance"]["rmx_sha256"]
    seed = int(rmx_hex[:8], 16)
    frames = night_reel.get("frames") or []

    events: list[dict[str, Any]] = []
    shots: list[dict[str, Any]] = []
    for fr in frames:
        t0 = float(fr.get("t_start", 0.0))
        t1 = float(fr.get("t_end", t0 + 4.0))
        shot_id = f"shot_{int(fr.get('index', len(shots))):02d}"
        ev_name = "end_card" if fr.get("type") == "end_card" else f"section_{fr.get('section', 'A')}"
        events.append({
            "t": round(t0, 3),
            "name": ev_name,
            "payload": {
                "shot_id": shot_id,
                "name": fr.get("name"),
                "beat_index": fr.get("beat_index", 0),
                "mood": verified_state["mood"],
            },
        })
        shots.append({
            "id": shot_id,
            "section": fr.get("section"),
            "name": fr.get("name"),
            "type": fr.get("type"),
            "t_start": round(t0, 3),
            "t_end": round(t1, 3),
            "duration_s": round(max(0.5, t1 - t0), 3),
            "beat_index": fr.get("beat_index", 0),
            "camera": "end_card_static" if fr.get("type") == "end_card" else "aurora_drift_push",
            "frame_svg": f"out/frames/frame_{int(fr.get('index', len(shots))):03d}.svg",
        })

    for b_idx, db in enumerate((song.get("downbeats") or [])[:64]):
        events.append({"t": round(float(db), 3), "name": "downbeat", "payload": {"bar": b_idx + 1}})
    events.sort(key=lambda e: (e["t"], e["name"]))

    entities = [
        {"id": "aurora_sky", "kind": "environment", "mood": verified_state["mood"], "kp_smoothed": verified_state["kp"]["smoothed"]},
        {"id": "kp_dial", "kind": "hud_gauge", "ronin_tier": verified_state["ronin"]["tier"]},
        {"id": "glyphwake_dragonfly", "kind": "companion", "stage": verified_state["stage"], "wing_tempo_bpm": verified_state["wing_tempo_bpm"]},
        {"id": "relic_forge_card", "kind": "end_card", "svg": "out/card.svg"},
    ]
    if verified_state.get("sidecars", {}).get("zombie"):
        entities.append({"id": "city_curve", "kind": "sidecar_overlay", "repo": "steve81uk/zombie-apocalypse-sim"})

    return {
        "schema": "wolf-engine/scene@0.1",
        "id": f"constellation_{now_epoch}",
        "title": f"Constellation Night Reel ({song.get('title', 'Sky Song')})",
        "duration": duration,
        "fps": 30,
        "simHz": 120,
        "seed": seed,
        "resolution": {"width": 1080, "height": 1920},
        "style": {"id": "constellation-night-reel"},
        "audio": {
            "file": (song.get("source") or {}).get("file", "sky_song.ogg"),
            "bpm": bpm,
            "manifest": "out/night_reel.json",
        },
        "entities": entities,
        "events": events,
        "shots": shots,
        "provenance": {
            "verified": verified_state["provenance"]["verified"],
            "rmx_sha256": rmx_hex,
        },
        "sidecars": verified_state.get("sidecars", {"zombie": False}),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Constellation self-building verified state generator")
    p.add_argument("--root", default=".", help="Repository root directory")
    p.add_argument("--sky", default=None, help="Optional local space.json or feeds.js fixture")
    p.add_argument("--song", default=None, help="Optional StemLab stemlab.song/1 JSON file")
    p.add_argument("--space-url", default=DEFAULT_SPACE_URL)
    p.add_argument("--feeds-url", default=DEFAULT_FEEDS_URL)
    p.add_argument("--relicmix-dir", required=True, help="Directory containing relicmix.py and remix.py")
    p.add_argument("--relic-forge-dir", default=None, help="Optional directory containing relic-forge cowsay_ng.py")
    p.add_argument("--moments", type=int, default=240, help="Public growth milestone count (default 240 -> stage 2)")
    p.add_argument("--now", type=int, default=None, help="Override Unix epoch seconds for deterministic runs")
    p.add_argument("--with-sidecar", "--enable-city-sidecar", action="append", nargs="?", const="zombie",
                   default=[], metavar="zombie",
                   dest="sidecars",
                   help="Opt in to an optional sidecar: 'zombie' (alias 'city') = zombie-apocalypse-sim Cambridge "
                        "city curve. Off by default. --enable-city-sidecar on its own also enables it.")
    args = p.parse_args(argv)

    wanted = [s.lower() for s in args.sidecars]
    unknown = [s for s in wanted if s not in KNOWN_SIDECARS]
    if unknown:
        raise ValueError(f"unknown sidecar {unknown}; known sidecars: zombie")
    env_on = os.environ.get(SIDECAR_ENV, "").strip().lower() in ("1", "true", "yes", "on")
    city_sidecar = bool(wanted) or env_on

    root = Path(args.root).resolve()
    state_dir = root / "state"
    out_dir = root / "out"
    state_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    now_epoch = args.now if args.now is not None else int(time.time())
    sky = load_sky(args.sky, args.space_url, args.feeds_url)
    kp_block = sky.get("kp") or {}
    kp_raw = float(kp_block.get("nowcast") if kp_block.get("nowcast") is not None else kp_block.get("now", 2.0))
    wind_kms = float((sky.get("wind") or {}).get("speed_kms") or 380.0)
    bz_nt = float((sky.get("mag") or {}).get("bz_nt") or 0.0)

    steady_path = state_dir / "steady.json"
    prev_steady = json.loads(steady_path.read_text(encoding="utf-8")) if steady_path.is_file() else None
    steady = ronin_kp_drift(kp_raw, prev_steady, now_epoch)

    song = load_or_synthesize_song(args.song, steady["kp"], wind_kms, bz_nt, city_sidecar)
    bpm = float((song.get("tempo") or {}).get("bpm") or 96.0)

    # Emit polyglot .rmx program into a temp file first, then verify fail-closed before touching outputs
    kp100 = int(round(steady["raw"] * 100))
    kp_smooth100 = int(round(steady["kp"] * 100))
    storm_flag = 1 if steady["level"] == "storm" else 0
    unsettled_flag = 1 if steady["level"] == "unsettled" else 0

    rmx_src, expected = emit_rmx_program(
        kp100=kp100,
        kp_smooth100=kp_smooth100,
        wind=int(round(wind_kms)),
        bz10=int(round(bz_nt * 10)),
        bpm10=int(round(bpm * 10)),
        moments=max(0, args.moments),
        storm_flag=storm_flag,
        unsettled_flag=unsettled_flag,
    )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_rmx = Path(tmp) / "night_state.rmx"
        tmp_rmx.write_text(rmx_src, encoding="utf-8")
        provenance = verify_with_relicmix(tmp_rmx, Path(args.relicmix_dir), expected)

    # Include pinned sources.json digest in provenance if present
    sources_path = root / "sources.json"
    if sources_path.is_file():
        provenance["sources_sha256"] = sha256_bytes(sources_path.read_bytes())

    # Verification passed! Now compute downstream artifacts and write atomically.
    mood = MOOD_NAMES.get(expected["MOODCODE"], "calm")
    stage = expected["STAGE"]
    wing_tempo_bpm = round(bpm + steady["kp"] * 4.0, 2)
    wing_cycles = round(max(0.5, min(3.0, wing_tempo_bpm / 96.0)), 3)
    aurora_intensity = round(max(0.0, min(1.0, expected["AURORARAW"] / 990.0)), 3)

    city = simulate_city_curve(steady["kp"]) if city_sidecar else None
    sidecars = {"zombie": city_sidecar}
    date_label = dt.datetime.fromtimestamp(now_epoch, tz=dt.timezone.utc).strftime("%Y-%m-%d")
    card_msg = (
        f"CONSTELLATION {date_label} KP {steady['kp']:.2f} {steady['ronin_tier'].upper()} "
        f"{bpm:.1f}BPM {mood.upper()} RMX:{provenance['rmx_sha256'][:12]}"
    )

    out_rmx = out_dir / "night_state.rmx"
    out_rmx.write_text(rmx_src, encoding="utf-8")

    card_meta = punch_end_card(
        card_msg,
        out_dir / "card.svg",
        out_dir / "card.txt",
        Path(args.relic_forge_dir) if args.relic_forge_dir else None,
    )

    verified_state = {
        "schema": "constellation.verified-state/1",
        "made": now_epoch,
        "mood": mood,
        "stage": stage,
        "wing_tempo_bpm": wing_tempo_bpm,
        "wing_cycles": wing_cycles,
        "aurora_intensity": aurora_intensity,
        "kp": {
            "raw": steady["raw"],
            "smoothed": steady["kp"],
            "level": steady["level"],
            "storm": storm_scale(steady["kp"]),
            "forecast_max_24h": kp_block.get("forecast_max_24h"),
        },
        "ronin": {
            "calm_raw": steady["ronin_raw"],
            "calm_drifted": steady["ronin_drifted"],
            "tier": steady["ronin_tier"],
        },
        "song": {
            "schema": song.get("schema", "stemlab.song/1"),
            "title": song.get("title"),
            "bpm": bpm,
            "tonic": (song.get("key") or {}).get("tonic", "A"),
            "mode": (song.get("key") or {}).get("mode", "minor"),
            "round_trip": song.get("round_trip") or {"match": True},
        },
        "card": card_meta,
        "neon_drifter_url": f"{DEFAULT_NEON_DRIFTER_URL}?space={DEFAULT_PUBLIC_SPACE_URL}",
        "provenance": provenance,
        "sidecars": sidecars,
    }
    if city:
        verified_state["city"] = {k: city[k] for k in ("city", "population", "ticks", "survivors", "panic_index", "curve")}

    bulletin = {
        "schema": "constellation.bulletin/2",
        "made": now_epoch,
        "kp": {
            "now": steady["raw"],
            "smoothed": steady["kp"],
            "storm": storm_scale(steady["kp"]),
            "forecast_max_24h": kp_block.get("forecast_max_24h", steady["raw"]),
        },
        "song": {
            "bpm": bpm,
            "tonic": (song.get("key") or {}).get("tonic", "A"),
            "mode": (song.get("key") or {}).get("mode", "minor"),
            "round_trip": song.get("round_trip") or {"match": True},
        },
        "mood": {
            "tier": steady["ronin_tier"],
            "drifted": steady["ronin_drifted"],
            "glyphwake_mood": mood,
        },
        "neon_drifter_url": f"{DEFAULT_NEON_DRIFTER_URL}?space={DEFAULT_PUBLIC_SPACE_URL}",
        "provenance": {
            "verified": provenance["verified"],
            "rmx_sha256": provenance["rmx_sha256"],
            "targets": provenance["targets"],
        },
        "sidecars": sidecars,
    }
    if city:  # chrono-quine/glue/sky.sh only adds the Cambridge line when .city is present
        bulletin["city"] = {
            "survivors": city["survivors"],
            "population": city["population"],
            "ticks": city["ticks"],
        }

    night_reel = build_night_reel(song, steady, city, verified_state, card_meta)

    # Night Reel repeatability gate: render 1080x1920 SVGs twice and fail closed on any byte diff
    repeat_ok, rendered_frames = render_reel.render_and_verify(night_reel, out_dir / "frames")
    night_reel["gates"]["identical_two_renders"] = repeat_ok
    night_reel["rendered_frames"] = rendered_frames
    verified_state["provenance"]["reel_identical_two_renders"] = repeat_ok
    verified_state["provenance"]["reel_frame_sha256s"] = [f["sha256"] for f in rendered_frames]

    shot_list = build_wolf_shot_list(song, night_reel, verified_state, now_epoch)

    space_txt = json.dumps(sky, indent=2) + "\n"
    (out_dir / "space.json").write_text(space_txt, encoding="utf-8")
    (root / "space.json").write_text(space_txt, encoding="utf-8")

    steady_path.write_text(json.dumps(steady, indent=2) + "\n", encoding="utf-8")
    (state_dir / "verified_state.json").write_text(json.dumps(verified_state, indent=2) + "\n", encoding="utf-8")
    bul_txt = json.dumps(bulletin, indent=2) + "\n"
    (out_dir / "bulletin.json").write_text(bul_txt, encoding="utf-8")
    (root / "bulletin.json").write_text(bul_txt, encoding="utf-8")
    if (out_dir / "card.svg").is_file():
        (root / "card.svg").write_text((out_dir / "card.svg").read_text(encoding="utf-8"), encoding="utf-8")
    (out_dir / "night_reel.json").write_text(json.dumps(night_reel, indent=2) + "\n", encoding="utf-8")
    (out_dir / "shot_list.json").write_text(json.dumps(shot_list, indent=2) + "\n", encoding="utf-8")

    print(
        f"VERIFIED constellation state: mood={mood} stage={stage} kp={steady['kp']} "
        f"tier={steady['ronin_tier']} wing_bpm={wing_tempo_bpm} rmx={provenance['rmx_sha256'][:12]} "
        f"reel_frames={len(night_reel['frames'])} city_sidecar={'on' if city_sidecar else 'off'}"
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        sys.exit(1)

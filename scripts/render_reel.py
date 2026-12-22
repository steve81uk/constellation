#!/usr/bin/env python3
"""Deterministic 1080x1920 SVG Night Reel frame renderer with two-render repeatability gate.

Zero external dependencies (Python 3 standard library only).
Given out/night_reel.json (constellation.night-reel/1), renders every frame to a
deterministic 1080x1920 SVG. Renders twice into independent temporary directories
and fails closed if any byte differs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

PALETTES = {
    "calm": ("#071226", "#184f6e", "#5ef2c0"),
    "happy": ("#0d132b", "#1d6b68", "#ffd166"),
    "stormy": ("#19071f", "#5b1e6e", "#ff5c8a"),
    "rainy": ("#0a1524", "#264b6e", "#72d6ff"),
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def esc(text: Any) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def render_frame_svg(frame: dict[str, Any], reel: dict[str, Any]) -> str:
    w = int(frame.get("width", 1080))
    h = int(frame.get("height", 1920))
    idx = int(frame.get("index", 0))
    clock = reel.get("clock") or {}
    bpm = clock.get("bpm", 96)
    key = clock.get("key", "")

    if frame.get("type") == "end_card":
        card = frame.get("card") or {}
        punch = esc(card.get("punch_text", "CONSTELLATION RECORD CARD"))
        rmx = esc(str(frame.get("provenance_sha256", ""))[:24])
        lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
            '  <defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#0b1020"/><stop offset="100%" stop-color="#161d34"/></linearGradient></defs>',
            f'  <rect width="{w}" height="{h}" fill="url(#bg)"/>',
            f'  <text x="{w // 2}" y="520" text-anchor="middle" font-family="monospace" font-size="34" fill="#5ef2c0" letter-spacing="6">RELIC FORGE END CARD</text>',
            '  <rect x="90" y="600" width="900" height="400" rx="18" fill="#efdcae" stroke="#8a7445" stroke-width="5"/>',
            f'  <text x="130" y="690" font-family="monospace" font-size="22" fill="#3a2f18">{punch[:54]}</text>',
            f'  <text x="130" y="735" font-family="monospace" font-size="22" fill="#3a2f18">{punch[54:108]}</text>',
            '  <text x="130" y="950" font-family="monospace" font-size="20" fill="#6b5830">CONSTELLATION IBM 80-COL RECORD</text>',
            f'  <text x="{w // 2}" y="1120" text-anchor="middle" font-family="monospace" font-size="26" fill="#c7d4f0">RMX SHA-256: {rmx}</text>',
            f'  <text x="{w // 2}" y="1180" text-anchor="middle" font-family="monospace" font-size="22" fill="#8ea0c6">VERIFIED FAIL-CLOSED BY RELICMIX</text>',
            '</svg>',
        ]
        return "\n".join(lines) + "\n"

    layers = frame.get("layers") or {}
    au = layers.get("aurora") or {}
    dial = layers.get("kp_dial") or {}
    df = layers.get("dragonfly_wing_phase") or {}
    city = layers.get("city_curve")
    c0, c1, c2 = PALETTES.get(str(au.get("palette", "calm")), PALETTES["calm"])
    intensity = float(au.get("intensity", 0.3))
    phase = idx * 0.9

    curtains = []
    for band in range(4):
        base_y = 320 + band * 110
        pts = []
        for x in range(0, w + 1, 36):
            y = base_y + math.sin(x * 0.006 + phase + band * 1.4) * (45.0 + 90.0 * intensity)
            pts.append(f"{x},{y:.1f}")
        op = min(0.85, 0.22 + 0.35 * intensity)
        sw = 38 - band * 6
        curtains.append(
            f'  <polyline fill="none" stroke="{c2}" stroke-opacity="{op:.2f}" stroke-width="{sw}" points="{" ".join(pts)}"/>'
        )

    cx, cy, r = w // 2, 920, 210
    needle_deg = float(dial.get("needle_deg", -90.0))
    rad = math.radians(needle_deg - 90.0)
    nx = cx + math.cos(rad) * (r - 36)
    ny = cy + math.sin(rad) * (r - 36)

    flap = math.sin(float(df.get("phase_rad", 0.0)) + idx * 0.8) * 44.0
    wing_y = 1320 - flap

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f'  <defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="{c0}"/><stop offset="55%" stop-color="{c1}"/><stop offset="100%" stop-color="#050811"/></linearGradient></defs>',
        f'  <rect width="{w}" height="{h}" fill="url(#bg)"/>',
        *curtains,
        f'  <text x="64" y="108" font-family="sans-serif" font-weight="700" font-size="38" fill="#e6ecf8">NIGHT REEL · {esc(str(frame.get("name", "SCENE")).upper())}</text>',
        f'  <text x="64" y="160" font-family="monospace" font-size="28" fill="#8ea0c6">BEAT #{esc(frame.get("beat_index", 0))} · {esc(bpm)} BPM · {esc(key)}</text>',
        f'  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#ffffff" stroke-opacity="0.18" stroke-width="24"/>',
        f'  <line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="{c2}" stroke-width="12" stroke-linecap="round"/>',
        f'  <text x="{cx}" y="{cy + 90}" text-anchor="middle" font-family="sans-serif" font-weight="700" font-size="64" fill="#e6ecf8">Kp {float(dial.get("smoothed", 0.0)):.2f}</text>',
        f'  <text x="{cx}" y="{cy + 145}" text-anchor="middle" font-family="monospace" font-size="30" fill="#8ea0c6">{esc(dial.get("storm_scale", "G0"))} · {esc(dial.get("ronin_tier", "Shizuka"))}</text>',
        f'  <polyline fill="none" stroke="#5ef2c0" stroke-width="10" stroke-linecap="round" points="{cx - 140},{wing_y:.1f} {cx},1340 {cx + 140},{wing_y:.1f}"/>',
        f'  <text x="{cx}" y="1420" text-anchor="middle" font-family="monospace" font-size="28" fill="#8ea0c6">GLYPHWAKE · {esc(str(df.get("mood", "calm")).upper())} · {esc(df.get("wing_tempo_bpm", bpm))} BPM</text>',
    ]
    if isinstance(city, dict):
        pop = max(1, int(city.get("population", 500)))
        surv = max(0, int(city.get("survivors", 0)))
        bar_w = int((w - 160) * min(1.0, surv / pop))
        lines.extend([
            f'  <text x="80" y="1590" font-family="monospace" font-size="28" fill="#e6ecf8">{esc(str(city.get("city", "CITY")).upper())} SURVIVORS: {surv}/{pop}</text>',
            f'  <rect x="80" y="1620" width="{w - 160}" height="34" rx="8" fill="#ffffff" fill-opacity="0.14"/>',
            f'  <rect x="80" y="1620" width="{bar_w}" height="34" rx="8" fill="{c2}"/>',
            f'  <text x="80" y="1700" font-family="monospace" font-size="24" fill="#8ea0c6">PANIC INDEX {esc(city.get("panic_index", 0))} · TICK {esc(city.get("tick", 0))}</text>',
        ])
    lines.append(f'  <text x="64" y="{h - 60}" font-family="monospace" font-size="24" fill="#8ea0c6">FRAME {idx} · {esc(frame.get("t_start", 0))}s-{esc(frame.get("t_end", 0))}s · 1080x1920</text>')
    lines.append('</svg>')
    return "\n".join(lines) + "\n"


def _render_once(reel: dict[str, Any], out_dir: Path) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for frame in reel.get("frames") or []:
        idx = int(frame.get("index", len(results)))
        name = f"frame_{idx:03d}.svg"
        raw = render_frame_svg(frame, reel).encode("utf-8")
        (out_dir / name).write_bytes(raw)
        results.append({
            "index": idx,
            "path": f"out/frames/{name}",
            "sha256": sha256_bytes(raw),
            "bytes": len(raw),
        })
    return results


def render_and_verify(reel: dict[str, Any], final_frames_dir: Path) -> tuple[bool, list[dict[str, Any]]]:
    """Render twice independently and fail closed if any frame byte differs."""
    with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
        r1 = _render_once(reel, Path(t1))
        r2 = _render_once(reel, Path(t2))
        if len(r1) != len(r2) or any(a["sha256"] != b["sha256"] for a, b in zip(r1, r2)):
            raise RuntimeError("Night Reel repeatability gate FAILED: two renders produced different frame hashes")
        if final_frames_dir.exists():
            shutil.rmtree(final_frames_dir)
        shutil.copytree(Path(t1), final_frames_dir)
        return True, r1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Deterministic 1080x1920 Night Reel SVG renderer")
    p.add_argument("--reel", default="out/night_reel.json", help="Path to constellation.night-reel/1 JSON")
    p.add_argument("--out-dir", default="out/frames", help="Output directory for deterministic SVG frames")
    p.add_argument("--update-reel", action="store_true", help="Record verified frame hashes back into --reel JSON")
    args = p.parse_args(argv)

    reel_path = Path(args.reel)
    reel = json.loads(reel_path.read_text(encoding="utf-8"))
    ok, rendered = render_and_verify(reel, Path(args.out_dir))
    if args.update_reel:
        reel.setdefault("gates", {})["identical_two_renders"] = ok
        reel["rendered_frames"] = rendered
        reel_path.write_text(json.dumps(reel, indent=2) + "\n", encoding="utf-8")
    print(f"RENDER VERIFIED: {len(rendered)} deterministic 1080x1920 frames (identical across 2 renders)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        sys.exit(1)

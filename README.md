# Constellation

**The self-building intertwining orchestrator for the `steve81uk` repositories.**

Constellation ties together the observatory, health drift engine, temporal song clock, punched-card recorder, and Glyphwake companion (7 core repos) into a single verified loop. The city simulation (`zombie-apocalypse-sim`) is an **optional opt-in sidecar, off by default** — with **zero external Python dependencies**, **fail-closed provenance verification** via `relicmix`, and a strict **public-world / private-vault** privacy boundary.

---

## How the Self-Building Loop Works

```text
  yggdrasil-observatory (data/space.json -> data/feeds.js -> NOAA fallback)
          |
          v
  RoninHealthEngine drift filter (true half-lives: 1h rise / 6h settle, hysteresis)
          |
          v
  stemlab song.json clock (stemlab.song/1: tempo, key, beats, downbeats, sections)
          |
          v
  scripts/generate_state.py --> emits polyglot out/night_state.rmx
                                (1960 COBOL + 1960 ALGOL + 1951 Assembly + 1955 FLOW-MATIC)
          |
          v
  relicmix GATE (fail-closed): python3 remix.py out/night_state.rmx {assembly,algol,lisp} --verify
          |   `- if ANY era fails or states differ -> EXIT 1, write NOTHING
          v
  Verified outputs committed with [skip ci]:
    |-- state/verified_state.json  (constellation.verified-state/1) -> chrono-quine glue/dragonfly.js
    |-- state/steady.json          (Ronin smoothed Kp state for next cycle)
    |-- out/bulletin.json          (constellation.bulletin/2)       -> chrono-quine glue/sky.sh
    |-- out/night_reel.json        (constellation.night-reel/1)     -> 1080x1920 beat-cut frame descriptors
    |-- out/frames/frame_*.svg     (deterministic 1080x1920 SVGs, verified identical across 2 renders)
    |-- out/shot_list.json         (wolf-engine/scene@0.1)          -> beat-cut shot list for the-wolf-engine
    |-- space.json                 (yggdrasil.space/1)              -> live ?space= snapshot for neon-drifter
    `-- out/card.svg / card.txt    (relic-forge IBM 80-col punched card)
```

Each run reads its own prior `state/steady.json`, pulls the latest sky, advances the Ronin drift filter, proves the new state transition across three vintage dialects via `relicmix`, and commits the verified state with `[skip ci]` so the next scheduled run advances smoothly without CI loops.

---

## Shared Contracts (`contracts/contracts.json`)

| Chapter | Repository | Contract / Schema | Role |
|---|---|---|---|
| I. Sky | `steve81uk/yggdrasil-observatory` | `yggdrasil.space/1` / `data/feeds.js` | Live Kp, 1m nowcast, solar wind, Bz, OVATION aurora |
| II. Mood | `steve81uk/RoninHealthEngine` | `ronin.drift/1` | True half-life asymmetric drift filter & tier hysteresis (`Shizuka` / `Konton` / `Recovery`) |
| III. Song | `steve81uk/stemlab` | `stemlab.song/1` | Master temporal clock: BPM, key, beats, downbeats, sections |
| IV. Record | `steve81uk/relic-forge` | `relicforge.card/1` | IBM 80-column punched card (`cowsay_ng.py --card --svg`) |
| V. Fly it | `steve81uk/neon-drifter` | `neondrifter.space/1` | Game coupled to tonight's space weather |
| Gate | `steve81uk/relicmix` | `relicmix.verify/1` | Multi-era `remix.py --verify` provenance gate |
| Companion | `steve81uk/chrono-quine` | `constellation.verified-state/1` & `constellation.bulletin/2` | Glyphwake dragonfly (`glue/dragonfly.js`), daily sky drop (`glue/sky.sh`), encrypted personal vault |
| Optional sidecar | `steve81uk/zombie-apocalypse-sim` | `city.curve/1` | Cambridge outbreak curve coupled to smoothed Kp, **off by default** |

---

## Optional Sidecar: `zombie-apocalypse-sim` (city curve, off by default)

The core loop is the 7 repos above. `zombie-apocalypse-sim` is kept as an optional sidecar and is **off unless you opt in**.

Turn it on for one run with any of:

```bash
python3 scripts/generate_state.py --root . --relicmix-dir .vendor/relicmix --with-sidecar zombie
python3 scripts/generate_state.py --root . --relicmix-dir .vendor/relicmix --enable-city-sidecar
CONSTELLATION_ENABLE_CITY_SIDECAR=1 python3 scripts/generate_state.py --root . --relicmix-dir .vendor/relicmix
```

Or, in GitHub, run **Actions -> Constellation Self-Building Loop -> Run workflow** with **enable_city_sidecar** ticked. Scheduled and push runs always keep it off.

| | Sidecar off (default) | Sidecar on (opt-in) |
|---|---|---|
| `sidecars` in `verified_state.json`, `bulletin.json`, `night_reel.json` | `{"zombie": false}` | `{"zombie": true}` |
| `city` in `bulletin.json` / `verified_state.json` | omitted | Cambridge survivors, population, ticks (plus the full curve in verified state) |
| `layers.city_curve` in Night Reel scene frames | omitted | present |
| Song section C name | `Night Drift` | `Cambridge Curve` |
| `index.html` | Sky, Mood, Song, Record, Provenance; no city chapter or reel overlay | adds the IV. City chapter and the reel's city-curve bar |

`chrono-quine/glue/sky.sh` only adds its Cambridge line when the bulletin has `.city`, so the default bulletin simply leaves that line out.

---

## Privacy Rule & Required Secret (`STATE_KEY`)

- **World data is public:** sky feeds, smoothed Kp, Sky Song clock, Night Reel descriptors, and IBM punched cards live publicly in `constellation`.
- **Personal data stays private:** location, sleep hours, movement data, Telegram chat state, and glyph history **never enter `constellation`**. They remain inside `steve81uk/chrono-quine/vault.gpg`, encrypted by `glue/vault.sh`.
- **Required secret (manual step for Steve):** Add the `STATE_KEY` repository secret in **`steve81uk/chrono-quine`** (`Settings -> Secrets and variables -> Actions -> New repository secret -> STATE_KEY`). Without `STATE_KEY`, `chrono-quine`'s encrypted vault cannot seal personal state.

---

## Pinned Sources (`sources.json`)

All participating repos are pinned by commit SHA in `sources.json`. The 7 core repos are listed under `repos` (and `core`); `zombie-apocalypse-sim` is listed separately under `sidecars` with `"optional": true, "enabled_by_default": false`. As of 22 Dec 2026 every pin is on `main`. When a pinned repo changes, refresh its `sha`.

---

## Night Reel — First Slice (`out/night_reel.json`)

`out/night_reel.json` implements schema `constellation.night-reel/1`: an ordered list of **1080x1920 (9:16)** vertical frame descriptors cut on `song.json` beats, ready for any downstream renderer:
- **Scene frames**: each song section becomes a beat-snapped scene containing:
  - `layers.aurora` (Kp, smoothed Kp, intensity, mood palette, curtain speed)
  - `layers.city_curve` (Cambridge survivors curve & panic index), only when the optional zombie sidecar is on
  - `layers.kp_dial` (raw & smoothed Kp, G0-G5 storm scale, Ronin tier, dial needle angle)
  - `layers.dragonfly_wing_phase` (mood, stage, wing tempo BPM, beat phase)
- **End card frame** (`type: "end_card"`): references `out/card.svg` punched by `relic-forge` and carries the `relicmix` provenance SHA-256.

---

## Running Locally

```bash
python3 scripts/generate_state.py \
  --root . \
  --relicmix-dir /path/to/relicmix \
  --relic-forge-dir /path/to/relic-forge/tools/cowsay-ng

# Optional: include the zombie-apocalypse-sim Cambridge city curve
python3 scripts/generate_state.py --root . --relicmix-dir /path/to/relicmix --with-sidecar zombie

# Run self-tests (includes fail-closed tamper test)
python3 tests/test_constellation.py
```

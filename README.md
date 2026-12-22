# Constellation

**One night, told by every repo.** Each day this build takes the real space weather and tells it as a six-chapter story on one page: the sky, its mood, a song written from it and heard blind, a city living through it, a punched-card record, and a game that flies on it. Every chapter runs code from a different repository, joined only through the contracts those repos publish.

![The six-chapter page](docs/preview.jpg)

| Step | Repository | Contract / output |
|---|---|---|
| sky | [yggdrasil-observatory](https://github.com/steve81uk/yggdrasil-observatory) | `feeds.js` → `digest.make_space` → `space.json` (`yggdrasil.space/1`), checked with Yggdrasil's own `check()` |
| song | this repo, `sonify.py` | 24 h of wind, Bz and Kp → drums, bass and synth stems, plus a mix |
| analysis | [stemlab](https://github.com/steve81uk/stemlab) | `app.song.build_song` → `song.json` (`stemlab.song/1`), checked with `validate_song` |
| mood | [RoninHealthEngine](https://github.com/steve81uk/RoninHealthEngine) | the week's Kp as a calm score → Ronin's `DriftCalculator` (6 h up, 12 h down, hysteresis) → `mood.json` tier, via `mood.js` |
| city | [zombie-apocalypse-sim](https://github.com/steve81uk/zombie-apocalypse-sim) | `apocalypse.py --space space.json --max-ticks 150` on central Cambridge → `city/city.mp4` + `city/city.json` |
| cards | [relic-forge](https://github.com/steve81uk/relic-forge) | `cowsay_ng.card_svg`; each card is read back from its holes before it is saved |
| game | [neon-drifter](https://github.com/steve81uk/neon-drifter) | `drifter.html?space=space.json`: the game flies on the page's own sky |
| page | this repo + stemlab's `song.html` | `index.html` and `bulletin.json` (`constellation.bulletin/2`): a sha256 for every file input, a commit for every repo checkout |

**The round trip is the test.** The sky plants a tempo and key in the audio. StemLab has to hear the same tempo and key, or the build exits non-zero. A change in any repo that breaks the chain fails here first.

## The mapping (fixed, so the same sky always gives the same song)

| Sky | Music |
|---|---|
| Median solar-wind speed | Tempo: 300 km/s → 84 BPM, 700 km/s → 140 BPM (clamped to 80–150) |
| Kp ≥ 4, or a southward mean Bz below −3 nT | A minor (i–iv–i–V); otherwise A major (I–IV–I–V) |
| Each of the 32 bars | One slice of the 24 h, in time order (about 45 min each) |
| Wind speed in that slice above 450 km/s | Hats in 16ths instead of 8ths |
| Bz in that slice | Bass weight, louder the further south it points (southward Bz drives storms) |
| Kp in that slice | Synth register and brightness |

There is no vocal stem, and StemLab says so: the vocals channel is marked as estimated.

## Run

```bash
pip install -r requirements.txt            # plus ffmpeg, and Node 20 for the mood chapter
pip install geopandas osmnx matplotlib scipy networkx pandas "imageio[pyav]"   # city chapter
python constellation.py --out site         # fetch the pinned sources from GitHub (about 2 minutes)
python constellation.py --out site --no-city    # skip the city chapter
python constellation.py --out site --local ..   # or read sibling checkouts
python -m unittest discover -s tests
```

`sources.json` pins a ref for each source repo. Today these are the open PR branches that add or fix each contract: yggdrasil-observatory#1, stemlab#5, relic-forge#2, RoninHealthEngine#1, zombie-apocalypse-sim#1 and neon-drifter#1. Switch each one to `main` once its PR merges.

The city map comes from the OpenStreetMap API (not Overpass, which is often down); pass `--osm-file` to use a saved extract. The narration is written only from the numbers in the build, so it can't claim what didn't happen.

The workflow builds daily and uploads `site/` as an artifact. Publishing to Pages is a separate decision; add a deploy step when you want it public.

## Other readers of the same `space.json`

- [neon-drifter](https://github.com/steve81uk/neon-drifter) (road colour and hazards)
- chrono-quine (world state)
- [zombie-apocalypse-sim](https://github.com/steve81uk/zombie-apocalypse-sim) (`--space`: a storm takes the phones down)

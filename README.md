# Constellation

**Tonight's sky, played back.** Each day this build takes the last 24 hours of real space weather and turns it into a song. It then has the song analysed blind and punches the bulletin onto IBM cards. Every step runs code from a different repository, joined only through the contracts those repos publish.

![The bulletin page](docs/preview.jpg)

| Step | Repository | Contract / output |
|---|---|---|
| sky | [yggdrasil-observatory](https://github.com/steve81uk/yggdrasil-observatory) | `feeds.js` → `digest.make_space` → `space.json` (`yggdrasil.space/1`), checked with Yggdrasil's own `check()` |
| song | this repo, `sonify.py` | 24 h of wind, Bz and Kp → drums, bass and synth stems, plus a mix |
| analysis | [stemlab](https://github.com/steve81uk/stemlab) | `app.song.build_song` → `song.json` (`stemlab.song/1`), checked with `validate_song` |
| cards | [relic-forge](https://github.com/steve81uk/relic-forge) | `cowsay_ng.card_svg`; each card is read back from its holes before it is saved |
| page | this repo + stemlab's `song.html` | `index.html` and `bulletin.json`, with a sha256 for every input |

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
pip install -r requirements.txt            # plus ffmpeg for the small .ogg the page plays
python constellation.py --out site         # fetch the pinned sources from GitHub
python constellation.py --out site --local ..   # or read sibling checkouts
python -m unittest discover -s tests
```

`sources.json` pins a ref for each source repo. Today these are the open PR branches that add each contract: yggdrasil-observatory#1, stemlab#5 and relic-forge#2. Switch each one to `main` once its PR merges.

The workflow builds daily and uploads `site/` as an artifact. Publishing to Pages is a separate decision; add a deploy step when you want it public.

## Other readers of the same `space.json`

- [neon-drifter](https://github.com/steve81uk/neon-drifter) (road colour and hazards)
- chrono-quine (world state)
- [zombie-apocalypse-sim](https://github.com/steve81uk/zombie-apocalypse-sim) (`--space`: a storm takes the phones down)

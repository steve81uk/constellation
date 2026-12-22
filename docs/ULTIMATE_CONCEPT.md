# The ultimate concept: NIGHT REEL

**One nightly film, cut by the sky.** Constellation already tells one night as a page. Night Reel tells it as a 60-second film: Wolfgang walks the Labyrinth while tonight's aurora burns overhead, the cut lands on the Sky Song's beats, the city falls in an inset, and the final frame is the punched card. Every frame traces back to a commit.

## The missing piece is a clock, not more data

Every repo today keys on "now": the latest Kp, the latest wind. A film needs one shared **timeline**, and the repos already have one: StemLab's `song.json` (beats, bars, sections, energy). Make it the master clock:

```
NOAA ──► Yggdrasil ──► space.json ─────────────────────────────┐
                          │                                    │
                          ├─► sonify ─► StemLab ─► song.json ══╪══ MASTER CLOCK (beats, sections)
                          │                          ║         │
   Ronin drift ──► mood tier ──► director's tone      ║         │
                                                     ▼         ▼
   the-wolf-engine   shot list: one shot per section, cuts on downbeats
   agent-wolfgang    canon rig, reactive channels from song.json (agent-wolfgang#33)
   Showroom-Labyrinth  the set: collision-tested 3D world
   zombie sim        the stakes: city inset, same space.json
   Gojira            the forecast's track record: how often NOAA's 24 h peak was right
   relic-forge       end card; relicmix verifies the reel's provenance
                                                     ▼
                     reel.mp4 + page + bulletin.json (constellation.night/1)
                                                     ▼
   neon-drifter · aurora-live · chrono-quine · Azure Sphere light   (ways to live inside it)
```

## Gates (the build fails rather than ships a wrong film)

| Gate | Already exists in |
|---|---|
| The song is heard as planted (tempo and key round trip) | Constellation |
| Wolfgang passes the canon checklist (monocle on the left eye, chain, tail) | agent-wolfgang, `wolfgang-canon-checklist` |
| No flash or black-frame failures, loudness checked | house-is-the-trap review QC |
| Every input has a commit or sha256 | Constellation `bulletin.json` |
| Renders are deterministic (two runs, identical frame md5s) | agent-wolfgang `smoke-render` |

## What's missing today (honest list)

1. **Nothing is public.** No Pages deploys for Constellation, Neon Drifter, StemLab or aurora-live. Each needs your go-ahead.
2. **Eleven open PRs form a stack.** Merge order: yggdrasil-observatory#1 → stemlab#5 → relic-forge#2 → RoninHealthEngine#1 → zombie-apocalypse-sim#1 → neon-drifter#1 → agent-wolfgang#32/#33. Then switch `sources.json` to `main`.
3. **aurora-live is too heavy to embed** (25 MB of textures). Compress them to KTX2/WebP first, then it can become the reel's opening orrery shot.
4. **Wolfgang's approved look is a decision you haven't made yet.** The asset log shows three looks mixed across folders. Night Reel must not ship a placeholder likeness, so this gate stays closed until you choose.
5. **Azure Sphere** needs its missing `CMakeLists.txt`, and only real hardware can test it.

## The first buildable slice

`constellation.py --reel`: use `song.json` sections as shots. Each section becomes 1080×1920 vertical frames, with the aurora field from Kp, the city curve and the Kp dial. Cut on beats with ffmpeg, then add the sky song (which this repo made, so no third-party audio is touched) and end on the punched card. It needs only repos that already pass their tests. Wolfgang joins the reel once the canon gate is decided.

"""Constellation: one daily artefact made by every repo, joined only through their published contracts.

    sky   yggdrasil-observatory  feeds.js -> digest.make_space -> space.json   (yggdrasil.space/1)
    song  this repo              24 h of that sky -> four synthesized stems (sonify.py)
          stemlab                stems -> app.song.build_song -> song.json      (stemlab.song/1)
    mood  RoninHealthEngine      the Kp week -> DriftCalculator (fast up, slow down, hysteresis) -> tier
    city  zombie-apocalypse-sim  tonight's space.json -> an outbreak on real Cambridge streets (video + curve)
    card  relic-forge            the bulletin -> cowsay_ng.card_svg (IBM 029 punched cards)
    game  neon-drifter           the same sky, playable
    page  this repo              one scrolling story; stemlab's own song.html plays the sky song

Code is fetched at the ref pinned in sources.json (or read from sibling checkouts with --local) and
nothing is vendored: each step runs the owning repo's code. Every input's sha256 goes into
bulletin.json, so any output can be traced to the exact commit that made it.

    python constellation.py --out site                     # fetch pinned sources from GitHub
    python constellation.py --out site --local ..          # use sibling checkouts instead
"""
from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import sonify

HERE = Path(__file__).resolve().parent
RAW = "https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"


def log(msg: str) -> None:
    print(f"[constellation] {msg}", flush=True)


class Sources:
    """Fetch each source once, record where it came from and its sha256."""

    def __init__(self, manifest: dict, cache: Path, local: Path | None):
        self.m, self.cache, self.local, self.used = manifest, cache, local, {}

    def get(self, name: str) -> Path:
        s = self.m["sources"][name]
        dest = self.cache / name / Path(s["path"]).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if "url" in s:                                         # published data, not code
            origin = s["url"]
            dest.write_bytes(urllib.request.urlopen(origin, timeout=60).read())
        elif self.local and (self.local / s["repo"] / s["path"]).exists():
            origin = f"local:{s['repo']}/{s['path']}"
            shutil.copyfile(self.local / s["repo"] / s["path"], dest)
        else:
            origin = RAW.format(owner=self.m["owner"], **s)
            dest.write_bytes(urllib.request.urlopen(origin, timeout=60).read())
        self.used[name] = {"from": origin, "ref": s.get("ref"), "sha256": hashlib.sha256(dest.read_bytes()).hexdigest()}
        return dest

    def checkout(self, name: str) -> Path:
        """A whole repo at its pinned ref (for steps that run a program, not one module)."""
        s = self.m["sources"][name]
        local = self.local / s.get("local", s["repo"]) if self.local else None
        if local and local.exists():
            where, origin = local, f"local:{local.name}"
        else:
            where = self.cache / name
            if not where.exists():
                url = f"https://github.com/{self.m['owner']}/{s['repo']}.git"
                subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", s["ref"], url, str(where)], check=True)
            origin = f"github:{s['repo']}@{s['ref']}"
        commit = subprocess.run(["git", "-C", str(where), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.used[name] = {"from": origin, "ref": s.get("ref"), "sha256": commit or "unknown", "kind": "git commit"}
        return where

    def module(self, name: str, as_name: str | None = None):
        path = self.get(name)
        spec = importlib.util.spec_from_file_location(as_name or path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        return mod


def sky(src: Sources, out: Path) -> tuple[dict, dict]:
    digest = src.module("yggdrasil_digest", "digest")
    feeds = digest.read_feeds(src.get("yggdrasil_feeds"))
    space = digest.make_space(feeds)
    problems = digest.check(space)
    if problems:
        raise SystemExit("space.json failed Yggdrasil's own check: " + "; ".join(problems))
    (out / "space.json").write_text(json.dumps(space, indent=1))
    log(f"sky: Kp {space['kp']['now']} ({space['kp']['storm']}), wind {space['wind']['speed_kms']} km/s, "
        f"Bz {space['mag']['bz_nt']} nT")
    return feeds, space


def song(src: Sources, feeds: dict, out: Path) -> tuple[dict, dict]:
    p = sonify.plan(feeds["space"], feeds.get("made"))
    stems = sonify.render(p)
    sdir = out / "sky" / "stems"
    sdir.mkdir(parents=True, exist_ok=True)
    for k in ("drums", "bass", "synth"):
        sonify.write_wav(sdir / f"{k}.wav", stems[k])
    mix = out / "sky" / "sky.wav"
    sonify.write_wav(mix, stems["mix"])
    log(f"song: {p['bpm']} BPM, {p['tonic']} {p['mode']} planted from the sky")
    songmod = src.module("stemlab_song", "stemlab_song")
    when = time.strftime("%d %b %Y %H:%M UTC", time.gmtime(feeds.get("made") or time.time()))
    s = songmod.build_song(mix, sdir, None, 30.0, f"Sky Song, {when}")
    s["source"]["file"] = "sky/sky.wav"
    errors = songmod.validate_song(s)
    if errors:
        raise SystemExit("song.json failed stemlab's own validation: " + "; ".join(errors))
    (out / "sky" / "song.json").write_text(json.dumps(s, separators=(",", ":")))
    # the round trip is the test: stemlab should hear the tempo and key the sky planted
    heard = {"bpm": s["tempo"]["bpm"], "key": s["key"]["name"]}
    planted = {"bpm": p["bpm"], "key": f"{p['tonic']} {p['mode']}"}
    log(f"song: stemlab heard {heard['bpm']} BPM, {heard['key']} ({len(s['sections'])} sections)")
    if shutil.which("ffmpeg"):                                # a small file for the page; WAVs stay for engines
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mix), "-c:a", "libopus", "-b:a", "64k",
                        str(out / "sky" / "sky.ogg")], check=True)
    return p, {"planted": planted, "heard": heard, "match": planted["key"] == heard["key"]
               and abs(planted["bpm"] - heard["bpm"]) < 1.0}


def card(src: Sources, space: dict, p: dict, out: Path) -> str:
    cow = src.module("relicforge_cowsay", "cowsay_ng")
    kp = space["kp"]
    text = (f"SKY {time.strftime('%Y-%m-%d', time.gmtime(space.get('made') or time.time()))} "
            f"KP {kp['now']:.1f} {kp['storm']} NEXT24 {kp['forecast_max_24h'] or 0:.1f} "
            f"WIND {space['wind']['speed_kms']:.0f} KMS BZ {space['mag']['bz_nt']:+.1f} NT "
            f"SONG {p['bpm']:.0f} BPM {p['tonic']} {p['mode'].upper()}")
    lines = cow.card_text(text)
    for line in lines:                                           # every card must read back as its text
        assert cow.read_card(cow.punch(line)) == line, line
    (out / "card.svg").write_text(cow.card_svg(text))
    (out / "card.txt").write_text(cow.render_cards(text))
    log(f"card: {len(lines)} punched card(s), each verified by reading the holes back")
    return text


def kp_week(feeds: dict) -> list[list[float]]:
    """Observed Kp rows up to the moment the sky was made, oldest first: [[epoch_s, kp], ...]."""
    import calendar
    made = feeds.get("made")
    rows = []
    for r in feeds["space"].get("kp") or []:                    # [iso time, kp, 'o'bserved | 'e'stimated | 'p'redicted]
        t = calendar.timegm(time.strptime(r[0][:16], "%Y-%m-%dT%H:%M"))
        if r[2] == "o" and (made is None or t <= made):
            rows.append([t, float(r[1])])
    return rows


def mood(src: Sources, feeds: dict, out: Path) -> dict:
    ronin = src.checkout("ronin")
    if not (ronin / "dist" / "engine" / "drift.js").exists():
        subprocess.run(["npm", "ci", "--silent"], cwd=ronin, check=True)
        subprocess.run(["npx", "--no-install", "tsc"], cwd=ronin, check=True)
    (out / ".cache").mkdir(exist_ok=True)
    kp_file = out / ".cache" / "kp_week.json"
    kp_file.write_text(json.dumps(kp_week(feeds)))
    m = json.loads(subprocess.run(["node", str(HERE / "mood.js"), str(ronin), str(kp_file)],
                                  capture_output=True, text=True, check=True).stdout)
    (out / "mood.json").write_text(json.dumps(m))
    log(f"mood: {m['tier']} (calm {m['drifted']:.0f}/100 after Ronin's drift filter, "
        f"{len(m['changes'])} tier change(s) over {len(m['series'])} readings)")
    return m


OSM_BBOX = "0.1100,52.1990,0.1330,52.2120"                       # central Cambridge, about 1.5 x 1.4 km


def city(src: Sources, out: Path, osm: Path | None, python: str, population: int, ticks: int) -> dict:
    sim = src.checkout("outbreak")
    cache = out / ".cache"
    cache.mkdir(exist_ok=True)
    if osm is None:                                              # the OSM API, not Overpass (often down)
        osm = cache / "city.osm"
        req = urllib.request.Request(f"https://api.openstreetmap.org/api/0.6/map?bbox={OSM_BBOX}",
                                     headers={"User-Agent": "constellation-build"})
        osm.write_bytes(urllib.request.urlopen(req, timeout=180).read())
    cdir = out / "city"
    shutil.rmtree(cdir, ignore_errors=True)
    t0 = time.time()
    subprocess.run([python, "apocalypse.py", "--osm-file", str(osm.resolve()), "--space", str((out / "space.json").resolve()),
                    "--population", str(population), "--max-ticks", str(ticks), "--frame-every", "5",
                    "--out", str(cdir.resolve())], cwd=sim, stdout=subprocess.DEVNULL, stderr=(cache / "city.log").open("w"),
                   check=True)
    rows = [l.split(",") for l in (cdir / "apocalypse_stats_log.csv").read_text().splitlines()[1:]]
    curve = [[int(r[0]), int(r[2]), int(r[3]), int(r[4]), int(r[5])] for r in rows]  # tick, human, zombie, mutated, drowned
    shutil.rmtree(cdir / "ultimate_frames_fast", ignore_errors=True)
    video = cdir / "ULTIMATE_APOCALYPSE_FAST.mp4"
    if shutil.which("ffmpeg") and video.exists():                # small, web-safe copy for the page
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-vf", "setpts=3*PTS,scale='min(960,iw)':-2",
                        "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-an",
                        "-movflags", "+faststart", str(cdir / "city.mp4")], check=True)
        video.unlink()
    turned = [r[2] + r[4] for r in curve]                        # everyone ever infected: walking or drowned
    fastest = max(range(1, len(curve)), key=lambda i: turned[i] - turned[i - 1]) if len(curve) > 1 else 0
    spawned = curve[0][1] + curve[0][2] + curve[0][4]            # the sim rounds down per building
    c = {"population": spawned, "requested": population, "ticks": curve[-1][0], "survivors": curve[-1][1], "infected": curve[-1][2],
         "mutated": curve[-1][3], "drowned": curve[-1][4], "fastest_tick": curve[fastest][0],
         "seconds": round(time.time() - t0), "curve": curve}
    (cdir / "city.json").write_text(json.dumps(c))
    log(f"city: {spawned} people (of {population} asked), {c['ticks']} ticks, {c['infected']} walking infected, {c['drowned']} drowned, "
        f"{c['survivors']} still human "
        f"({c['seconds']} s)")
    return c


def game(src: Sources, out: Path) -> None:
    shutil.copyfile(src.get("drifter"), out / "drifter.html")    # it reads the same Yggdrasil sky itself
    log("game: neon-drifter copied; it flies on the live Yggdrasil digest")


TIERS = {"Shizuka": "Shizuka (stillness)", "Konton": "Konton (chaos)", "Recovery": "Recovery"}


def story(space: dict, p: dict, check: dict, m: dict | None, c: dict | None, text: str) -> dict[str, str]:
    """One plain sentence or three per chapter, written only from the numbers in this build."""
    kp, wind, bz = space["kp"]["now"], space["wind"]["speed_kms"], space["mag"]["bz_nt"]
    calm = "quiet" if kp < 3 else "unsettled" if kp < 5 else "storm-struck"
    when = time.strftime("%H:%M UTC on %d %B", time.gmtime(space.get("made") or time.time()))
    sky = (f"At {when} the planet was {calm}. The last measured Kp was <b>{kp:.1f}</b> ({space['kp']['storm']}), the solar "
           f"wind was blowing at <b>{wind:.0f} km/s</b>, and the interplanetary field pointed "
           f"{'south' if bz < 0 else 'north'} at <b>{bz:+.1f} nT</b>"
           + (", the direction that lets energy in." if bz < -3 else ", keeping the door mostly shut." if bz >= 0 else "."))
    nxt = space["kp"]["forecast_max_24h"]
    if nxt:
        sky += f" NOAA expects Kp to peak near <b>{nxt:.1f}</b> in the next day."
    out = {"STORY_SKY": sky}
    if m:
        ch = m["changes"]
        moved = (f"It changed tier {len(ch)} time{'s' if len(ch) != 1 else ''} this week, last to {TIERS[ch[-1]['tier']]}."
                 if ch else "It held that tier all week.")
        out["STORY_MOOD"] = (f"Fed through Ronin's drift filter, the week's sky settles to <b>{TIERS[m['tier']]}</b>, calm "
                             f"<b>{m['drifted']:.0f}/100</b>. {moved}")
    else:
        out["STORY_MOOD"] = "The mood chapter was skipped in this build."
    out["STORY_SONG"] = (f"The sky asked for <b>{p['bpm']:.1f} BPM in {p['tonic']} {p['mode']}</b>: tempo from the wind, "
                         f"key from the storm level and the field. StemLab was told nothing and heard "
                         f"<b>{check['heard']['bpm']:.1f} BPM, {check['heard']['key']}</b>"
                         + (", exactly what was planted." if check["match"] else ". They disagree, so this build failed."))
    if c:
        human = c["survivors"] / c["population"]
        verdict = ("The city held." if human > 0.6 else "The city is losing." if human > 0.2 else
                   "The city fell." if c["survivors"] else "No one was left.")
        out["STORY_CITY"] = (f"Under this sky, {c['population']:,} people woke in central Cambridge with one infected among them. "
                             f"After <b>{c['ticks']} ticks</b>, <b>{c['survivors']:,}</b> were still human. <b>{c['infected']:,}</b> "
                             f"walked infected, and <b>{c['drowned']:,}</b> more had chased someone into the Cam and drowned. "
                             f"The outbreak spread fastest at tick {c['fastest_tick']}. {verdict}"
                             + (" The storm cut the radios, and people fled less hard." if kp > 4 else ""))
    else:
        out["STORY_CITY"] = "The city chapter was skipped in this build."
    out["STORY_CARD"] = (f"Then it was put on the record the old way: <b>{len(text)} characters</b> punched onto IBM 029 cards, "
                         "every card read back from its holes before it was kept.")
    return out


def page(src: Sources, space: dict, p: dict, check: dict, text: str, out: Path, bulletin: dict,
         m: dict | None = None, c: dict | None = None) -> None:
    shutil.copyfile(src.get("stemlab_viewer"), out / "song.html")
    tpl = (HERE / "page" / "index.html").read_text()
    kp = space["kp"]
    vals = {
        "KP": f"{kp['now']:.1f}", "KP_AT": kp["at"], "STORM": kp["storm"],
        "KP_NEXT": f"{kp['forecast_max_24h'] or 0:.1f}", "STORM_NEXT": kp["storm_forecast"] or "G0",
        "NOWCAST": f"{kp['nowcast']:.2f}" if kp.get("nowcast") is not None else "n/a",
        "WIND": f"{space['wind']['speed_kms']:.0f}", "DENSITY": f"{space['wind']['density_cc']:.1f}",
        "BZ": f"{space['mag']['bz_nt']:+.1f}", "BT": f"{space['mag']['bt_nt']:.1f}",
        "AURORA": str((space.get("aurora") or {}).get("max_pct", "n/a")),
        "BPM": f"{p['bpm']:.1f}", "KEY": f"{p['tonic']} {p['mode']}",
        "HEARD": f"{check['heard']['bpm']:.1f} BPM, {check['heard']['key']}",
        "TIER": TIERS.get((m or {}).get("tier"), "n/a"), "CALM": f"{m['drifted']:.0f}" if m else "n/a",
        "MOOD": json.dumps(m) if m else "null",
        "CITY": json.dumps({k: c[k] for k in ("population", "curve")}) if c else "null",
        **story(space, p, check, m, c, text),
        "MATCH": "match" if check["match"] else "mismatch", "MATCH_CLASS": "ok" if check["match"] else "bad",
        "CARD_TEXT": html.escape(text),
        "MADE": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(bulletin["made"])),
        "SERIES": json.dumps({k: p[k] for k in ("wind_kms", "bz_nt", "kp")}),
        "PROVENANCE": "".join(
            f"<tr><td>{html.escape(k)}</td><td><code>{html.escape(v['from'])}</code></td>"
            f"<td><code>{v['sha256'][:12]}</code></td></tr>" for k, v in bulletin["sources"].items()),
    }
    for k, v in vals.items():
        tpl = tpl.replace("{{" + k + "}}", v)
    (out / "index.html").write_text(tpl)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=Path("site"))
    ap.add_argument("--local", type=Path, help="folder holding sibling checkouts of the source repos")
    ap.add_argument("--feeds", help="override the Yggdrasil feeds.js URL or path (tests, replays)")
    ap.add_argument("--no-city", action="store_true", help="skip the zombie-sim chapter (needs osmnx and friends)")
    ap.add_argument("--osm-file", type=Path, help="saved .osm extract for the city (default: fetch from the OSM API)")
    ap.add_argument("--city-python", default=sys.executable, help="python with the zombie sim's requirements")
    ap.add_argument("--population", type=int, default=1000)
    ap.add_argument("--ticks", type=int, default=150)
    a = ap.parse_args(argv)
    manifest = json.loads((HERE / "sources.json").read_text())
    if a.feeds:
        manifest["sources"]["yggdrasil_feeds"]["url"] = Path(a.feeds).resolve().as_uri() if Path(a.feeds).exists() else a.feeds
    a.out.mkdir(parents=True, exist_ok=True)
    src = Sources(manifest, a.out / ".cache", a.local.resolve() if a.local else None)
    feeds, space = sky(src, a.out)
    p, check = song(src, feeds, a.out)
    m = mood(src, feeds, a.out)
    c = None if a.no_city else city(src, a.out, a.osm_file, a.city_python, a.population, a.ticks)
    text = card(src, space, p, a.out)
    game(src, a.out)
    bulletin = {"schema": "constellation.bulletin/2", "made": int(time.time()), "sky_made": feeds.get("made"),
                "kp": space["kp"], "song": {**{k: p[k] for k in ("bpm", "mode", "tonic", "median_wind_kms", "kp_max",
                                                                  "bz_mean_nt")}, "round_trip": check},
                "mood": {k: m[k] for k in ("tier", "drifted", "changes")},
                "city": {k: v for k, v in c.items() if k != "curve"} if c else None,
                "card": text, "outputs": ["space.json", "mood.json", "sky/song.json", "sky/sky.wav", "sky/stems/",
                                          "city/city.mp4", "city/city.json", "card.svg", "card.txt", "drifter.html",
                                          "index.html", "song.html"], "sources": src.used}
    page(src, space, p, check, text, a.out, bulletin, m, c)
    bulletin["sources"] = src.used                               # page() fetched the viewer
    (a.out / "bulletin.json").write_text(json.dumps(bulletin, indent=1))
    shutil.rmtree(a.out / ".cache", ignore_errors=True)
    log(f"done: {a.out}/index.html  (round trip {check['planted']} -> {check['heard']}: "
        f"{'match' if check['match'] else 'MISMATCH'})")
    if not check["match"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

"""Constellation: one daily artefact made by every repo, joined only through their published contracts.

    sky   yggdrasil-observatory  feeds.js -> digest.make_space -> space.json   (yggdrasil.space/1)
    song  this repo              24 h of that sky -> four synthesized stems (sonify.py)
          stemlab                stems -> app.song.build_song -> song.json      (stemlab.song/1)
    card  relic-forge            the bulletin -> cowsay_ng.card_svg (IBM 029 punched cards)
    page  this repo              one page; stemlab's own song.html plays the sky song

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


def page(src: Sources, space: dict, p: dict, check: dict, text: str, out: Path, bulletin: dict) -> None:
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
    a = ap.parse_args(argv)
    manifest = json.loads((HERE / "sources.json").read_text())
    if a.feeds:
        manifest["sources"]["yggdrasil_feeds"]["url"] = Path(a.feeds).resolve().as_uri() if Path(a.feeds).exists() else a.feeds
    a.out.mkdir(parents=True, exist_ok=True)
    src = Sources(manifest, a.out / ".cache", a.local.resolve() if a.local else None)
    feeds, space = sky(src, a.out)
    p, check = song(src, feeds, a.out)
    text = card(src, space, p, a.out)
    bulletin = {"schema": "constellation.bulletin/1", "made": int(time.time()), "sky_made": feeds.get("made"),
                "kp": space["kp"], "song": {**{k: p[k] for k in ("bpm", "mode", "tonic", "median_wind_kms", "kp_max",
                                                                  "bz_mean_nt")}, "round_trip": check},
                "card": text, "outputs": ["space.json", "sky/song.json", "sky/sky.wav", "sky/stems/", "card.svg",
                                          "card.txt", "index.html", "song.html"], "sources": src.used}
    page(src, space, p, check, text, a.out, bulletin)
    bulletin["sources"] = src.used                               # page() fetched the viewer
    (a.out / "bulletin.json").write_text(json.dumps(bulletin, indent=1))
    shutil.rmtree(a.out / ".cache", ignore_errors=True)
    log(f"done: {a.out}/index.html  (round trip {check['planted']} -> {check['heard']}: "
        f"{'match' if check['match'] else 'MISMATCH'})")
    if not check["match"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

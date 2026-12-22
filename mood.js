// The sky's mood through RoninHealthEngine's own filter.
//   node mood.js <ronin checkout> <kp.json>  ->  JSON on stdout
// Calm is the score (100 at Kp 0, 0 at Kp 9). Ronin's DriftCalculator rises fast and falls slow
// (6 h / 12 h half-lives) and its hysteresis names the tier, so one stormy hour doesn't flip the mood.
const path = require("path");
const fs = require("fs");
const [, , ronin, kpFile] = process.argv;
const { DriftCalculator } = require(path.join(path.resolve(ronin), "dist", "engine", "drift.js"));

const rows = JSON.parse(fs.readFileSync(kpFile, "utf8"));     // [[epoch_s, kp], ...] oldest first
const calm = (kp) => Math.max(0, Math.min(100, 100 - (kp * 100) / 9));
const d = new DriftCalculator(calm(rows[0][1]));
let tier = calm(rows[0][1]) >= 88 ? "Shizuka" : calm(rows[0][1]) >= 62 ? "Konton" : "Recovery";
const series = rows.map(([t, kp]) => {
  const raw = calm(kp);
  const drifted = d.updateDrift(raw, t * 1000);
  tier = d.determineTier(drifted, tier);
  return { t, kp, raw: +raw.toFixed(1), drifted: +drifted.toFixed(1), tier };
});
const changes = series.filter((s, i) => i && s.tier !== series[i - 1].tier).map((s) => ({ t: s.t, tier: s.tier }));
process.stdout.write(JSON.stringify({ schema: "constellation.mood/1", tier, drifted: series.at(-1).drifted, changes, series }));

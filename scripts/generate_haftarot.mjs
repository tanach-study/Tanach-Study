// Write web/data/haftarot.json: each Shabbat's haftara in the Ashkenazi, Sephardic
// and Chabad customs, computed by Hebcal's @hebcal/leyning (diaspora schedule).
//
// The app never runs this or depends on Hebcal; run it by hand and commit the file
// (see docs/architecture.md, "Haftarot"). Install the package into an empty folder
// outside the repository, then point the script at it:
//
//   mkdir /tmp/hebcal && cd /tmp/hebcal && npm init -y && npm install @hebcal/leyning
//   node scripts/generate_haftarot.mjs --modules /tmp/hebcal --first-year 2026 --last-year 2036
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const args = Object.fromEntries(
  process.argv.slice(2).reduce((pairs, arg, i, all) => {
    if (arg.startsWith("--")) pairs.push([arg.slice(2), all[i + 1]]);
    return pairs;
  }, []),
);
const modules = resolve(args.modules ?? "node_modules/..");
const firstYear = Number(args["first-year"] ?? 2026);
const lastYear = Number(args["last-year"] ?? 2036);
const out =
  args.out ??
  join(dirname(fileURLToPath(import.meta.url)), "..", "web", "data", "haftarot.json");

const load = (name) =>
  import(pathToFileURL(join(modules, "node_modules", name, "dist", "esm", "index.js")));
const leyning = await load("@hebcal/leyning");
const { HDate } = await load("@hebcal/hdate");
const version = (name) =>
  JSON.parse(readFileSync(join(modules, "node_modules", name, "package.json"), "utf8"))
    .version;

// "Amos 9:7-9:15" becomes "Amos 9:7-15", the way Hebcal writes its own citations
const cite = (aliyah) =>
  (Array.isArray(aliyah) ? aliyah : [aliyah])
    .map((a) => leyning.formatAliyahWithBook(a).replace(/(\d+):(\d+)-\1:(\d+)/, "$1:$2-$3"))
    .join(", ");

const shabbatot = {};
const day = new Date(Date.UTC(firstYear, 0, 1));
while (day.getUTCDay() !== 6) day.setUTCDate(day.getUTCDate() + 1);
for (; day.getUTCFullYear() <= lastYear; day.setUTCDate(day.getUTCDate() + 7)) {
  const date = day.toISOString().slice(0, 10);
  const reading = leyning.getLeyningOnDate(
    new HDate(new Date(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate())),
    false,
  );
  if (!reading || !reading.haftara) continue;
  shabbatot[date] = {
    name: reading.name.en,
    ashkenazi: reading.haftara,
    sephardic: reading.sephardic ?? reading.haftara,
    chabad: reading.chabad ? cite(reading.chabad) : reading.haftara,
  };
}

const data = {
  source: {
    name: "Hebcal",
    url: "https://github.com/hebcal/hebcal-leyning",
    package: `@hebcal/leyning ${version("@hebcal/leyning")} (BSD-2-Clause), with @hebcal/core ${version("@hebcal/core")} (GPL-2.0-or-later) and @hebcal/hdate ${version("@hebcal/hdate")}`,
    note:
      "Verse references only, computed for the diaspora schedule by Hebcal's getLeyningOnDate. " +
      "Special Shabbatot (Shekalim, Zachor, Parah, HaChodesh, HaGadol, Chanukah, Rosh Chodesh) " +
      "and Shabbatot with a holiday reading are as Hebcal reports them. 'sephardic' and 'chabad' " +
      "repeat the Ashkenazi reading where Hebcal lists no difference.",
    imported_on: new Date().toISOString().slice(0, 10),
  },
  first: Object.keys(shabbatot)[0],
  last: Object.keys(shabbatot).at(-1),
  shabbatot,
};
writeFileSync(out, JSON.stringify(data, null, 1) + "\n");
console.log(`${Object.keys(shabbatot).length} Shabbatot, ${firstYear} to ${lastYear}`);

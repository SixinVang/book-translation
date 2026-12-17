// Fix wave: one `worker` per file named by the phase-3 reports.
// args.units = ["ch03/sec04", ...]  (<= 64 per wave)
// Each brief is already on disk at out/fixlist/<chNN-secMM>.md.
const units = args.units || [];

function taskFor(u) {
  const brief = "out/fixlist/" + u.replace("/", "-") + ".md";
  return "Working dir: " + (args.root || "<BOOK_ROOT>") + "\n\n" +
    "You are closing the verification findings for ONE section of a bilingual (zh/en) LaTeX book.\n\n" +
    "1. Read " + brief + " — it lists every finding a phase-3 reviewer reported against this file.\n" +
    "2. Read tex/" + u + ".tex, its source slice slices/" + u + ".md and the style contract\n" +
    "   (slices/WORKER_BRIEF.md, STYLE_GUIDE.md, DEFECTS.md are the same rules the section was built under).\n" +
    "3. For each finding: check it against the file. If it is real, fix it minimally and without\n" +
    "   dropping content. If it was already fixed by the orchestrator or is wrong, say so in the log.\n" +
    "4. Append what you did to tex/" + u + ".issues.md (do not rewrite the log).\n" +
    "5. Run: python3 src/check_defects.py tex/" + u + ".tex — it must end with TOTAL 0 findings in 1 files.\n\n" +
    "Rules: edit only that .tex and its .issues.md. Do not run LaTeX. Do not open rex panes.\n" +
    "Report: findings fixed / rejected (one line each) and the detector line.";
}

const jobs = units.map(function (u) {
  return { key: u.replace("/", "-"), agent: "worker", label: u, task: taskFor(u) };
});

const results = await runs.all(jobs);
const rows = results.map(function (r, i) {
  const text = (r && r.output) || "";
  const total = (text.match(/TOTAL\s+\d+\s+findings[^\n]*/i) || [""])[0];
  return { unit: units[i], ok: !!(r && r.ok), state: (r && r.state) || "", detector: total, tail: text.slice(-700) };
});
const failed = rows.filter(function (r) { return !r.ok; }).map(function (r) { return r.unit; });
return { launched: units.length, failed: failed, rows: rows };

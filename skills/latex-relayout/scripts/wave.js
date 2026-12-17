// args.root = book working directory (optional)
// One wave of section workers: args.units = ["ch03/sec04", ...]
const units = args.units || [];
const brief = "Read slices/WORKER_BRIEF.md first and follow it exactly " +
  "(it cites STYLE_GUIDE.md, DEFECTS.md, the source slice and the two reference sections).";

function taskFor(u) {
  return "Working dir: " + (args.root || "<BOOK_ROOT>") + "\n\n" + brief + "\n\n" +
    "Your unit: " + u + "\n" +
    "- rewrite: tex/" + u + ".tex\n" +
    "- source slice: slices/" + u + ".md\n" +
    "- log to create: tex/" + u + ".issues.md\n\n" +
    "Do not run LaTeX, do not open rex panes. Report per the brief.";
}

const jobs = units.map(function (u) {
  return { key: u.replace("/", "-"), agent: "worker", label: u, task: taskFor(u) };
});

const results = await runs.all(jobs);

const rows = results.map(function (r, i) {
  const text = (r && r.output) || "";
  const total = (text.match(/TOTAL\s+\d+\s+findings[^\n]*/i) || [""])[0];
  return {
    unit: units[i],
    ok: !!(r && r.ok),
    state: (r && r.state) || "",
    detector: total,
    tail: text.slice(-600)
  };
});

const failed = rows.filter(function (r) { return !r.ok; }).map(function (r) { return r.unit; });
return { launched: units.length, failed: failed, rows: rows };

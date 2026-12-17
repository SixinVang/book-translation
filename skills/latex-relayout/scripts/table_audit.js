// Table audit wave: one worker per section file that contains tables.
// args.units = ["ch03/sec04", ...]
const units = args.units || [];

function taskFor(u) {
  return "Working dir: " + (args.root || "<BOOK_ROOT>") + "\n\n" +
    "Read slices/TABLE_AUDIT_BRIEF.md first and follow it exactly: verify every table in your\n" +
    "section against the source slice, cell by cell, and repair what is missing or misaligned.\n\n" +
    "Your unit: " + u +
    "\n- table source of truth: slices/" + u + ".md" +
    "\n- file to fix: tex/" + u + ".tex" +
    "\n- log to append to: tex/" + u + ".issues.md\n\n" +
    "Do not run LaTeX, do not open rex panes, edit only those two files. Report per the brief.";
}

const jobs = units.map(function (u) {
  return { key: u.replace("/", "-"), agent: "worker", label: u, task: taskFor(u) };
});
const results = await runs.all(jobs);
const rows = results.map(function (r, i) {
  const text = (r && r.output) || "";
  const total = (text.match(/TOTAL\s+\d+\s+findings[^\n]*/i) || [""])[0];
  return { unit: units[i], ok: !!(r && r.ok), detector: total, tail: text.slice(-500) };
});
return { launched: units.length, failed: rows.filter(function (r) { return !r.ok; }).map(function (r) { return r.unit; }), rows: rows };

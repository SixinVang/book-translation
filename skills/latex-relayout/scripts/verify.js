// Phase-3 verification wave: 27 chapters x 3 thirds = 81 read-only reviewers.
// args.chapters = [{ c: 7, secs: ["sec00", ...] }, ...]
const chapters = args.chapters || [];

function thirds(list) {
  if (list.length <= 1) return [list];
  const k = Math.ceil(list.length / 3);
  const out = [];
  for (let i = 0; i < list.length; i += k) out.push(list.slice(i, i + k));
  return out;
}

const jobs = [];
for (const ch of chapters) {
  const parts = thirds(ch.secs);
  parts.forEach(function (secs, i) {
    const id = "ch" + String(ch.c).padStart(2, "0");
    jobs.push({
      key: id + "-part" + (i + 1),
      agent: "reviewer",
      label: id + " part " + (i + 1),
      task: "Working dir: " + (args.root || "<BOOK_ROOT>") + "\n\n" +
        "Read slices/VERIFIER_BRIEF.md first and follow it exactly. You are read-only: report, never edit.\n\n" +
        "Your unit: chapter " + ch.c + " (" + id + "), third " + (i + 1) + " of " + parts.length + ".\n" +
        "Sections to verify: " + secs.map(function (s) { return "tex/" + id + "/" + s + ".tex"; }).join(", ") + "\n" +
        "Their source slices: " + secs.map(function (s) { return "slices/" + id + "/" + s + ".md"; }).join(", ") + "\n" +
        "Chapter include file: tex/" + id + ".tex\n\n" +
        "Return the report table and the defect list from the brief. Do not run LaTeX, do not open rex panes."
    });
  });
}

const results = await runs.all(jobs);
const rows = results.map(function (r, i) {
  const text = (r && r.output) || "";
  return {
    unit: jobs[i].key,
    ok: !!(r && r.ok),
    state: (r && r.state) || "",
    report: text
  };
});
const failed = rows.filter(function (r) { return !r.ok; }).map(function (r) { return r.unit; });
return { launched: jobs.length, failed: failed, rows: rows };

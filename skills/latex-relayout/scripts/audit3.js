// Small parallel audit: args.tasks = [{ agent, task, label? }, ...]
const tasks = args.tasks || [];

const jobs = tasks.map(function (t, i) {
  return { key: t.label || ("audit-" + (i + 1)), agent: t.agent || "reviewer", task: t.task };
});

const results = await runs.all(jobs);
const rows = results.map(function (r, i) {
  return {
    unit: jobs[i].key,
    ok: !!(r && r.ok),
    state: (r && r.state) || "",
    report: (r && r.output) || ""
  };
});
const failed = rows.filter(function (r) { return !r.ok; }).map(function (r) { return r.unit; });
return { launched: jobs.length, failed: failed, rows: rows };

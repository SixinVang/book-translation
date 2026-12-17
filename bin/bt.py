#!/usr/bin/env python3
"""Book-translation state & progress helper.

State lives in work/<slug>/state.json (machine readable); progress.md at the
repo root is always re-rendered from all work/*/state.json files.

Commands:
  slug <bookfile>
  init-book <bookfile>
  set-stage <slug> <stage> <status> [--done N --total N --unit U --eta S]
  add-subagent <slug> --role ROLE --label TEXT [--run-id ID]
  update-subagent <slug> --run-id ID --status STATUS [--note TEXT]
  add-issue <slug> --text TEXT [--solution TEXT]
  resolve-issue <slug> --index N --solution TEXT
  need-user <slug> --text TEXT
  resolve-need <slug> --index N
  set-status <slug> <status> [--note TEXT]
  show <slug>
  progress [--quiet]

Stages: intake | refine | review | relayout | deliver
Statuses: queued | running | blocked | paused | done | failed | skipped
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORK = REPO / "work"
INPUTS = REPO / "inputs"
PROGRESS = REPO / "progress.md"
STAGES = ["intake", "refine", "review", "relayout", "deliver"]
STAGE_LABEL = {"intake": "准备", "refine": "精翻", "review": "审校",
               "relayout": "重排", "deliver": "交付"}
STATUS_LABEL = {"queued": "排队", "running": "运行中", "blocked": "阻塞",
                "paused": "暂停", "done": "已完成", "failed": "失败",
                "skipped": "跳过", "pending": "待开始"}
ROLE_LABEL = {"planner": "规划", "worker": "执行", "verifier": "核验",
              "latex-builder": "LaTeX 构建", "coordinator": "协调"}


def now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(book_path: Path) -> str:
    stem = book_path.stem
    ascii_stem = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    ascii_stem = re.sub(r"-{2,}", "-", ascii_stem)[:40].strip("-")
    raw = f"{book_path.resolve()}|{book_path.stat().st_size}".encode()
    h = hashlib.sha256(raw).hexdigest()[:8]
    return f"{ascii_stem}-{h}" if ascii_stem else f"book-{h}"


def load_yaml_minimal(path: Path) -> dict:
    """Use PyYAML when available; otherwise read the keys we need."""
    try:
        import yaml  # type: ignore
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        text = path.read_text(encoding="utf-8", errors="ignore")
        data: dict = {}
        for key in ["slug", "book", "format"]:
            m = re.search(rf"^{key}:\s*(.+)$", text, re.M)
            if m:
                data[key] = m.group(1).strip().strip('"')
        req: dict = {}
        m = re.search(r"^\s+target_language:\s*(.+)$", text, re.M)
        if m:
            req["target_language"] = m.group(1).strip()
        m = re.search(r"^\s+outputs:\s*\[(.*?)\]", text, re.M)
        if m:
            req["outputs"] = [x.strip() for x in m.group(1).split(",") if x.strip()]
        stages = {}
        for st, key in [("refine", "translate"), ("review", "review"), ("relayout", "relayout")]:
            mm = re.search(rf"^\s+{key}:\s*(true|false)", text, re.M)
            stages[st] = (mm.group(1) != "false") if mm else True
        req["stages"] = stages
        data["requirements"] = req
        prefs: dict = {}
        for k in ["max_tokens_per_chunk", "parallel", "toc_depth", "domain",
                  "style_preset", "glossary"]:
            mm = re.search(rf"^\s+{k}:\s*(.+)$", text, re.M)
            if mm:
                prefs[k] = mm.group(1).strip()
        data["preferences"] = prefs
        return data


def state_path(slug: str) -> Path:
    return WORK / slug / "state.json"


def read_state(slug: str) -> dict:
    p = state_path(slug)
    if not p.exists():
        sys.exit(f"bt: no state for slug '{slug}' ({p})")
    return json.loads(p.read_text(encoding="utf-8"))


def write_state(slug: str, st: dict) -> None:
    st["updated"] = now()
    p = state_path(slug)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def all_states() -> list[dict]:
    out = []
    if not WORK.exists():
        return out
    for s in sorted(WORK.glob("*/state.json")):
        try:
            out.append(json.loads(s.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            continue
    return out


# --------------------------------------------------------------------------- init

def cmd_init_book(args: argparse.Namespace) -> int:
    book = Path(args.bookfile)
    if not book.is_absolute():
        book = REPO / book if not book.exists() else book
    if not book.exists():
        sys.exit(f"bt: book not found: {book}")
    yml = book.with_name(book.name + ".yaml")
    if not yml.exists():
        sys.exit(f"bt: missing preference YAML {yml}; run pre-translation first")
    cfg = load_yaml_minimal(yml)
    slug = cfg.get("slug") or slugify(book)
    wdir = WORK / slug
    if (wdir / "state.json").exists() and not args.force:
        print(f"book already initialised: {slug} ({wdir})")
        return 0
    for sub in ["src", "tex", "tex-zh", "slices", "out", "audit", "images",
                "math", "glossary", "logs", "handoff"]:
        (wdir / sub).mkdir(parents=True, exist_ok=True)
    dst = wdir / "src" / f"book.src{book.suffix.lower()}"
    if not dst.exists():
        shutil.copy2(book, dst)
    sha = hashlib.sha256(book.read_bytes()).hexdigest()
    req = cfg.get("requirements") or {}
    prefs = cfg.get("preferences") or {}
    stages_cfg = req.get("stages") or {}
    stages = {
        "intake": {"status": "done", "started": now(), "ended": now(),
                   "progress": {"done": 1, "total": 1, "unit": "book"}},
    }
    for st in ["refine", "review", "relayout", "deliver"]:
        enabled = bool(stages_cfg.get(st, True)) if st != "deliver" else True
        stages[st] = {"status": "pending" if enabled else "skipped",
                      "started": None, "ended": None,
                      "progress": {"done": 0, "total": 0, "unit": ""},
                      "eta_seconds": None}
    state = {
        "slug": slug,
        "book": book.name,
        "title": (cfg.get("detected") or {}).get("title", book.stem),
        "format": cfg.get("format", book.suffix.lower().lstrip(".")),
        "book_path": str(book.relative_to(REPO)) if book.is_relative_to(REPO) else str(book),
        "yaml_path": str(yml.relative_to(REPO)) if yml.is_relative_to(REPO) else str(yml),
        "created": now(),
        "updated": now(),
        "status": "queued",
        "stage": "intake",
        "settings": {
            "max_tokens_per_chunk": prefs.get("max_tokens_per_chunk", 800),
            "parallel": prefs.get("parallel", 64),
            "toc_depth": prefs.get("toc_depth", 2),
            "domain": prefs.get("domain", "general-technical"),
            "style_preset": prefs.get("style_preset", "zh_technical_natural_order.yaml"),
            "glossary": prefs.get("glossary", "auto"),
            "target_language": req.get("target_language", "zh"),
            "outputs": req.get("outputs", ["bilingual_pdf", "monolingual_pdf"]),
            "models": req.get("models", {"translate": "deepseek-flash",
                                          "review": "deepseek-flash",
                                          "review_reasoning_effort": "high"}),
        },
        "stages": stages,
        "subagents": [],
        "issues": [],
        "needs_user": [],
        "eta_seconds": None,
        "notes": "",
    }
    (wdir / "book.json").write_text(json.dumps({
        "slug": slug, "book": book.name, "book_path": state["book_path"],
        "yaml_path": state["yaml_path"], "sha256": sha,
        "size": book.stat().st_size, "created": now(),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    write_state(slug, state)
    # per-book /tmp
    subprocess.run(["bash", str(REPO / "bin" / "book-tmp.sh"), "init", slug], check=False)
    print(f"initialised {slug}: {wdir.relative_to(REPO)}")
    return 0


# --------------------------------------------------------------------------- mutate

def cmd_set_stage(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    if args.stage not in st["stages"]:
        sys.exit(f"bt: unknown stage {args.stage}")
    s = st["stages"][args.stage]
    s["status"] = args.status
    if args.status == "running" and not s.get("started"):
        s["started"] = now()
    if args.status in ("done", "failed", "skipped"):
        s["ended"] = now()
    if args.done is not None:
        s["progress"]["done"] = args.done
    if args.total is not None:
        s["progress"]["total"] = args.total
    if args.unit is not None:
        s["progress"]["unit"] = args.unit
    if args.eta is not None:
        s["eta_seconds"] = args.eta
    st["stage"] = args.stage
    if args.status == "running":
        st["status"] = "running"
    elif args.status == "failed":
        st["status"] = "blocked"
    elif args.status == "paused":
        st["status"] = "paused"
    write_state(args.slug, st)
    emit_progress()
    return 0


def cmd_add_subagent(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    rid = args.run_id or f"sa-{len(st['subagents']) + 1:03d}"
    st["subagents"].append({
        "run_id": rid, "role": args.role, "label": args.label,
        "status": "running", "started": now(), "ended": None, "note": "",
    })
    write_state(args.slug, st)
    emit_progress()
    return 0


def cmd_update_subagent(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    hit = [s for s in st["subagents"] if s["run_id"] == args.run_id]
    if not hit:
        sys.exit(f"bt: no subagent run_id {args.run_id}")
    hit[-1]["status"] = args.status
    if args.status in ("done", "failed"):
        hit[-1]["ended"] = now()
    if args.note is not None:
        hit[-1]["note"] = args.note
    write_state(args.slug, st)
    emit_progress()
    return 0


def cmd_add_issue(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    st["issues"].append({"time": now(), "text": args.text, "status": "open",
                         "solution": args.solution or ""})
    write_state(args.slug, st)
    emit_progress()
    return 0


def cmd_resolve_issue(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    if not (0 <= args.index < len(st["issues"])):
        sys.exit("bt: issue index out of range")
    st["issues"][args.index]["status"] = "resolved"
    st["issues"][args.index]["solution"] = args.solution
    write_state(args.slug, st)
    emit_progress()
    return 0


def cmd_need_user(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    st["needs_user"].append({"time": now(), "text": args.text, "resolved": False})
    st["status"] = "blocked"
    write_state(args.slug, st)
    emit_progress()
    return 0


def cmd_resolve_need(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    if not (0 <= args.index < len(st["needs_user"])):
        sys.exit("bt: need index out of range")
    st["needs_user"][args.index]["resolved"] = True
    write_state(args.slug, st)
    emit_progress()
    return 0


def cmd_set_status(args: argparse.Namespace) -> int:
    st = read_state(args.slug)
    st["status"] = args.status
    if args.note:
        st["notes"] = args.note
    write_state(args.slug, st)
    emit_progress()
    return 0


# --------------------------------------------------------------------------- render

def fmt_dur(sec: float | None) -> str:
    if sec is None:
        return "—"
    sec = int(max(0, sec))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m"
    return f"{sec // 3600}h{(sec % 3600) // 60:02d}m"


def stage_progress(s: dict) -> str:
    p = s.get("progress") or {}
    done, total, unit = p.get("done", 0), p.get("total", 0), p.get("unit", "")
    if total:
        pct = min(100, int(done * 100 / total))
        return f"{done}/{total} {unit} ({pct}%)"
    if done:
        return f"{done} {unit}".strip()
    return "—"


def stage_eta(st: dict, sname: str) -> float | None:
    s = st["stages"].get(sname) or {}
    if s.get("eta_seconds") is not None:
        return s["eta_seconds"]
    p = s.get("progress") or {}
    done, total = p.get("done", 0), p.get("total", 0)
    if s.get("status") == "running" and done > 0 and total > done and s.get("started"):
        try:
            t0 = _dt.datetime.fromisoformat(s["started"])
            t1 = _dt.datetime.now(t0.tzinfo)
            elapsed = (t1 - t0).total_seconds()
            if elapsed > 0:
                return elapsed / done * (total - done)
        except Exception:  # noqa: BLE001
            pass
    return None


def subagent_counts(st: dict) -> tuple[int, int, int]:
    run = sum(1 for s in st.get("subagents", []) if s["status"] == "running")
    done = sum(1 for s in st.get("subagents", []) if s["status"] == "done")
    failed = sum(1 for s in st.get("subagents", []) if s["status"] == "failed")
    return run, done, failed


def current_stage(st: dict) -> str:
    for name in STAGES:
        s = st["stages"].get(name) or {}
        if s.get("status") not in ("done", "skipped"):
            return name
    return "deliver"


def render(states: list[dict]) -> str:
    nowstr = _dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    active = sum(1 for s in states if s.get("status") in ("running", "blocked"))
    queued = sum(1 for s in states if s.get("status") == "queued")
    done = sum(1 for s in states if s.get("status") == "done")
    lines = [
        "# 书籍翻译进度",
        "",
        f"更新: {nowstr} ｜ 活跃: {active} ｜ 排队: {queued} ｜ 已完成: {done} ｜ 共 {len(states)} 本",
        "",
    ]
    if not states:
        lines += ["（尚无书进入工作区。把书放进 `inputs/`，再调用 `pre-translation` 与 "
                  "`incremental-parallel-book-translation`。）", ""]
        PROGRESS.write_text("\n".join(lines), encoding="utf-8")
        return "\n".join(lines)

    # summary table
    lines += ["| 书 | slug | 阶段 | 进度 | 子代理(运行/完成/失败) | 预计剩余 | 状态 | 需要你提供 |",
              "|---|---|---|---|---|---|---|---|"]
    for st in states:
        sname = current_stage(st)
        s = st["stages"].get(sname) or {}
        r, d, f = subagent_counts(st)
        need = [n["text"] for n in st.get("needs_user", []) if not n.get("resolved")]
        need_txt = "—"
        if need:
            need_txt = need[0][:40] + ("…" if len(need[0]) > 40 else "")
        eta = stage_eta(st, sname)
        lines.append(
            f"| {st.get('title', st.get('book'))} | {st['slug']} | "
            f"{STAGE_LABEL.get(sname, sname)} | {stage_progress(s)} | "
            f"{r}/{d}/{f} | {fmt_dur(eta)} | "
            f"{STATUS_LABEL.get(st.get('status'), st.get('status'))} | "
            f"{need_txt} |"
        )
    lines.append("")

    for st in states:
        lines += [f"## {st.get('title', st.get('book'))} (`{st['slug']}`)", ""]
        checks = []
        for name in STAGES:
            s = st["stages"].get(name) or {}
            mark = "x" if s.get("status") in ("done", "skipped") else (
                "~" if s.get("status") == "running" else " ")
            checks.append(f"[{mark}] {STAGE_LABEL.get(name, name)}")
        lines.append("- 阶段: " + " ".join(checks))
        sname = current_stage(st)
        s = st["stages"].get(sname) or {}
        lines.append(f"- 当前阶段: {STAGE_LABEL.get(sname, sname)}"
                     f" ({s.get('status', 'pending')}) ｜ 进度 {stage_progress(s)}"
                     f" ｜ 预计剩余 {fmt_dur(stage_eta(st, sname))}")
        lines.append(f"- 状态: {STATUS_LABEL.get(st.get('status'), st.get('status'))}"
                     + (f" ｜ {st['notes']}" if st.get("notes") else ""))

        subs = st.get("subagents", [])
        if subs:
            r, d, f = subagent_counts(st)
            lines.append(f"- subagents: running {r} / done {d} / failed {f}")
            lines.append("")
            lines.append("  | run_id | 角色 | 任务 | 状态 | 用时 | 备注 |")
            lines.append("  |---|---|---|---|---|---|")
            for sa in subs[-40:]:
                dur = ""
                if sa.get("started"):
                    try:
                        t0 = _dt.datetime.fromisoformat(sa["started"])
                        t1 = (_dt.datetime.fromisoformat(sa["ended"])
                              if sa.get("ended") else _dt.datetime.now(t0.tzinfo))
                        dur = fmt_dur((t1 - t0).total_seconds())
                    except Exception:  # noqa: BLE001
                        dur = ""
                lines.append(f"  | {sa['run_id']} | {ROLE_LABEL.get(sa['role'], sa['role'])} | "
                             f"{sa['label']} | {sa['status']} | {dur} | {sa.get('note', '')} |")
            lines.append("")

        issues = st.get("issues", [])
        if issues:
            lines.append("- 遇到的问题与解决方案:")
            for it in issues[-10:]:
                icon = "✔" if it.get("status") == "resolved" else "•"
                sol = f" → {it['solution']}" if it.get("solution") else ""
                lines.append(f"  - {icon} {it['text']}{sol}")
        else:
            lines.append("- 遇到的问题与解决方案: 暂无")

        needs = [n for n in st.get("needs_user", []) if not n.get("resolved")]
        if needs:
            lines.append("- 需要你提供:")
            for n in needs:
                lines.append(f"  - [ ] {n['text']}  ({n['time']})")
        else:
            lines.append("- 需要你提供: 无")
        lines.append("")

    text = "\n".join(lines).rstrip() + "\n"
    PROGRESS.write_text(text, encoding="utf-8")
    return text


def emit_progress() -> None:
    render(all_states())


def cmd_progress(args: argparse.Namespace) -> int:
    text = render(all_states())
    if not args.quiet:
        print(text)
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    print(json.dumps(read_state(args.slug), ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("slug"); p.add_argument("bookfile"); p.set_defaults(fn=lambda a: (print(slugify(Path(a.bookfile))), 0)[1])

    p = sub.add_parser("init-book"); p.add_argument("bookfile"); p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_init_book)

    p = sub.add_parser("set-stage"); p.add_argument("slug"); p.add_argument("stage")
    p.add_argument("status"); p.add_argument("--done", type=int); p.add_argument("--total", type=int)
    p.add_argument("--unit"); p.add_argument("--eta", type=float); p.set_defaults(fn=cmd_set_stage)

    p = sub.add_parser("add-subagent"); p.add_argument("slug"); p.add_argument("--role", default="worker")
    p.add_argument("--label", required=True); p.add_argument("--run-id"); p.set_defaults(fn=cmd_add_subagent)

    p = sub.add_parser("update-subagent"); p.add_argument("slug"); p.add_argument("--run-id", required=True)
    p.add_argument("--status", required=True); p.add_argument("--note"); p.set_defaults(fn=cmd_update_subagent)

    p = sub.add_parser("add-issue"); p.add_argument("slug"); p.add_argument("--text", required=True)
    p.add_argument("--solution"); p.set_defaults(fn=cmd_add_issue)

    p = sub.add_parser("resolve-issue"); p.add_argument("slug"); p.add_argument("--index", type=int, required=True)
    p.add_argument("--solution", required=True); p.set_defaults(fn=cmd_resolve_issue)

    p = sub.add_parser("need-user"); p.add_argument("slug"); p.add_argument("--text", required=True); p.set_defaults(fn=cmd_need_user)

    p = sub.add_parser("resolve-need"); p.add_argument("slug"); p.add_argument("--index", type=int, required=True); p.set_defaults(fn=cmd_resolve_need)

    p = sub.add_parser("set-status"); p.add_argument("slug"); p.add_argument("status"); p.add_argument("--note"); p.set_defaults(fn=cmd_set_status)

    p = sub.add_parser("show"); p.add_argument("slug"); p.set_defaults(fn=cmd_show)
    p = sub.add_parser("progress"); p.add_argument("--quiet", action="store_true"); p.set_defaults(fn=cmd_progress)

    args = ap.parse_args()
    rc = args.fn(args)
    return int(rc or 0)


if __name__ == "__main__":
    raise SystemExit(main())

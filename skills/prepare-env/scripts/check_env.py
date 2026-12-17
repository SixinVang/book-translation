#!/usr/bin/env python3
"""Check that this repository's environment satisfies every business skill.

Read-only: reports missing requirements with exact fix commands. It never
executes a fix itself; the prepare-env skill shows the commands and asks the
user before running anything.

Usage:
    python3 skills/prepare-env/scripts/check_env.py [--json]

Exit code: 0 if every required check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
ENGINE = REPO / "engine" / "TranslateBooksWithLLMs"
VENV_PY = ENGINE / ".venv" / "bin" / "python"
ENV_FILE = ENGINE / ".env"

PY_MODULES = [
    "httpx", "lxml", "dotenv", "yaml", "fitz", "PIL", "tiktoken",
    "flask", "flask_socketio", "fontTools",
]
TEX_CLASSES = [
    "ctexbook.cls", "ctexart.cls", "xeCJK.sty", "booktabs.sty", "tabularx.sty",
    "xltabular.sty", "longtable.sty", "fontspec.sty", "graphicx.sty",
    "hyperref.sty", "makecell.sty", "tcolorbox.sty", "listings.sty",
    "fancyhdr.sty", "enumitem.sty", "amsmath.sty", "caption.sty", "titlesec.sty",
    "multicol.sty", "adjustbox.sty", "ragged2e.sty", "needspace.sty",
    "newunicodechar.sty", "mathtools.sty", "amsfonts.sty", "multirow.sty",
]
TOOLS_REQUIRED = ["xelatex", "kpsewhich", "pdfinfo", "pdffonts", "pdftotext",
                  "pdftoppm", "pdftocairo", "node", "python3"]
TOOLS_OPTIONAL = ["rex", "git"]
FONT_FILES = [
    "PingFangSC-Regular.ttf", "PingFangSC-Medium.ttf", "PingFangSC-Semibold.ttf",
    "KaitiSC-Regular.ttf", "KaitiSC-Bold.ttf",
]
REQUIRED_ENV_KEYS = ["DEEPSEEK_API_KEY"]
OPTIONAL_ENV_KEYS = ["DEEPSEEK_MODEL", "DEEPSEEK_DISABLE_THINKING",
                     "REVIEW_DEEPSEEK_MODEL", "REVIEW_DEEPSEEK_REASONING_EFFORT"]

VENV_FIX = (
    "uv venv engine/TranslateBooksWithLLMs/.venv && "
    "uv pip install --python engine/TranslateBooksWithLLMs/.venv/bin/python "
    "-r engine/TranslateBooksWithLLMs/requirements.txt fonttools"
)
UV_HINT = "请自行安装 uv：https://docs.astral.sh/uv/ （装好后确认 `uv --version` 可用）"
MACTEX_HINT = ("请自行从官网下载安装 MacTeX（https://www.tug.org/mactex/）或 "
               "TeX Live（https://tug.org/texlive/）；prepare-env 不会代安装")


class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []

    def add(self, cid: str, ok: bool, detail: str, *, required: bool = True,
            fix: list[str] | None = None) -> None:
        self.checks.append({
            "id": cid, "ok": bool(ok), "required": bool(required),
            "detail": detail, "fix": fix or [],
        })


def run(cmd: list[str], timeout: int = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as exc:  # noqa: BLE001
        return 127, str(exc)


def check_engine(r: Report) -> None:
    needed = [ENGINE / "translate.py", ENGINE / "translation_api.py",
              ENGINE / "src" / "config.py", ENGINE / "scripts" / "review_translation.py",
              ENGINE / "requirements.txt"]
    missing = [str(p.relative_to(REPO)) for p in needed if not p.exists()]
    r.add("engine.files", not missing,
          "engine snapshot present" if not missing else f"missing: {', '.join(missing)}",
          fix=["重新按方案 A 拷贝引擎快照到 engine/TranslateBooksWithLLMs/"])


def check_python(r: Report) -> None:
    v = sys.version_info
    ok = (v.major, v.minor) >= (3, 11)
    r.add("python.version", ok, f"python3 {v.major}.{v.minor}.{v.micro} (need >= 3.11)",
          fix=["brew install python@3.12"])


def check_uv(r: Report) -> None:
    path = shutil.which("uv")
    if not path:
        r.add("tool.uv", False, "uv not found (all Python deps must be managed by uv)",
              fix=[UV_HINT])
        return
    rc, out = run([path, "--version"])
    ver = out.splitlines()[0].strip() if out else "?"
    r.add("tool.uv", rc == 0, f"{path} ({ver})")


def check_brew(r: Report) -> None:
    """macOS: prefer Homebrew for non-Python deps; if absent, remind the user."""
    if sys.platform != "darwin":
        r.add("tool.brew", True, "not macOS — use the OS package manager manually",
              required=False)
        return
    path = shutil.which("brew")
    if path:
        r.add("tool.brew", True, f"{path}", required=False)
    else:
        r.add("tool.brew", False,
              "brew not found — install Homebrew manually (https://brew.sh); this script will not install it",
              required=False,
              fix=["请手动安装 Homebrew：https://brew.sh （安装后重跑 prepare-env）"])


def check_venv(r: Report) -> None:
    if not VENV_PY.exists():
        r.add("engine.venv", False,
              f"missing {VENV_PY.relative_to(REPO)} (create it with uv, not python -m venv)",
              fix=[VENV_FIX])
        return
    code = (
        "import importlib,sys\n"
        f"mods={PY_MODULES!r}\n"
        "bad=[]\n"
        "for m in mods:\n"
        "    try: importlib.import_module(m)\n"
        "    except Exception as e: bad.append(f'{m}: {e.__class__.__name__}')\n"
        "print('OK' if not bad else 'MISSING ' + ', '.join(bad))\n"
    )
    rc, out = run([str(VENV_PY), "-c", code], timeout=60)
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    ok = rc == 0 and bool(lines) and lines[-1] == "OK" and "MISSING" not in out
    r.add("engine.venv", ok,
          f"uv-managed venv ok ({VENV_PY.relative_to(REPO)})" if ok else f"venv issues: {out}",
          fix=[VENV_FIX])


def check_env_file(r: Report) -> None:
    if not ENV_FILE.exists():
        r.add("engine.env", False,
              f"missing {ENV_FILE.relative_to(REPO)} (holds API keys; never commit it)",
              fix=["cp ../TranslateBooksWithLLMs/.env engine/TranslateBooksWithLLMs/.env",
                   "# 或手动在 engine/TranslateBooksWithLLMs/.env 写入 DEEPSEEK_API_KEY=..."])
        return
    keys = []
    for line in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, val = line.split("=", 1)
        keys.append((k.strip(), val.strip()))
    d = dict(keys)
    missing = [k for k in REQUIRED_ENV_KEYS if not d.get(k)]
    # never print values; only names
    if missing:
        r.add("engine.env", False,
              f"{ENV_FILE.relative_to(REPO)} present but missing/empty keys: {', '.join(missing)}",
              fix=[f"在 engine/TranslateBooksWithLLMs/.env 中设置 {', '.join(missing)}"])
    else:
        model = d.get("DEEPSEEK_MODEL", "?")
        r.add("engine.env", True,
              f".env present; keys ok; DEEPSEEK_MODEL={model} (flash only, no deepseek-pro)")


def check_tools(r: Report) -> None:
    for tool in TOOLS_REQUIRED:
        path = shutil.which(tool)
        r.add(f"tool.{tool}", bool(path), path or f"{tool} not found",
              fix=[] if path else [_tool_fix(tool)])
    for tool in TOOLS_OPTIONAL:
        path = shutil.which(tool)
        r.add(f"tool.{tool}", bool(path), path or f"{tool} not found (optional)",
              required=False, fix=[] if path else [_tool_fix(tool)])


def _has_brew() -> bool:
    return shutil.which("brew") is not None


def _brew_or_manual(formula: str, manual_hint: str) -> str:
    if _has_brew():
        return f"brew install {formula}"
    return f"未找到 brew：请手动安装 Homebrew（https://brew.sh），或手动安装 {manual_hint}"


def _tool_fix(tool: str) -> str:
    if tool in ("xelatex", "kpsewhich"):
        return MACTEX_HINT
    if tool in ("pdfinfo", "pdffonts", "pdftotext", "pdftoppm", "pdftocairo"):
        return _brew_or_manual("poppler", "poppler（PDF 工具集）")
    if tool == "node":
        return _brew_or_manual("node", "Node.js")
    if tool == "uv":
        return UV_HINT
    if tool == "rex":
        return "安装 Rex 终端（可选，仅用于长任务可视化）"
    if tool == "git":
        return "xcode-select --install"
    if tool == "python3":
        return _brew_or_manual("python@3.12", "Python 3.12+")
    return f"安装 {tool}"


def check_tex_packages(r: Report) -> None:
    kp = shutil.which("kpsewhich")
    if not kp:
        r.add("tex.packages", False, "kpsewhich missing (install MacTeX/TeX Live first)",
              fix=[MACTEX_HINT])
        return
    missing = []
    for pkg in TEX_CLASSES:
        rc, out = run([kp, pkg])
        if rc != 0 or not out:
            missing.append(pkg)
    fix = ["请自行在 TeX Live Manager / 终端执行（prepare-env 不代跑）："
           "sudo tlmgr install ctex xecjk booktabs tools xltabular makecell tcolorbox "
           "listings enumitem caption titlesec multirow adjustbox ragged2e needspace "
           "newunicodechar mathtools amsfonts multicol hyperref fancyhdr"]
    r.add("tex.packages", not missing,
          "all required LaTeX classes/packages found" if not missing
          else f"missing: {', '.join(missing)}", fix=fix)


def check_latex_math(r: Report) -> None:
    kp = shutil.which("kpsewhich")
    if not kp:
        r.add("tex.lmroman", False, "kpsewhich missing", fix=[MACTEX_HINT])
        return
    rc, out = run([kp, "lmroman10-regular.otf"])
    r.add("tex.lmroman", rc == 0 and bool(out),
          out or "lmroman10-regular.otf not found (needed for math serif)",
          fix=["请自行执行：sudo tlmgr install lm"])


def check_fonts(r: Report) -> None:
    missing = [f for f in FONT_FILES if not (REPO / "fonts" / f).exists()]
    r.add("fonts.assets", not missing,
          "PingFang SC / Kaiti SC TTFs present (local only, not redistributed)" if not missing
          else f"missing in fonts/: {', '.join(missing)} (not shipped: Apple font licence forbids redistribution)",
          fix=["python3 skills/prepare-env/scripts/extract_fonts.py --write  # 从本机 macOS 系统字体提取（不随仓库分发）",
               "# 非 macOS：改用思源黑体/思源宋体（Source Han Sans/Serif SC = Noto Sans/Serif CJK SC）并调整 preamble；见 fonts/README.md"])
    if missing and sys.platform == "darwin":
        r.add("fonts.system", True,
              "macOS 系统字体 TTC 可作为提取来源（见 extract_fonts.py）", required=False)


def check_dirs(r: Report) -> None:
    for name in ["inputs", "outputs", "work", "skills", "engine"]:
        p = REPO / name
        ok = p.is_dir() and os.access(p, os.W_OK)
        r.add(f"dir.{name}", ok, str(p) + ("" if ok else " (missing or not writable)"),
              fix=[f"mkdir -p {name}"] if not p.is_dir() else [])


def check_tmp(r: Report) -> None:
    root = Path(os.environ.get("BOOK_TMP_ROOT", "/tmp/book-translation"))
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / f".probe-{os.getpid()}"
        probe.write_text("ok")
        probe.unlink()
        r.add("tmp.writable", True, f"{root} writable")
    except Exception as exc:  # noqa: BLE001
        r.add("tmp.writable", False, f"{root} not writable: {exc}",
              fix=[f"mkdir -p {root} && chmod u+rwx {root}"])


def check_models(r: Report) -> None:
    """House rule: flash models only; deepseek-pro must never be invoked/configured."""
    import re as _re
    pats = [
        _re.compile(r"-m\s+[\"']?[\w/.-]*(?:deepseek-v4-pro|deepseek-pro)\b"),
        _re.compile(r"--model\s+[\"']?[\w/.-]*(?:deepseek-v4-pro|deepseek-pro)\b"),
        _re.compile(r"\"model\"\s*:\s*\"[^\"]*pro\b"),
        _re.compile(r"\bmodel\s*[:=]\s*[\"']?[\w/.-]*(?:deepseek-v4-pro|deepseek-pro)\b"),
        _re.compile(r"\bmodel\w*\s*[:=]\s*[\"']?(?:deepseek/)?(?:deepseek-v4-pro|deepseek-pro)\b"),
    ]
    refs = []
    bases = [REPO / "skills", REPO / "bin"]
    for base in bases:
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix not in (".md", ".yaml", ".yml", ".py", ".sh", ".js"):
                continue
            if p.name == "check_env.py":
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:  # noqa: BLE001
                continue
            for i, line in enumerate(txt.splitlines(), 1):
                if any(pt.search(line) for pt in pats):
                    refs.append(f"{p.relative_to(REPO)}:{i}")
    r.add("models.flash_only", not refs,
          "no deepseek-pro invocation/config references in skills/bin" if not refs
          else f"deepseek-pro used in: {', '.join(refs[:10])}",
          fix=["删除这些调用/配置；本项目只允许 flash 模型（deepseek-flash）"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    r = Report()
    check_engine(r)
    check_uv(r)
    check_brew(r)
    check_python(r)
    check_venv(r)
    check_env_file(r)
    check_tools(r)
    check_tex_packages(r)
    check_latex_math(r)
    check_fonts(r)
    check_dirs(r)
    check_tmp(r)
    check_models(r)

    failed = [c for c in r.checks if c["required"] and not c["ok"]]
    data = {"ok": not failed, "required_failed": len(failed),
            "checks": r.checks}
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("# prepare-env report\n")
        for c in r.checks:
            mark = "OK  " if c["ok"] else ("FAIL" if c["required"] else "WARN")
            tag = "" if c["required"] else " (optional)"
            print(f"[{mark}] {c['id']}{tag}: {c['detail']}")
            if not c["ok"]:
                for cmd in c["fix"]:
                    print(f"       fix: {cmd}")
        print(f"\n{'ALL OK' if data['ok'] else str(len(failed)) + ' required check(s) failed'}")
    return 0 if data["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

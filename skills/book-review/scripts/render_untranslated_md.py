#!/usr/bin/env python3
"""Render out/audit/untranslated.md from the JSON produced by analyze_book.py,
epub_mirror_scan.py and epub_heading_scan.py."""

import json
import re
from collections import Counter, defaultdict

BOOK = "out/audit/_book_untranslated.json"
EPUB_MIRROR = "out/audit/_epub_unpaired.json"
EPUB_HEADINGS = "out/audit/_epub_headings.json"
OUT = "out/audit/untranslated.md"

CAT_LABEL = {"para": "段落", "list": "列表项", "heading": "标题",
             "table-head": "表头", "box-title": "提示框标题",
             "figure": "图注", "version": "版本标签", "glossary": "术语"}
STATE_LABEL = {"A": "有译文", "B": "EPUB 即英文", "C": "未自动定位"}
SEV_LABEL = {
    "P1": "成片英文：整段正文、整组列表项、整节标题仍为英文（对照 EPUB 有译文）",
    "P2": "孤立英文：单段/单项正文、应译标题、整行表头为英文",
    "P3": "标签级英文：版本标签、图注、术语缩写、命令名（属正常或影响很小）",
}


def clip(s, n=120):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "\u2026"


def chapter_of(stem):
    m = re.match(r"(?:ch|pr|pt|go|fm_|bk|ix)(\d+|[a-z]+)", stem)
    return stem


def esc(s):
    return s.replace("|", "\\|")


def main():
    book = json.load(open(BOOK, encoding="utf-8"))
    mirror = json.load(open(EPUB_MIRROR, encoding="utf-8"))
    heads = json.load(open(EPUB_HEADINGS, encoding="utf-8"))

    all_hits = [h for v in book.values() for h in v]
    sev = Counter(h["sev"] for h in all_hits)
    state = Counter(h["epub_state"] for h in all_hits)
    cat = Counter(h["cat"] for h in all_hits)
    body = sum(1 for h in all_hits if h["cat"] in ("para", "list"))

    # chapter rollup
    per_chapter = defaultdict(Counter)
    for f, v in book.items():
        stem = f[:-4]
        m = re.match(r"ch(\d+)", stem)
        key = f"第 {int(m.group(1))} 章" if m else stem
        for h in v:
            per_chapter[key][h["sev"]] += 1

    L = []
    A = L.append
    A("# 全书未翻译正文内容审计")
    A("")
    A("对象：`tex/units/*.tex`（261 个单元 → `tex/book.pdf`，1004 页）与 "
      "`build/epub/OEBPS/*.html`（双语 EPUB）。")
    A("口径：读者可见的**正文块**（段落 / 列表项 / 标题 / 表头 / 图注 / 版本标签）中仍为英文、"
      "且本应有中文对应物的地方；代码块（`<pre>`、`lstlisting`）、命令名、参数名、"
      "URL 与索引（`ix01.html`）不计。")
    A("")
    A("## 0. 结论")
    A("")
    A(f"* 全书仍有 **{len(all_hits)} 处英文正文块**，分布在 **{len(book)} 个单元文件"
      f"（{len(per_chapter)} 个章/部分）**。其中正文段落 {cat['para']} 处、列表项 {cat['list']} 处、"
      f"标题 {cat['heading']} 处、表头 {cat['table-head']} 处、其余（版本标签/图注/术语）"
      f"{cat['version'] + cat['figure'] + cat['glossary']} 处。")
    A(f"* 分级：**P1 {sev['P1']}**、**P2 {sev['P2']}**、**P3 {sev['P3']}**；"
      f"需要修的是 P1+P2 共 **{sev['P1'] + sev['P2']}** 处，P3 多为命令名/缩写，可不动。")
    A(f"* EPUB 对照：{state['A']} 处在 EPUB 里**已有中文**（LaTeX 生成器在嵌套双语容器中丢了译文），"
      f"{state['B']} 处在 EPUB 里**也是英文**（多为命令/参数名，属正常），"
      f"{state['C']} 处为缩写/短标签、无法自动定位（人工抽查后归为正常）。")
    A("* 翻译引擎侧：EPUB 的**正文段落与列表项 0 漏译**；真正未译的只有 "
      f"{sum(len(v) for v in heads.values())} 个标题中的少量可译标题"
      "（`12.2. Lustre Jobstats`、`15.5.3. Route Configuration Examples`、`16.5. LNet Health`）"
      f"以及 {sum(len(v) for v in mirror.values())} 处代码/表单元格级英文。"
      "因此这 360 处的**主因是 DocBook→LaTeX 的配对缺陷，而不是翻译缺失**。")
    A("")
    A("| 级别 | 块数 | 含义 |")
    A("|---|---|---|")
    for s in ("P1", "P2", "P3"):
        A(f"| {s} | {sev[s]} | {SEV_LABEL[s]} |")
    A("")
    A("集中在这些章（P1 块数）：")
    A("")
    A("| 章 | P1 | P2 | P3 |")
    A("|---|---|---|---|")
    for k, c in sorted(per_chapter.items(), key=lambda kv: -kv[1]["P1"]):
        if c["P1"] == 0:
            continue
        A(f"| {k} | {c['P1']} | {c['P2']} | {c['P3']} |")
    A("")
    A("## 1. 总表（文件 / 块数 / 类型）")
    A("")
    A("`EPUB` 列：`有译文`=EPUB 里同一位置有中文；`EPUB 即英文`=EPUB 也是英文；"
      "`未自动定位`=文本被生成器改写，未能在 HTML 中按串匹配（人工抽查）。")
    A("")
    A("| 文件 | 块数 | 类型（段落/列表/标题/表头/其他） | EPUB 对照 |")
    A("|---|---|---|---|")
    for f, v in sorted(book.items(), key=lambda kv: -len(kv[1])):
        c = Counter(h["cat"] for h in v)
        st = Counter(h["epub_state"] for h in v)
        types = "/".join(str(c[k]) for k in ("para", "list", "heading", "table-head"))
        other = c["version"] + c["figure"] + c["glossary"] + c["box-title"]
        A(f"| `{f}` | {len(v)} | {types}/{other} | "
          + " ".join(f"{STATE_LABEL[k]}{st[k]}" for k in ("A", "B", "C") if st[k])
          + " |")
    A("")

    for level in ("P1", "P2", "P3"):
        A(f"## {2 + ('P1', 'P2', 'P3').index(level)}. {level} 明细")
        A(SEV_LABEL[level] + "。")
        A("")
        files = [(f, [h for h in v if h["sev"] == level]) for f, v in book.items()]
        files = [(f, hs) for f, hs in files if hs]
        files.sort(key=lambda kv: -len(kv[1]))
        for f, hs in files:
            st = Counter(h["epub_state"] for h in hs)
            A(f"### `{f}` — {len(hs)} 块（"
              + "，".join(f"{STATE_LABEL[k]} {st[k]}" for k in ("A", "B", "C") if st[k])
              + "）")
            A("")
            A("| 行 | PDF 页 | 类型 | 原文片段（≤120 字符） | EPUB |")
            A("|---|---|---|---|---|")
            for h in sorted(hs, key=lambda x: x["line"]):
                page = h["page"] if h["page"] else "—"
                note = h.get("note") or ""
                extra = f"（{note}）" if note else ""
                A(f"| {h['line']} | {page} | {CAT_LABEL[h['cat']]} | "
                  f"{esc(clip(h['plain']))} | {STATE_LABEL[h['epub_state']]}{extra} |")
            A("")

    A("## 5. 证据样例（EPUB 有中文 → PDF 只剩英文）")
    A("")
    A("以下三处已逐字对照 EPUB 与 PDF，可作验收锚点：")
    A("")
    A("| 位置 | EPUB（有中文） | PDF（英文） |")
    A("|---|---|---|")
    A("| `ch09.tex:25` / PDF p116 | `ch09.html` `<h2>` 中文侧：`9.1. 通过lnetctl 配置LNet` | "
      "`9.1. Configuring LNet via lnetctl` 连出两行，无中文标题 |")
    A("| `ch23.tex:85` / PDF p428 | `ch23.html` `<h3>` 中文侧：`23.1.5.1.\xa0整目录迁移` | "
      "`23.1.5.1. Whole Directory Migration` 连出两行 |")
    A("| `ch30s03.tex:55` / PDF p525 | `ch30s03.html` 中文侧有 `--name 指定...` 对应条目 | "
      "`• --name specifies the nodemap that this fileset should be associated with (mandatory).` |")
    A("")
    A("成因（HTML 与生成器两侧都能对上）：这些块都在 `div.versionbox` / `div.notebox` → "
      "`div.bilingual-original` → `span.versioncontent` → `div.section` / `div.itemizedlist` 这样"
      "**嵌套**的双语对里。`src/docbook2tex.py` 的 `child_pairs()` 只把**同级直接相邻**的"
      "`bilingual-original` / `bilingual-translation` 配成一对，`payload()` 会把嵌套的双语对压成"
      "单侧内容，于是内部 `div.section` 拿不到中文兄弟，`dispatch()` 里那条"
      "`render_section_aligned()` 的整节对齐分支就不会触发，最终退化成孤立的 `\\begin{enblock}`。"
      "`ch09`、`ch30s03`、`ch34s05/06`、`ch36s04` 全部属于这一形态。")
    A("")
    A("修复方向（未实施，待决定）：在 `child_pairs()` 里对 `span.versioncontent` / 嵌套 "
      "`div.section` 递归做结构对齐，或重建 `tex/units`。")
    A("")
    A("## 6. EPUB 侧（翻译引擎）核查")
    A("")
    A("`out/audit/epub_mirror_scan.py`——对全书每个「>6 词、无汉字」的正文块，找到它所属的"
      "双语容器，再按同一结构路径去中文侧找对应元素：")
    A("")
    A(f"* 找不到中文对应的块共 **{sum(len(v) for v in mirror.values())}** 处，全部是表格单元格"
      "（参数名、命令语法、`dt/dd` 目录条目），无一处正文段落或列表项。")
    A("* 复现「约 840 块保留英文」这个数字：用同一口径（>6 个英文词、汉字占比 <2%）扫"
      "`div.bilingual-translation`，得 **879 块**，其中 **870 块含代码**（`<pre>`/`code`），"
      "只有 9 块不含代码（都是 URL、函数名、命令语法）。与「约 840 块、大多是代码」吻合。")
    A("* 即：EPUB 的正文段落/列表项**没有漏译**；那 879 块里的绝大多数是代码，属于期望行为。")
    A("")
    A("`out/audit/epub_heading_scan.py`——标题的中文侧与英文侧逐字相同者：")
    A("")
    A(f"* 共 **{sum(len(v) for v in heads.values())}** 个（1 个字母的术语表字母标题已排除），"
      "其中需要翻译的散文标题只有：")
    for f, v in heads.items():
        for h in v:
            if f in ("ch12s02.html", "ch15s05.html", "ch16s05.html") and \
                    h["text"] in ("12.2. Lustre Jobstats",
                                  "15.5.3. Route Configuration Examples",
                                  "16.5. LNet Health"):
                A(f"  * `{f}` — `{h['text']}`")
    A("* 其余是命令名 / 参数名 / 缩写（`44.2. lctl`、`19.5.1. lfs setstripe`、`38.6.2.1. ir_factor` …），"
      "保留英文是正确做法。")
    A("")
    A("## 7. 前 30 条原文片段")
    A("")
    A("按书中的顺序（`tex/units.json` 的单元顺序、单元内行号）取 P1，同一单元最多取 3 条，"
      "共 30 条，让每个受影响的章都有一条可核查：")
    A("")
    A("| # | 文件:行 | 页 | 级别 | 片段 |")
    A("|---|---|---|---|---|")
    order = {stem: i for i, (stem, *_rest) in enumerate(
        json.load(open("tex/units.json", encoding="utf-8")))}

    def book_pos(h):
        f = next(k for k, v in book.items() if h in v)
        return (order.get(f[:-4], 10 ** 6), h["line"])

    p1 = sorted((h for h in all_hits if h["sev"] == "P1"), key=book_pos)
    top, seen = [], Counter()
    for h in p1:
        f = next(k for k, v in book.items() if h in v)
        if seen[f] >= 3:
            continue
        seen[f] += 1
        top.append(h)
        if len(top) == 30:
            break
    for i, h in enumerate(top, 1):
        f = next(k for k, v in book.items() if h in v)
        A(f"| {i} | `{f}:{h['line']}` | {h['page'] or '—'} | {h['sev']} | "
          f"{esc(clip(h['plain']))} |")
    A("")
    A("## 8. 复现与未验证项")
    A("")
    A("```bash")
    A("pdftotext -layout tex/book.pdf $BOOK_TMP/book.txt   # analyze_book.py 用页码索引")
    A("python3 out/audit/analyze_book.py        # 360 处，写出 _book_untranslated.json")
    A("python3 out/audit/epub_mirror_scan.py    # EPUB 正文块对照，写出 _epub_unpaired.json")
    A("python3 out/audit/epub_heading_scan.py   # EPUB 标题对照，写出 _epub_headings.json")
    A("python3 out/audit/render_untranslated_md.py  # 生成本文件")
    A("```")
    A("")
    A("未验证 / 存疑：")
    A("")
    A("* `未自动定位` 的 34 行（`go01.tex` 术语缩写、`ch29s02.tex` 的 skn/ska/ski/skpi、"
      "`pr01.tex` 的 `Shell`、`ch01s02.tex` 的 `MDS`）判为合法英文，未逐条查 EPUB。")
    A("* `src/docbook2tex.py:25` 现在的 `EPUB` 指向 `src/lustre_manual.zh-bilingual.v4.epub`，"
      "该文件**不存在**（`src/` 里最新是 `v3.epub`，且 `v3` 只比 `fixed.epub` 多/少一个文件末尾换行）；"
      "`build/epub/` 与 `tex/units/` 都对应 `fixed.epub`。本报告按 `build/epub/` + `tex/units/` 现状比对。")
    A("* PDF 页号来自 `pdftotext tex/book.pdf` 的页序（含封面/目录，与印刷页码差 29）；"
      "只有文本在全书唯一出现时才给页号，所以许多行显示 `—`；重复标签（如 `Default Value`）不给页号。")
    A("* 未核对 `book.toc` 生成的目录条目本身是否中文；未核对 `sample/` 与 `images/`。")

    open(OUT, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("wrote", OUT, len(L), "lines")


if __name__ == "__main__":
    main()

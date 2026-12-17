# latex-relayout adapters（生成器）

本目录存放「EPUB/Markdown → LaTeX 草稿」的**生成器**，只做机械的 80%，剩下 20% 由
worker subagent 按 `STYLE_GUIDE.md` / `DEFECTS.md` / 切片重写。**这里只做了路径适配，没有改动
翻译业务逻辑**——业务逻辑的修改需要等真实的端到端翻译暴露出问题后再做。

统一环境变量（所有 adapter 都读取）：

```bash
export BOOK_ROOT=<repo>/work/<slug>     # 每本书工作目录（含 src/ tex/ images/ build/ …）
export BOOK_EPUB=<...>/book.zh-bilingual.restored.epub   # 要生成 LaTeX 的双语 EPUB
export BOOK_PY=<repo>/engine/TranslateBooksWithLLMs/.venv/bin/python
```

| 文件 | 适用源结构 | 输出布局 | 原工程 |
|---|---|---|---|
| `epub2tex.py` | Packt 式 EPUB（`Text/Chapter_i.xhtml`），含公式位图 `\inlimg` | `tex/chNN/secMM.tex`（239 节）、`tex/preamble_resolved.tex` | ML4T（`ml4t-latex/src/epub2tex.py`） |
| `docbook2tex.py` | DocBook 式 EPUB（平铺 `chNNsMM.html`），含 `versionbox`/`glossary`/`colspan` 表 | `tex/units/<stem>.tex`（261 单元）、`tex/book.tex`、`tex/frontmatter.tex`、`tex/units.json` | Lustre（`lustre-manual-zh/src/docbook2tex.py`） |
| `make_zh_edition_units.py` | 从 `tex/units/*.tex` 派生中文单语版（docbook2tex 布局，`--no-build`） | `tex-zh/` | Lustre |
| `md2tex.py` | 对齐的 `book.en.md` + `book.zh.md`（Markdown 路径，未来 PDF/纯文本支持） | `tex/body-bi.tex`、`tex/body-zh.tex`（`\ifbi` 开关） | Jane Street（`jane_street_.../src/md2tex.py`） |

选择规则（orchestrator 在 relayout 阶段判断）：

- EPUB 章节文件名为 `chNNsMM.html` 且含 DocBook `class="bilingual-original"` / `versionbox` / `glossary` →
  `docbook2tex.py`；
- EPUB 为 `Text/Chapter_i.xhtml`（Packt 式）且公式是 `\inlimg` 位图 → `epub2tex.py`；
- 源是 Markdown（PDF 抽取转写，当前仅留扩展位）→ `md2tex.py`。

用法：

- `skills/latex-relayout/scripts/*` 复制到 `$BOOK_ROOT/src/`（`gate.sh` 等按 `$ROOT/src/` 找它们）；
  **adapter 中 `epub2tex.py` 必须与 `scripts/*` 一起复制到 `$BOOK_ROOT/src/`（`make_slices.py` 会 import 它），`docbook2tex.py`/`md2tex.py` 不复制，直接从 skill 目录运行**（它们只读 `BOOK_ROOT`/`BOOK_EPUB` 环境变量）：

```bash
export BOOK_SKILL_DIR="$REPO/skills/latex-relayout"
"$BOOK_PY" "$BOOK_SKILL_DIR/adapters/docbook2tex.py" gen      # DocBook 式 EPUB
"$BOOK_PY" "$BOOK_SKILL_DIR/adapters/epub2tex.py" gen         # Packt 式 EPUB（见下方注意）
"$BOOK_PY" "$BOOK_SKILL_DIR/adapters/md2tex.py"               # Markdown 对（PDF 扩展位）
```

- `epub2tex.py` 是 ML4T 形态的参考 adapter：`tex/preamble.tex` 需先
  `cp "$BOOK_SKILL_DIR/templates/preamble.tex" "$BOOK_ROOT/tex/preamble.tex"`；它内置 27 章与
  `front_*`/`back_*` 文件名假设，换书时按需重写（属业务逻辑，待真实端到端需求驱动）。
- `docbook2tex.py` 通过 `BOOK_ROOT`/`BOOK_EPUB` 工作，并自己写 `tex/preamble_resolved.tex`
  （追加 DocBook `EXTRA_PREAMBLE`）。

注意：

- 两个 EPUB 生成器都读取 `skills/latex-relayout/templates/preamble.tex` 并写入
  `tex/preamble_resolved.tex`（`FONTDIR/` `LMDIR/` 占位符由生成器解析）；`docbook2tex.py` 还会追加
  DocBook 专用宏 `EXTRA_PREAMBLE`（`versionbox`、`cautionbox`、`glossentry`、`\bisecF` 等）。
- 任何重跑 `gen` 都会覆盖生成产物：**改生成器，不改产物**。
- 其他格式（PDF/DOCX/…）的 adapter 待真实端到端翻译需求出现后再写入本目录（扩展位）。

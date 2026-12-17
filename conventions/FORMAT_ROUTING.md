# 格式路由（FORMAT_ROUTING）

每个 skill 与编排器在开始执行**任何步骤之前**，先按本文件判定本书的格式并选择路由。
当前只有 **EPUB** 是端到端已实现路径；**PDF** 及其它格式只建立路由与扩展位，**尚未实现**，
命中未实现路由必须立即停手并报告 `unsupported_format`，不得产出半成品。

## 0. 目录布局（每个格式感知 skill 的结构）

```
skills/<skill>/
├── SKILL.md          # 路由：判定格式 → 显式指向 epub/SKILL.md 或 pdf/SKILL.md（pi 发现入口）
├── epub/SKILL.md     # EPUB 实现路径（现有完整流程）
├── pdf/SKILL.md      # PDF 路径（reserved 停手说明或 pdf-ready 差异说明）
├── scripts/ templates/ adapters/ ...   # 与格式无关的资产，留在 skill 根
└── (STYLE_GUIDE.md / DEFECTS.md ...)
```

- 格式感知 skills：`pre-translation`、`book-refine`、`book-review`、`latex-relayout`、
  `formula-extract-rewrite`、`formula-review`、`formula-backfill`、`formula-visual-qa`、
  `translate-books-with-llms`、`incremental-parallel-book-translation`。
- `prepare-env` 是纯环境检查，与格式无关，不设格式子目录。
- 约定：skill 根 `SKILL.md` 只做路由，不写流程细节；流程细节只在 `epub/` 与 `pdf/` 里。

## 1. 格式判定（唯一权威顺序）

1. `work/<slug>/state.json` 的 `format` 字段（`bt.py init-book` 写入）。
2. `inputs/<bookfile>.yaml` 的顶层 `format:` 字段（`pre-translation` 写入）。
3. `work/<slug>/src/book.src.<ext>` 的扩展名。
4. `inputs/<bookfile>` 的扩展名。

去掉前导点、统一小写。取到的值即 `FORMAT`。判定优先用路由脚本，避免各 skill 各写一套：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_SLUG=<slug>          # bt-route.py 只认 BOOK_SLUG / --slug / --book
# stage 取值：pre-translation | translate | refine | review | relayout | deliver
#            | formula-extract-rewrite | formula-review | formula-backfill
#            | formula-visual-qa | all（all 输出各 stage 明细，任一 stage 不支持则 exit 2）
python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage refine --json
# 新书（尚无 state.json / YAML）用书文件判定：
python3 "$REPO/bin/bt-route.py" --book "inputs/<bookfile>" --stage pre-translation --json
```

`bt-route.py` 输出：

```json
{
  "format": "pdf",
  "stage": "refine",
  "supported": false,
  "route": "reserved-pdf",
  "status": "reserved",
  "entry": "skills/book-refine/pdf/SKILL.md",
  "extension_point": "conventions/FORMAT_ROUTING.md#3-pdf-预留路径本轮只建路由不实现",
  "reason": "pdf 端到端未实现（stage=refine）；保留扩展位，返回 unsupported_format",
  "source": "state.json"
}
```

判定失败（找不到书 / 未知格式）时 `supported: false`、`route: "unsupported"`、`entry: ""`。

`state.json`/`bt.py` 的 stage 与 `bt-route.py` 的 stage 对照：`intake` ↔ `pre-translation`（+ `translate`），
`refine` ↔ `refine`，`review` ↔ `review`，`relayout` ↔ `relayout`（前置 `formula-*`），`deliver` ↔ `deliver`。

## 2. 格式状态矩阵

| `FORMAT` | 状态 | 路由 id | 编排器行为 | 各 skill 行为 |
|---|---|---|---|---|
| `epub` | **implemented** | `epub` | 走完整四阶段（refine → review → relayout → deliver） | 进入 `skills/<skill>/epub/SKILL.md` |
| `pdf`（需下游阶段：`refine`/`review`/`relayout`/`deliver`/`formula-extract-rewrite`） | **reserved**（未实现） | `reserved-pdf` | `bt.py need-user` + `status=blocked`，不阻塞其它书 | 进入 `skills/<skill>/pdf/SKILL.md`，只报告 `unsupported_format: pdf` 并退出 |
| `pdf`（`pre-translation`/`translate`/`formula-review`/`formula-backfill`/`formula-visual-qa`） | **pdf-ready**（本阶段可用 / 与格式无关） | `pdf-ready` | 可继续该阶段 | 进入 `skills/<skill>/pdf/SKILL.md`，按差异说明执行 |
| 其它（docx/md/txt/srt/fb2/mobi/azw3） | unsupported | `unsupported` | 同 `reserved-pdf`（`need-user` + `blocked`） | 同 `reserved-pdf` |

`reserved` 的含义：路由、扩展位、输入契约已固定，实现尚未接入。**不得**为 reserved 格式
临时跳步骤或手工绕过；需要提前做实验时在 `work/<slug>/` 外的独立目录进行，不写 `work/<slug>/` 与
`outputs/<slug>/`。

## 3. PDF 预留路径（本轮只建路由，不实现）

引擎层 `engine/TranslateBooksWithLLMs/translate.py` 已支持 PDF 输入（PyMuPDF 抽取 → 翻译 → 重排 PDF，
扫描件无文本层会被拒），产出是 **PDF**，没有 EPUB 结构；本仓库下游各阶段当前只吃 EPUB。
因此 PDF 在各 skill 里登记扩展点如下，实现时只在此处接入：

| skill | 阶段 | 现有 EPUB 入口（`epub/SKILL.md`） | PDF 路径（`pdf/SKILL.md`）与预留扩展点 |
|---|---|---|---|
| `pre-translation` | intake | 读 EPUB OPF/XHTML | **pdf-ready**：`pdftotext -f 1 -l 4` 读前几页；YAML 默认 `outputs: [bilingual_pdf, monolingual_pdf]` |
| `translate-books-with-llms` | 引擎 | `-i book.epub` | **pdf-ready**：引擎已支持 `-i book.pdf` → 默认 `book (zh-bilingual).pdf`（流水线可用 `-o` 命名，`--refine` 不适用） |
| `book-refine` | refine | `src/book.src.epub` → `protected/flat/zh-bilingual/restored/filled.epub`，`prep.py`/`restore.py`/`codemap.json` | `reserved-pdf`：待建 PDF 代码保护/还原脚本、PDF 版双语数据契约（当前契约是 EPUB `bilingual-original/-translation` DOM 类） |
| `book-review` | review | `--bilingual-epub` DOM 配对 | `reserved-pdf`：待建 PDF 抽取对齐文本 → `{en,zh}.json`（走已有 `--source/--translation` 路径），如 `make_review_dump_pdf.py` |
| `formula-extract-rewrite` | relayout 前置 | 从 `$BOOK_EPUB` 解包的 `build/epub/` 找公式位图 | `reserved-pdf`：待建从 PDF 页/嵌图抽取公式位图并生成同结构 `math/inventory.json` |
| `formula-review` | relayout 前置 | `math/map.json` + 公式位图 | **pdf-ready（与格式无关）**：只吃 `math/inventory.json`、`math/map.json` / 位图 |
| `formula-backfill` | relayout 前置 | `tex/` 中 `\inlimg{}{}` 替换 | **pdf-ready（与格式无关）**：只吃 `tex/` + `math/reviewed_map.json` |
| `formula-visual-qa` | relayout 可选 | 渲染 `tex/` 构建出的 PDF 页 | **pdf-ready（与格式无关）**：只吃构建产物 PDF + `tex/` |
| `latex-relayout` | relayout | `adapters/epub2tex.py`（Packt 式 EPUB）、`docbook2tex.py`（DocBook）、`md2tex.py`（Markdown/PDF/纯文本扩展位） | `reserved-pdf`：待建 `adapters/pdf2tex.py`（PDF → `tex/` 草稿）；其后的切片/子代理/门禁流程复用（`make_slices.py` 当前硬编码 EPUB 布局，需一并对齐） |
| `incremental-parallel-book-translation` | deliver / 编排 | Stage A–D 四阶段（`epub/SKILL.md`） | `reserved-pdf`：PDF 端到端接入前记 `need-user` + `blocked`，不写 `outputs/` |

## 4. 统一返回约定（reserved / unsupported 格式）

skill 命中 `reserved-pdf` 或 `unsupported` 时：

1. 不执行该 skill 的任何步骤、不创建 `tex/`、`out/`、`slices/` 等产物。
2. 输出一行可机读标记：`unsupported_format: <FORMAT> route=<route>`，并附本条路由的 `entry`。
3. 编排器收到后执行：
   ```bash
   python3 bin/bt.py add-issue <slug> --text "格式 <FORMAT> 路由 <route> 未实现；扩展位见 <entry>"
   python3 bin/bt.py need-user <slug> --text "格式 <FORMAT> 目前无端到端支持（预留扩展位：<entry>）"
   python3 bin/bt.py set-status <slug> blocked --note "unsupported_format: <FORMAT>"
   ```
   然后继续处理其它书，不空转等待。

## 5. 扩展约定（后续实现某个格式时）

- 在 `bin/bt-route.py` 增加 `<FMT>_ENTRY` / `<FMT>_READY_STAGES`（或扩展 `route()` 分支），并在
  `EPUB_ENTRY`/`PDF_ENTRY` 同级补齐每阶段 `entry`；`VALID_FORMATS` 加入该扩展名。
- 只接入 `pdf/SKILL.md`（或新格式子目录）与第 3 节表中对应扩展点，不改动 `epub/SKILL.md` 的业务逻辑与数据契约。
- 新格式的双语数据契约（段落配对/公式清单/图片资产）需先写入 `conventions/WORKSPACE.md` 的文件约定，
  再实现脚本。

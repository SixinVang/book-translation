# book-translation

把一本书从 `inputs/` 变成可交付的双语/全中文 PDF 与 EPUB（`outputs/`）的一组 skills +
TranslateBooksWithLLMs 引擎快照 + 全流程工具。经三本书端到端验证：*Machine Learning for
Trading*（1207 页双语 + 740 页中文）、*Lustre 2.x Operations Manual*（1013 页双语 + 671 页中文）、
*Jane Street Trading Guide*（23 页双语 + 14 页中文）。

**目前端到端支持 EPUB**；PDF/DOCX/Markdown 等格式留扩展位（`skills/latex-relayout/adapters/`，
`md2tex.py` 已做路径适配，业务逻辑待真实需求驱动）。

## 目录

```
book-translation/
├── inputs/                  # 用户直接放书（自动生成 <book>.yaml 翻译要求+偏好）
├── outputs/<slug>/          # 可交付成品 + REPORT.md
├── work/<slug>/             # 每本书独立工作目录（可续跑）
├── progress.md              # 全局实时进度（所有书/子代理/问题/方案/需要的资源/ETA）
├── engine/TranslateBooksWithLLMs/   # 引擎快照（本地改动 + PATCHES.md + local-changes.diff；
│                                    #   .venv 与 .env 需 prepare-env 修复/复制，不入库）
├── skills/                  # 7 个 skill
│   ├── prepare-env/
│   ├── pre-translation/
│   ├── incremental-parallel-book-translation/   # 编排者（入口）
│   ├── translate-books-with-llms/   # 引擎用法（官方 + 本地附录）
│   ├── book-refine/         # 精翻：prep/restore/flatten/fill_gaps/fix_fragments/verify
│   ├── book-review/         # 审校：review_translation + issues 修复链 + 只读审计 lane
│   └── latex-relayout/      # 重排（STYLE_GUIDE/DEFECTS/24 脚本/4 brief/adapters 生成器）
├── bin/                     # bt.py（状态+progress）、book-tmp.sh（/tmp 专属）、bt-budget.sh（并发预算）
├── conventions/             # RUNTIME_RULES / WORKSPACE / TMP / QUALITY_GATES
├── fonts/                   # 本机字体（PingFang/Kaiti 或思源黑体/宋体；不随仓库分发）
├── licenses/                # AGPL-3.0 归属
├── work/settings.yaml       # 并发/模型默认设置（用户过目点）
├── AGENTS.md                # 全局硬规则（pi 上下文自动加载，子代理继承）
└── .pi/settings.json        # 让 pi 发现 skills/
```

## 使用

1. **放书**：把 EPUB 放进 `inputs/`。
2. **一条指令**：让 agent 调用 skill `incremental-parallel-book-translation`（或
   `/skill:incremental-parallel-book-translation`）。它按顺序：
   - `prepare-env`：检查环境（Python venv/宏包/字体/密钥/工具/flash-only 检查）；缺失项给出命令并**先问你是否执行**；
   - `pre-translation`：为 `inputs/` 中缺 YAML 的书自动生成 `inputs/<book>.yaml`（读书名/前言/TOC 填领域、
     语言、风格、术语、产出、参数），并请你过目；**全部书已有 YAML 时才继续**；
   - 为每本书建 `work/<slug>/` 与 `/tmp/book-translation/<slug>/`，按 `work/settings.yaml` 的并发预算
     推进 `精翻 → 审校 → 重排 → 交付`，多本书可并行；实时更新 `progress.md`。
3. **交付**：`outputs/<slug>/` 下得到 `<Title> (zh-bilingual).pdf`、`<Title> (zh).pdf`、
   `<Title> (zh-bilingual).epub` 与 `REPORT.md`。

单独调用某个阶段：`prepare-env` / `pre-translation` / `book-refine` / `book-review` /
`translate-books-with-llms` / `latex-relayout`。

## 并发控制（用户过目点 ①，完整见 `conventions/RUNTIME_RULES.md` §3 与 `work/settings.yaml`）

| 维度 | 默认 |
|---|---|
| 活跃书 | `max_active_books: 2`（其余排队） |
| 翻译 | 每书 `--parallel ≤ 64`；跨书合计 ≤ 96（`bin/bt-budget.sh` 槽位） |
| 审校 | 每书 `≤ 64`；跨书 ≤ 96 |
| 重排波次 | 每书 `≤ 64` subagents/波（先数单元再切波）；跨书 `globalConcurrencyLimit ≤ 128` |
| 互斥 | 书级 flock `/tmp/book-translation/<slug>/lock/book.lock`；orchestrator 全局锁；每书同一时刻一个阶段/波次 |
| 构建 | `latex-builder` 子代理唯一可跑 LaTeX，每书同一时刻最多 1 个 |
| 长命令 | 主 agent 在 rex pane 运行（右侧 tiled，30% 宽，`--focus=false --keep-open`）；**subagent 禁开 rex** |
| sleep | **所有 agent、所有脚本单次 sleep ≤ 30 秒** |
| 模型 | **只用 flash**（`deepseek-flash` / `deepseek-v4-flash`），**禁止 deepseek-pro / deepseek-v4-pro** |

## 产出物形态（用户过目点 ②）

```
inputs/<Book>.epub
inputs/<Book>.epub.yaml        # 翻译要求 requirements + 自动偏好 preferences
outputs/<slug>/
  <Title> (zh-bilingual).pdf
  <Title> (zh).pdf
  <Title> (zh-bilingual).epub
  REPORT.md
work/<slug>/{book.json,state.json,src/,glossary/,tex/,tex-zh/,slices/,out/,audit/,logs/,handoff/}
progress.md                    # 顶层总表 + 每书小节（阶段/进度/ETA/subagents/问题/解决方案/需要你提供）
/tmp/book-translation/<slug>/{unpack,pdf,build,audit,lock}/   # 可再生临时，TMPDIR 指向这里
```

`progress.md` 每次阶段切换、波次开始/结束、阻塞、交付时自动重渲染。

## 质量门禁

见 `conventions/QUALITY_GATES.md`：

- 精翻：prep+restore 字节一致；`translate.py` 0 failed chunks；restore 0 missing sentinels；
  `verify.py` problems 0；漏译回填 0 failed；碎片修复幂等。
- 审校：review 全量 `ok`；issues/term_drift 逐条处理；修复后抽样无新 high；审计 lane 报告带证据。
- 重排：样式签收；切片数==单元数；`check_defects` 归零；公式 provenance 0 缺失；xelatex 0 error/0 缺字；
  白字页 0；overfull 低双位数；`book.toc` 稳定；无 PingFangHK。
- 交付：`outputs/<slug>/` 齐全 + REPORT.md + state done + progress.md 更新。

## 环境（`prepare-env` 自动检查，执行任何命令前先征求许可）

- **Python 依赖用 `uv` 管理**：`uv venv engine/TranslateBooksWithLLMs/.venv && uv pip install --python
  engine/TranslateBooksWithLLMs/.venv/bin/python -r engine/TranslateBooksWithLLMs/requirements.txt fonttools`。
  本机没有 `uv` 时请自行安装：https://docs.astral.sh/uv/ 。
- **LaTeX 套装（MacTeX / TeX Live）**：请从官网自行下载安装（https://www.tug.org/mactex/ 或
  https://tug.org/texlive/ ）；`prepare-env` 只提示，不代装。所需宏包：ctexbook/xeCJK/booktabs/xltabular 等。
- **其余工具**：macOS 优先 `brew`（Node、poppler：pdftotext/pdftoppm/pdftocairo/pdffonts/pdfinfo）；
  若本机没有 brew，请手动安装 https://brew.sh 或对应的依赖。`rex` 可选。
- 密钥：`engine/TranslateBooksWithLLMs/.env`（`DEEPSEEK_API_KEY=...`，gitignored）。
- 字体：PingFang SC / Kaiti SC 是 Apple 系统字体，**不随仓库分发**（许可原因见 `fonts/README.md`）；
  在本机 macOS 用 `python3 skills/prepare-env/scripts/extract_fonts.py --write` 提取到 `fonts/`（gitignored，
  执行前先征得用户许可）；非 macOS 改用**思源黑体 / 思源宋体**（Source Han Sans/Serif SC = Noto Sans/Serif CJK SC，见 `fonts/README.md`）。

## 关键经验（写进各 skill 的 traps/guardrails）

- `MAX_TOKENS_PER_CHUNK=800` 优于 2000（占位符失败 18.4% → 6.1%，0 失败）；`MAX_HTTP_CONNECTIONS` 是并发真上限。
- 引擎无独立 verify 阶段；`refine` 是文学化重写，技术书不用。
- `--custom-instruction` 只认 `Custom_Instructions/` 下安全文件名（绝对路径被静默忽略）。
- 术语表 job 启动时快照：运行中/resume 修改不生效。
- LaTeX：改生成器不改产物；`gen` 覆盖 `tex/`；杀 xelatex 会截断 aux/toc；表格里禁字面 `\end`；
  `tcolorbox` 跨页丢颜色 → 白字（`scan_white_text.py` 门禁）；`PingFang.ttc` face 0 是 HK 变体。
- 子代理/审计：只读 + 证据 + P1/P2/P3；先写报告再继续测量；worker 不跑 LaTeX。

## 归属

TranslateBooksWithLLMs 由 **@hydropix** 维护，AGPL-3.0；见 `licenses/` 与 `engine/TranslateBooksWithLLMs/LICENSE`。

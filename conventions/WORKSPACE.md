# 工作区约定（每本书一个工作目录）

## 顶层目录

```
book-translation/
├── inputs/                  # 用户直接放书（EPUB 目前支持；PDF 等留扩展位）
│   ├── <Book>.epub
│   └── <Book>.epub.yaml     # pre-translation 生成的翻译要求+偏好（用户可改）
├── outputs/<slug>/          # 可交付成品（见下）
├── work/<slug>/             # 每本书的工作目录（长期保留；可续跑）
├── engine/TranslateBooksWithLLMs/   # 引擎快照（.venv 在此，.env 在此）
├── skills/<skill>/          # 11 个 skill：根 SKILL.md 只做格式路由，流程在 epub/SKILL.md 与 pdf/SKILL.md
├── bin/                     # bt.py / bt-route.py / bt-lock.py / book-tmp.sh / bt-budget.sh
├── conventions/             # 本目录
├── fonts/                   # PingFang SC / Kaiti SC TTF
├── licenses/                # AGPL-3.0 等归属
├── work/settings.yaml       # 全局并发/模型设置
└── progress.md              # 全局实时进度（bin/bt.py 渲染）
```

## 一、inputs/

- 用户直接把书文件放在 `inputs/` 下（不要放子目录）。
- **格式路由**见 `conventions/FORMAT_ROUTING.md`（`bin/bt-route.py` 判定）：`epub` 端到端已实现；
  `pdf` 仅建立预留路由（`reserved-pdf`，未实现），其它格式 `unsupported`。每个 skill 先路由再执行。
- `pre-translation` 为每本尚无 YAML 的书生成 `inputs/<bookfile>.yaml`（同目录、同文件名 + `.yaml`）：
  - `requirements:` 流水线契约（`target_language`、`outputs`、`stages`、`models`）。
  - `preferences:` 自动填写的偏好（`domain`、`register`、`style_preset`、`glossary`、`max_tokens_per_chunk`、`parallel`、`toc_depth`、`relayout_style`）。
  - `review_status:` `auto_filled` / `user_reviewed`；`detected:` 从标题/作者/语言/前言/目录推断的元数据。
- 已有 YAML 永不覆盖（pre-translation 可重入：全部存在即只报告 ready）。
- `slug` 由 YAML 固化（与 `bin/bt.py slug <book>` 一致）。

## 二、work/<slug>/

```
work/<slug>/
├── book.json            # slug、book、book_path、yaml_path、sha256、size、created
├── state.json           # 状态机：stages / subagents / issues / needs_user / eta
├── src/                 # 输入副本 book.src.<ext>；精翻中间 EPUB（protected/flat/zh-bilingual/restored/filled）；code map；latex-relayout 脚本副本
├── glossary/            # glossary.json（词表）、style.yaml（风格预设）
├── tex/  tex-zh/        # 双语 LaTeX 工程 / 中文单语版
├── slices/              # 每节源切片（latex-relayout）
├── images/  math/       # 图片资产 / 公式清单与 provenance
├── out/                 # 构建产物（book.pdf、build-summary.json、defects.jsonl、verify/、fixlist/）
├── audit/               # 审计报告与中间 JSON
├── logs/                # translate*/review*/build*/gate*/final* 日志
└── handoff/             # 中断/交接说明（HANDOFF.md）
```

- 所有阶段以 `work/<slug>/` 为 `BOOK_ROOT`；`/tmp/book-translation/<slug>/` 只放可再生临时件（见 `conventions/TMP.md`）。
- 脚本约定输入/输出文件名（可用环境变量或参数覆盖）：
  - `book.src.<ext>`（输入副本）
  - `book.protected.epub`、`book.flat.epub`（预处理）
  - `book.zh-bilingual.epub`（引擎输出）
  - `book.zh-bilingual.restored.epub`（restore 后）
  - `book.zh-bilingual.filled.epub`（fill_gaps 后）
  - `book.zh-bilingual.reviewed.epub`、`book.zh-bilingual.repaired.epub`（review 阶段中间产物）
  - `codemap.json`

## 三、state.json

```json
{
  "slug": "...", "book": "...", "title": "...", "format": "epub",
  "status": "queued|running|blocked|paused|done|failed",
  "stage": "intake|refine|review|relayout|deliver",
  "stages": { "<stage>": {"status": "pending|running|done|failed|skipped",
                           "started": "...", "ended": "...",
                           "progress": {"done": 0, "total": 0, "unit": "chunk"},
                           "eta_seconds": null} },
  "subagents": [ {"run_id": "sa-001", "role": "worker|planner|verifier|latex-builder",
                   "label": "...", "status": "running|done|failed",
                   "started": "...", "ended": "...", "note": ""} ],
  "issues":    [ {"time": "...", "text": "...", "status": "open|resolved", "solution": "..."} ],
  "needs_user":[ {"time": "...", "text": "...", "resolved": false} ],
  "eta_seconds": null, "notes": ""
}
```

- 只用 `bin/bt.py` 修改，不在别处手写 JSON。
- `progress.md` 由 `bin/bt.py progress`（或任意变更命令的自动重渲染）生成，不手工编辑。

## 四、outputs/<slug>/

- `<Title> (zh-bilingual).pdf`、`<Title> (zh).pdf`（书名取 `inputs` 的 detected.title 或文件名）
- `<Title> (zh-bilingual).epub`（源为 EPUB 时保留双语 EPUB）
- `REPORT.md`：验收数字、门禁结果、OPEN 清单、已知限制
- 可选 `CHECKLIST.md`（quality gates 逐项结果）与 `glossary.json` 快照
- 交付由 `deliver` 阶段完成：从 `work/<slug>/out/` / `tex/` 复制并改名，绝不删除工作目录（缓存可复用）。

## 五、中断与续跑

- 每完成一个阶段或波次就落盘 `state.json` + `progress.md`；中断后重新调用 `incremental-parallel-book-translation` 会从 `state.json` 的 `pending/running` 阶段继续。
- CLI 任务用引擎 `--resume <job_id>`；review 用 `calls.jsonl` journal 续跑；子代理重跑只补未完成单元。
- 交班/暂停时写 `work/<slug>/handoff/HANDOFF.md`（当前状态、下一步、陷阱）。

# /tmp 规范（每本书一个专属目录）

目标：多本书同时翻译时互不污染；任何时刻都能从进程环境推导出唯一的临时目录。

## 路径

```
$BOOK_TMP_ROOT/                       # 默认 /tmp/book-translation（可覆盖）
  <slug>/                             # 每本书一个专属目录
    unpack/                           # EPUB 解包、PDF 抽取等可再生中间件
    pdf/                              # pdftocairo / pdftoppm 渲染页
    build/                            # xelatex 兜底临时（aux 等仍留在 work/<slug>/tex）
    audit/                            # 审计中间 JSON / 页面文本 / 临时脚本
    lock/book.lock                    # flock：标记该书正在被某阶段使用
  .budget/                            # 跨书并发槽位（translate/review/subagents）
  .orchestrator.lock                  # 防双开 orchestrator
```

- `<slug>` 由 `bin/bt.py slug <book>` 生成：输入文件名 ASCII 化（≤40 字符）+ `-` + sha256(绝对路径|大小) 前 8 位；写入 `inputs/<book>.yaml` 的 `slug:` 与 `work/<slug>/book.json`，之后所有阶段只读这个值，不重新推导。
- 目录创建：`bash bin/book-tmp.sh init <slug>`；查询：`bin/book-tmp.sh path <slug>`。

## 环境变量（每个阶段、每个子进程都要带）

```bash
eval "$(bash bin/book-tmp.sh env <slug>)"   # 导出 BOOK_SLUG、BOOK_ROOT、BOOK_TMP
export TMPDIR="$BOOK_TMP"                   # Python tempfile / mktemp / 引擎 / xelatex 兜底全部落进来
export BOOK_ROOT="$REPO/work/<slug>"
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
export BOOK_ENV_FILE="$REPO/engine/TranslateBooksWithLLMs/.env"
```

- 日志不放 `/tmp`：统一写 `work/<slug>/logs/`（构建、gate、翻译、审校日志），可在 rex pane 里 `tail -f`。
- 禁止在脚本里再出现裸 `/tmp/<通用名>`（如 `/tmp/book.txt`、`/tmp/l2`、`/tmp/ml4t-build.log`）。需要临时文件时一律用 `$BOOK_TMP/...` 或 Python `tempfile`（继承 `TMPDIR`）。`bin/book-tmp.sh env` 已保证未设 `BOOK_TMP` 时可由 `BOOK_TMP_ROOT` 兜底。
- 重跑同一书：`init` 幂等；若发现目录内容来自旧版本输入（`work/<slug>/book.json` 的 sha256 不同），先 `clean` 再 `init`。

## 生命周期

- 开始：`bin/bt.py init-book` 自动 `book-tmp.sh init`。
- 成功交付：默认保留（便于排查）；`book-tmp.sh clean <slug>` 可手工清；orchestrator 可带 `--clean-tmp` 在交付后清理。
- 失败/阻塞：保留。
- 清理旧目录：`bash bin/book-tmp.sh reap 7`（只删未被锁且超过 N 天的目录；**默认不自动执行**）。
- 清理冲突保护：`book-tmp.sh clean` / `reap` 遇到被持有锁的目录会拒绝（`python3 bin/bt-lock.py test <lockfile>` 判断）。

## 并发安全

- 同一本书：`/tmp/book-translation/<slug>/lock/book.lock` 上的 fcntl.flock 保证只有一个写者（阶段/构建）；
  用 `bash bin/book-tmp.sh lock <slug> -- <cmd...>` 或 `python3 bin/bt-lock.py run <lockfile> -- <cmd...>`（macOS 没有 flock(1)）。
- 多本书：目录互不相交；共享资源只有只读的引擎 venv、`engine/.env` 与 LLM API —— 后者由 `bin/bt-budget.sh` 全局槽位与 `conventions/RUNTIME_RULES.md` 的并发预算控制。

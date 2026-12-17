# book-translation — 全局规则（所有 agents 必读）

本目录是一组书籍翻译 skills（精翻 → 审校 → LaTeX 重排 → 交付），编排入口是
`skills/incremental-parallel-book-translation/SKILL.md`（格式路由页；EPUB 完整流程在
`skills/incremental-parallel-book-translation/epub/SKILL.md`）。在开始任何工作前：

1. 读 `conventions/RUNTIME_RULES.md`、`conventions/WORKSPACE.md`、`conventions/TMP.md`、
   `conventions/QUALITY_GATES.md`、`conventions/FORMAT_ROUTING.md`（格式路由：每个 skill 先判格式再执行；目前只有
   `epub` 端到端已实现，`pdf` 除 `pre-translation`/`translate`/与格式无关的 `formula-review`/`formula-backfill`/`formula-visual-qa` 为 `pdf-ready` 外，其余阶段为 `reserved-pdf` 预留路由；判定用 `bin/bt-route.py`）。
2. 硬规则（对主 agent、所有 subagent、所有脚本同等生效）：
   - **只允许 flash 模型**：`deepseek-flash` / `deepseek-v4-flash`。**禁止 `deepseek-pro` /
     `deepseek-v4-pro`**，任何位置都不得调用或引用。
   - **任何单次 `sleep` 不得超过 30 秒**（轮询、退避、等待都算）。
   - **subagent 一律不开 rex pane**；主 agent 长命令（>30s）用 `rex split --focus=false
     --keep-open` 在右侧 tiled pane 运行。子代理只通过文件与最终输出回报。
   - **所有检验类 skill 尽可能多并行 subagent**：formula-review、formula-visual-qa、book-review 审计/结构验证、
     latex-relayout 核验等在并发预算（64/128）内按最小合理单元切分并铺满并发，不得串行省事。
   - **formula-visual-qa 不主动启动**：仅当普通检测不理想或用户要求时，做一轮公式渲染视觉审查；常规流程默认跳过。
   - **LaTeX 构建只由 `latex-builder` 子代理执行**（或主 agent 明确代跑时在 rex pane 中带
     `timeout` 执行）；每本书同一时刻最多一个 builder；worker/verifier/planner 禁跑 LaTeX。
   - **`/tmp` 每本书专属目录**：`/tmp/book-translation/<slug>/`；在阶段/子进程前
     `eval "$(bash bin/book-tmp.sh env <slug>)"` 并 `export TMPDIR="$BOOK_TMP"`；禁止裸
     `/tmp/<通用名>`。
   - **每本书一个工作目录** `work/<slug>/`；进度只通过 `bin/bt.py` 写入
     `work/<slug>/state.json`，并自动重渲染根目录 `progress.md`。
   - **密钥只在 `engine/TranslateBooksWithLLMs/.env`**，不进入对话/日志/命令行。
   - **不改源仓库** `/Users/shixinwang/workspace/TranslateBooksWithLLMs` 与三本既有书工程；
     本目录是独立落地。生成器 `skills/latex-relayout/adapters/*.py` 只做路径适配，不改翻译业务逻辑。
3. 环境规则（`prepare-env`）：Python 依赖用 `uv`（缺 uv 请用户自装）；MacTeX/TeX Live 只提示用户从官网
   自装（不代装）；其余依赖用系统包管理器（macOS 用 `brew`，缺 brew 提醒用户手动安装）。
   **凡是在本机安装/删除/修改的命令（`uv venv`、`uv pip install`、`brew install`、复制 `.env`、字体抽取、
   `rm` 等）必须先征求用户许可**；只读检查（`check_env.py`）无需许可。
   其余 skill 的普通命令直接执行，**不需要逐条征求意见**；只有 `rm` 等危险/破坏性命令仍需先确认。
4. 编排者每次运行按顺序：`prepare-env` → `pre-translation` →（所有书 YAML 已存在才继续）
   按书推进阶段 → 交付。`pre-translation` 若本次新建了 YAML，先让用户过目再启动翻译。
5. 用户只需要过目并发控制（`work/settings.yaml` + `conventions/RUNTIME_RULES.md` §3）与
   产出物形态（`outputs/<slug>/` + `progress.md`）。

## 子代理上下文

- 主 agent 是协调者：规划（只读 planner）、执行（worker）、核验（verifier）、构建
  （latex-builder）分别用独立 subagent，避免把长日志/大文件读进主上下文。
- 子代理 brief 模板见各 skill 的 `templates/`；启动子代理时把必要路径（`BOOK_ROOT`、
  `BOOK_SLUG`、`BOOK_TMP`、`BOOK_PY`、`BOOK_ENV_FILE`）写进 brief。
- 子代理完成后，主 agent 用 `bin/bt.py update-subagent` 记录状态与摘要。

## Skill 开发与放置规则（格式路由原则）

今后新增 skill、新增输入格式、或修改现有 skill 时，**必须**遵循以下规则（权威细节见
`conventions/FORMAT_ROUTING.md`）：

### 1. 目录布局（格式感知 skill 强制）

```
skills/<skill>/
├── SKILL.md          # 只做格式路由（保留 name/description frontmatter 供 pi 发现），不写流程细节
├── epub/SKILL.md     # EPUB 实现路径（现有完整流程）
├── pdf/SKILL.md      # PDF 路径（reserved 停手说明 / pdf-ready 差异说明）
└── scripts/ templates/ adapters/ STYLE_GUIDE.md ...   # 与格式无关的资产留在 skill 根
```

- **不得**把流程细节写进 skill 根 `SKILL.md`；根 `SKILL.md` 只负责判定格式并指向 `epub/` 或 `pdf/`。
- **不得**在 skill 根平铺 `SKILL.md` 而不建 `epub/`、`pdf/` 子目录（纯环境/纯工具型 skill 除外，需显式豁免）。
- 仅与格式无关的 skill（如 `prepare-env`）可不设格式子目录，但必须在 SKILL.md 顶部写明豁免理由。
- 所有文档内引用其它 skill 的流程页时，写明确路径 `skills/<skill>/epub/SKILL.md` 或
  `skills/<skill>/pdf/SKILL.md`，不写 `skills/<skill>/SKILL.md` 当流程入口。
- 资源路径写仓库根相对路径（`skills/<skill>/scripts/...`、`skills/<skill>/templates/...`），
  不写依赖 cwd 的裸相对路径。

### 2. 路由与接入（新增格式时）

- 每个格式感知 skill 先判格式再执行，判定统一用 `bin/bt-route.py`，不各自实现一套判定逻辑：
  ```bash
  REPO=/Users/shixinwang/workspace/book-translation
  export BOOK_SLUG=<slug>
  python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage <stage> --json
  ```
- **新增输入格式**（如 docx 支持）必须按顺序完成：
  1. **先建路由目录**：为每个相关 skill 创建 `skills/<skill>/<fmt>/SKILL.md`（可与 `pdf/` 同构），
     根 `SKILL.md` 路由表补一行，未实现阶段写明停手约定与预留扩展点。
  2. 在 `bin/bt-route.py` 登记 `<FMT>_ENTRY` / `<FMT>_READY_STAGES`（或扩展 `route()` 分支），
     `VALID_FORMATS` 加入扩展名；格式判定保持 `state.json → inputs/*.yaml → src/book.src.<ext> → 输入扩展名` 顺序。
  3. 更新 `conventions/FORMAT_ROUTING.md`（§0 布局、§1 判定、§2 状态矩阵、§3 扩展点表、§5 扩展约定）。
  4. 仅当该格式的双语数据契约（段落配对/公式清单/图片资产/文件名约定）**先写入
     `conventions/WORKSPACE.md`** 后，才能实现脚本；实现只接 `skills/<skill>/<fmt>/SKILL.md`
     与扩展点，**不得改动既有 `epub/` 路径的业务逻辑与数据契约**。
  5. 未实现的阶段一律维持 `reserved-<fmt>` 语义：命中即不执行、不写产物，返回
     `unsupported_format: <fmt> route=reserved-<fmt>`，编排器记 `need-user` + `blocked`。
- **新增阶段/skill 名**时同步登记 `bin/bt-route.py` 的 `STAGES` 与 `EPUB_ENTRY`/`PDF_ENTRY`，
  并说明与 `state.json` stage（`intake/refine/review/relayout/deliver`）的映射。
- 禁止在 `reserved`/`unsupported` 格式上跳步骤、手工绕过或产出半成品到 `work/<slug>/`、
  `outputs/<slug>/`。

### 3. 契约与验收

- 每个 skill 的 `epub/SKILL.md`、`pdf/SKILL.md` 顶部写明路由入口与状态（`epub` 已实现；
  `pdf` 为 `reserved-pdf` 或 `pdf-ready` 并列出与 EPUB 的差异）。
- SKILL 中的命令、文件路径、环境变量、stage 名必须与实际脚本/harness 一致；改路由或搬目录后
  要跑一次全量路径与路由自检（`bt-route.py --stage all`、`grep` 旧路径残留、链接/文件存在性）。
- 新增/修改 skill 后，至少派只读 subagent 复核：路由一致性、路径存在性、脚本参数匹配、
  deepseek-pro 与 sleep≤30s 等硬规则。

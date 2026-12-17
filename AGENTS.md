# book-translation — 全局规则（所有 agents 必读）

本目录是一组书籍翻译 skills（精翻 → 审校 → LaTeX 重排 → 交付），编排入口是
`skills/incremental-parallel-book-translation/SKILL.md`。在开始任何工作前：

1. 读 `conventions/RUNTIME_RULES.md`、`conventions/WORKSPACE.md`、`conventions/TMP.md`、
   `conventions/QUALITY_GATES.md`。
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

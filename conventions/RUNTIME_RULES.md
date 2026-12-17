# 运行时规则（所有 agents 与脚本共同遵守）

## 0. 模型

- **只用 flash 模型**：翻译/审校/规划/执行/核验/builder 全部 `deepseek-flash`（引擎翻译可用 `deepseek-v4-flash`）。
- **禁止** `deepseek-pro` / `deepseek-v4-pro`（`work/settings.yaml` 的 `models.forbidden`）。任何脚本、配置或命令行**调用/配置**这两个名字视为缺陷（`prepare-env` 会扫描）；写作「禁止 pro 系模型」的说明文字除外。

## 1. sleep ≤ 30 秒

- **主 agent、所有 subagent（planner/worker/verifier/latex-builder/coordinator）、所有脚本**，任何一次 `sleep` 不得超过 **30 秒**（含轮询、重试退避）。
- 长任务：开 rex pane / 写日志 / 写状态文件，每轮 `sleep ≤ 30` 后再查看（`rex capture` 或读日志/状态文件）。
- 命令里需要等待时用 `timeout`（xelatex 等 1200s），不要用长 sleep 占住终端。

## 2. rex pane 与 subagent

- 主 agent：预计 >30 秒的命令（`translate.py`、`review_translation.py`、`xelatex`/`gate.sh`/`final_check.sh`、批量切片/审计）必须用 `rex split ... --focus=false --keep-open` 在右侧 tiled pane 运行，进度用 `rex capture -s <session> -b <block> --trim` 读取。
- **subagent 一律不开 rex pane**，不交互、不等待；通过文件与最终输出回报。
- 例外且唯一：`latex-builder` 子代理可以运行 xelatex/gate/final_check（见下），但不使用 rex；主 agent 可另开一个 rex pane `tail -f work/<slug>/logs/build-pass*.log` 给用户看。

## 3. 并发控制（默认值见 `work/settings.yaml`）

| 维度 | 默认 | 说明 |
|---|---|---|
| 活跃书数 | `max_active_books: 2` | 同时处于执行阶段的书；其余排队（按 inputs 文件名字典序） |
| 翻译 | 每书 `--parallel ≤ 64`；跨书 ≤ 96 | 通过 `bin/bt-budget.sh acquire translate <want> <cap>` 拿真实可用额度，命令用该值 |
| 审校 | 每书 `REVIEW_CONCURRENCY_DEEPSEEK ≤ 64`；跨书 ≤ 96 | 同上，stage=review |
| subagent 波次 | 每书 `≤ 64`/波；跨书 `≤ 128` | 先数单元再切波（如 239=64/64/64/47）；pi workflow `globalConcurrencyLimit` 用跨书上限 |
| 书级 | 一时刻一个阶段/波次 | `bin/bt-lock.py run /tmp/book-translation/<slug>/lock/book.lock -- <cmd>`（fcntl.flock；macOS 无 flock(1)）；同一时刻最多一个 builder |
| 重试 | subagent 失败 ≤2 次；CLI 中断用 `--resume <job_id>` | 429 交给引擎退避/自动暂停策略 |

- 阶段串行 per book：`intake → refine → review → relayout → deliver`。上一波 gate 绿才放下一波。
- **检验类 skill 并行铺满**：`formula-review`、`formula-visual-qa`、`book-review` 审计/结构验证、`latex-relayout` 逐节核验等所有只读检验，必须在预算内**尽可能多地并行启动 subagent**（按最小合理任务单元切分并用满每书/全局并发上限，如 64/128；不得为省事串行执行或只派 1 个）。批大小按“批数 ≈ 可用并发槽”调整，波次不得留空。
- **formula-visual-qa 默认不主动启动**：常规流程不自动触发；仅当普通检测结果不理想（lint/defect/overfull/构建告警/用户反馈可疑公式）或用户明确要求时，按 `skills/formula-visual-qa/epub/SKILL.md` 执行一轮渲染视觉审查。
- 主 agent 作为协调者：规划用只读 planner subagent、执行用 worker subagent、核验用只读 verifier subagent、构建用 `latex-builder` subagent，以实现主上下文与执行上下文解耦。主 agent 不把批量产物/长日志读进上下文，只读摘要与状态文件。
- orchestrator 自身：`python3 bin/bt-lock.py test /tmp/book-translation/.orchestrator.lock` 检查是否已有实例（跑整轮时用 `run` 包住）；参数、进度写 `work/<slug>/state.json`，`progress.md` 由 `bin/bt.py` 渲染。

## 4. 构建所有权

- `latex-builder` 是唯一允许执行 `xelatex` / `pdftocairo` / `pdffonts` / `pdfinfo` 的 subagent；worker/verifier/planner 禁跑 LaTeX、禁改 `.tex` 以外文件（各自 brief 为准）。
- 每本书同一时刻最多 1 个 builder；构建前必须删 `book.aux book.toc book.out book.lof book.lot book.pdf`，`timeout 1200 xelatex -interaction=nonstopmode -halt-on-error`，中间 pass 加 `-draftmode`。
- 构建/检查结果写 `work/<slug>/logs/build-passN.log` 与 `work/<slug>/out/build-summary.json`；builder 只回传紧凑摘要（exit、pages、errors、missing_glyphs、overfull、white_text_pages、near_blank、fonts、outline_count），不把整份日志带回主上下文。

## 5. 状态与进度

- 每次阶段切换、波次开始/结束、发现阻塞、交付：调用 `bin/bt.py ...` 更新 `work/<slug>/state.json`，并自动重渲染 `progress.md`。
- `progress.md` 必须包含：每本书的阶段/进度/预计时间、所有 subagent 进度、遇到的问题、解决方案、需要用户提供的资源。
- 需要用户决策/资源时用 `bin/bt.py need-user <slug> --text "..."`，并在回复中明确向用户提出。

## 5.1 环境与依赖（prepare-env）

- Python 依赖一律用本机 `uv` 管理（`uv venv` / `uv pip install`）；没有 `uv` 请用户自行安装
  （https://docs.astral.sh/uv/ ），不代装、不用 `python -m venv`/`pip`。
- LaTeX 套装（MacTeX / TeX Live）只提示用户从官网下载安装（https://www.tug.org/mactex/ ，
  https://tug.org/texlive/ ），**绝不代装**；缺失宏包只提示用户自己 `sudo tlmgr install ...`。
- 其余依赖优先当前系统包管理器：macOS 用 `brew`；没有 `brew` 则提醒用户手动安装（https://brew.sh）
  或手动安装依赖。
- **征求许可的范围**：只有会改变本机状态的命令需要先征求用户许可——安装/删除/修改类
  （`uv venv`、`uv pip install`、`brew install`、复制 `.env`、字体抽取、建目录、`rm` 等，集中在
  `prepare-env`）；只读检查（`check_env.py`）无需许可。**其余 skill 的普通命令直接执行，不需要逐条
  征求意见；仅 `rm` 等危险/破坏性命令仍需先确认。** 未获同意不得执行任何安装/删除类命令。

## 6. 密钥与归属

- 密钥只存在 `engine/TranslateBooksWithLLMs/.env`（gitignored）；对话、日志、命令行不出现密钥。
- TranslateBooksWithLLMs 为 @hydropix 的 AGPL-3.0 项目，保留 `licenses/` 与 `engine/TranslateBooksWithLLMs/LICENSE`。

## 7. 禁止事项

- 不让 subagent 开 rex pane；不让 worker/verifier 跑 LaTeX；不让多个 builder 同时构建同一本书。
- 不用 deepseek-pro；不把密钥写入任何文件；不在 `/tmp` 根下创建裸通用名文件。
- 不手工改生成器产物后当作最终版（改生成器或按 worker brief 记录到 `issues.md`）。

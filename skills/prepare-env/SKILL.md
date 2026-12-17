---
name: prepare-env
description: >-
  Check whether the current book-translation repository environment satisfies every
  business skill (uv and uv-managed Python venv/packages, engine snapshot and .env keys,
  XeLaTeX with MacTeX/TeX Live and required packages, PDF tools, Node, fonts, writable
  directories, /tmp isolation and flash-only model policy). Python dependencies are
  managed with uv; MacTeX/TeX Live must be installed by the user from the official site;
  other tools use the OS package manager (Homebrew on macOS) or are installed manually if
  it is missing. Asks for the user's permission before any command that installs, removes or
  modifies the local machine.
---

# prepare-env

> 格式路由：本 skill 是纯环境检查，**不适用**格式路由（无 `epub/`、`pdf/` 子目录；
> 见 `conventions/FORMAT_ROUTING.md` §0）。

检查 `book-translation/` 的运行环境是否满足所有业务 skill 的需求。**只读检查直接跑；凡是会改变本机状态的
修复命令（安装/删除/复制/写入）都先列给用户、逐条征求许可后才执行**。其余 skill 的普通命令不需要逐条
征求意见（仅 `rm` 等危险命令需确认）。

## 工具链规则（硬规则）

- **Python 依赖一律用 `uv` 管理**（`uv venv`、`uv pip install`）；不要用 `python -m venv` / `pip`。
  若本机没有 `uv`：**让用户自行安装**（https://docs.astral.sh/uv/ ），本 skill 不代装。
- **LaTeX 套装（MacTeX / TeX Live）**：只提示用户**自行从官网下载安装**
  （MacTeX: https://www.tug.org/mactex/ ；TeX Live: https://tug.org/texlive/ ），
  **绝不替用户安装**（不 brew cask，不下载 pkg，不跑安装器）。
- **其余依赖**：优先用当前操作系统的包管理器（macOS 用 **brew**；若没有 brew，提醒用户手动安装
  Homebrew https://brew.sh 或自行安装依赖）。缺失的 TeX 宏包只提示用户自己 `sudo tlmgr install ...`。
- **征求许可**：只读检查脚本 `check_env.py` 直接运行，无需许可；凡是在本机安装/删除/修改的命令
  （`uv venv`、`uv pip install`、`brew install`、复制 `.env`、字体抽取、系统目录 `mkdir`、`rm`、`tlmgr install`
  等）必须先征求用户许可。其余 skill 的普通命令无需逐条征求意见，只有 `rm` 等危险命令需先确认。

## 何时使用

- `incremental-parallel-book-translation` 每次启动的第一步（环境不满足则不得继续）。
- 换机器、升级依赖、修改 `.env` 或字体之后。
- 用户问"环境是否就绪 / 还差什么"。

## 步骤

1. **运行只读检查**（无需许可，直接执行）：

   ```bash
   python3 skills/prepare-env/scripts/check_env.py
   # 机器可读： python3 skills/prepare-env/scripts/check_env.py --json
   ```

2. 若输出 `ALL OK`（可含 `WARN (optional)` 行，optional 不阻塞）：报告"环境已满足所有业务 skill 需求"，返回。
3. 若有 required 检查失败：把失败项按下面格式列给用户（不要贴 `.env` 的值）：

   | 检查项 | 现状 | 建议动作（需你许可） |
   |---|---|---|
   | engine.venv | missing … | `uv venv engine/TranslateBooksWithLLMs/.venv && uv pip install --python engine/TranslateBooksWithLLMs/.venv/bin/python -r engine/TranslateBooksWithLLMs/requirements.txt fonttools` |
   | engine.env | missing … | `cp ../TranslateBooksWithLLMs/.env engine/TranslateBooksWithLLMs/.env`（或手动写入 `DEEPSEEK_API_KEY=...`） |

   - **逐条或整体询问用户"是否允许执行以上某条/全部命令？"**；在用户明确同意之前不得执行任何安装/删除/
     修改类命令（其余 skill 的普通命令不需要许可，`rm` 等危险命令除外）。
   - `uv` 缺失 → **只**给用户安装指引（https://docs.astral.sh/uv/），不代装。
   - MacTeX/TeX Live 缺失 → **只**提示用户去官网下载安装，不调用任何安装器/brew cask。
   - brew 缺失 → 提醒用户手动安装 Homebrew（https://brew.sh）或手动安装对应依赖，不代装 brew。
   - 其它工具（poppler、node 等）→ 给出 `brew install <formula>`（仅当 brew 存在）；用户同意后才执行。
   - TeX 宏包缺失 → 给出 `sudo tlmgr install ...` 让用户自行执行（本 skill 不代跑）。
4. 用户同意后执行其许可的命令：
   - 可能超过 30 秒的命令（`uv venv`、`uv pip install`、`brew install`）按
     `conventions/RUNTIME_RULES.md` 在 rex pane 运行，`sleep ≤ 30s`；
   - 执行完重新运行只读的 `check_env.py`，报告前后差异与仍缺项；
   - 用户拒绝执行 → 记录为阻塞项（若该书已有 `work/<slug>/state.json`，orchestrator 用
     `bin/bt.py need-user <slug> --text "..."`；若尚无任何 state，直接在回复/progress 中报告并结束本轮），返回失败状态。
5. optional 项（`rex`、`git`、`brew`）失败只提示，不阻塞；`python3` 是 **required**（缺则失败）。

## 检查覆盖

- `tool.uv`：`uv --version` 可用（Python 依赖管理工具；缺失=required 失败，仅提供安装指引）。
- `tool.brew`（optional）：macOS 包管理器是否存在；缺失仅提醒手动安装。
- `engine.files`：引擎快照关键文件（`translate.py`、`src/config.py`、`scripts/review_translation.py` 等）。
- `engine.venv`：`engine/TranslateBooksWithLLMs/.venv/bin/python`（**应由 uv 创建**）存在且可导入
  `httpx lxml dotenv yaml fitz(PyMuPDF) PIL tiktoken flask flask_socketio fontTools`。
- `engine.env`：`engine/TranslateBooksWithLLMs/.env` 存在且 `DEEPSEEK_API_KEY` 非空（只报键名，不打印值）。
- 工具：`xelatex kpsewhich pdfinfo pdffonts pdftotext pdftoppm pdftocairo node python3`
  （LaTeX 缺失 → 官方安装指引；其余缺失 → brew 或手动）；可选 `rex git`。
- TeX：`ctexbook.cls ctexart.cls xeCJK.sty booktabs tabularx xltabular longtable fontspec graphicx
  hyperref makecell tcolorbox listings fancyhdr enumitem amsmath caption titlesec multicol
  adjustbox ragged2e needspace newunicodechar mathtools amsfonts multirow` + `lmroman10-regular.otf`。
- 字体：`fonts/PingFangSC-{Regular,Medium,Semibold}.ttf`、`fonts/KaitiSC-{Regular,Bold}.ttf`
  （**字体文件不随仓库分发**：Apple 系统字体许可禁止再分发，见 `fonts/README.md`；在本机 macOS 上可用
  `python3 skills/prepare-env/scripts/extract_fonts.py --write` 从本机系统字体提取（写入本机，执行前需许可）；
  非 macOS（或希望开源字体）请改用**思源黑体 / 思源宋体**（Source Han Sans/Serif SC = Noto Sans/Serif CJK SC）
  并调整 preamble；详见 `fonts/README.md`）。
- 目录：`inputs/ outputs/ work/ skills/ engine/` 可写；`/tmp/book-translation` 可写。
- `models.flash_only`：skills/bin 中没有 deepseek-pro / deepseek-v4-pro 的调用或配置
  （本仓库硬规则：只用 flash 模型）。

## 禁止

- 未经用户明确许可执行任何安装/删除/修改类命令（复制 `.env`、安装/修复、字体抽取、建目录、`rm` 等）；
  只读检查不需要许可。
- 替用户安装 `uv`、MacTeX/TeX Live、Homebrew。
- 用 `python -m venv` / `pip` 管理 Python 依赖（必须用 `uv`）。
- 在对话/日志中打印 `.env` 的值。

## 输出

- 给用户的摘要：通过/失败项、建议动作、是否已询问并执行。
- 退出码：0 = 全部 required 通过；1 = 有 required 缺失（orchestrator 必须停下等待用户）。

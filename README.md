# book-translation

This is a workspace containing a collection of skills for end-to-end parallel deep translation and 
re-typesetting of books in PDF/EPUB format. Clone the project, copy your books to `inputs/`, 
launch the pi coding agent, and tell it to start translating. Then you can go do other things. 
A deeply translated and re-typeset book will be delivered to you later.

## Quick Start

1. Install a LaTeX distribution on your computer;
2. Install the pi coding agent by running the following command:

    ```bash
    curl -fsSL https://pi.dev/install.sh | sh
    ```

3. Copy the books you want to translate into `inputs/`;
4. Tell the agent to start translating.
    The agent will then check your environment and guide you through setting up anything required.

## Skills layout & format routing

每个格式感知 skill 采用「路由 + 按格式实现」的目录布局：

```
skills/<skill>/
├── SKILL.md          # 路由：先判定格式，再指向 epub/SKILL.md 或 pdf/SKILL.md
├── epub/SKILL.md     # EPUB 实现路径（当前唯一端到端已实现）
└── pdf/SKILL.md      # PDF 路径（reserved 停手说明 / pdf-ready 差异说明）
```

- 格式判定用 `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage <stage> --json`；权威规则见
  [`conventions/FORMAT_ROUTING.md`](conventions/FORMAT_ROUTING.md)。
- 目前只有 **EPUB** 端到端支持（精翻 → 审校 → LaTeX 重排 → 交付）；PDF 在
  `pre-translation`、引擎 `translate` 与格式无关的公式 review/backfill/visual-qa 阶段为 `pdf-ready`，
  其余阶段为 `reserved-pdf`（预留扩展位、未实现）。

## Usage

TODO

## Acknowledgement

This project uses [TranslateBooksWithLLMs](https://github.com/hydropix/TranslateBooksWithLLMs) as its engine,
extended with concurrency support. This allows the entire workspace to run translation tasks concurrently at high speed. It does result in faster token consumption, so we recommend using the deepseek-flash model.
We are very grateful for the work of [TranslateBooksWithLLMs](https://github.com/hydropix/TranslateBooksWithLLMs), which has removed language barriers for readers.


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

## Usage

TODO

## Acknowledgement

This project uses [TranslateBooksWithLLMs](https://github.com/hydropix/TranslateBooksWithLLMs) as its engine,
extended with concurrency support. This allows the entire workspace to run translation tasks concurrently at high speed. It does result in faster token consumption, so we recommend using the deepseek-flash model.
We are very grateful for the work of [TranslateBooksWithLLMs](https://github.com/hydropix/TranslateBooksWithLLMs), which has removed language barriers for readers.


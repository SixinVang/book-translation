# Formula 提取/重写 subagent brief（每批一份）

你是公式转写 worker。只处理分配给你的这一批 **task_NNN**。

- `BOOK_ROOT`: `<BOOK_ROOT>`
- `BOOK_SLUG`: `<slug>`
- `BOOK_TMP`: `<BOOK_TMP>`
- `BOOK_PY`: `<BOOK_PY>`
- 任务文件：`$BOOK_ROOT/math/tasks/task_NNN.md`（同目录有 `task_NNN.json`；公式图片在 `$BOOK_ROOT/math/images/`，contact sheet 在 `$BOOK_ROOT/math/sheets/sheet_NNN.png`（与 tasks 同级））
- 输出文件（**只允许写这一个文件**）：`$BOOK_ROOT/math/parts/part_NNN.json`

## 必读

1. 任务文件 `task_NNN.md`，里面列出每个公式：`id`、图片路径、上下文、`display` 提示。
2. 用 `read` 打开每个公式图片（或 contact sheet）逐张查看；不要凭上下文猜公式。

## 输出格式（严格 JSON）

```json
{
  "<id>": {
    "image": "MatheqEQ_0036.png",
    "tex": "\\lim_{n\\to\\infty} \\sigma_p^2 = 0,",
    "kind": "display",
    "confidence": "high",
    "notes": ""
  }
}
```

- `tex`：**纯 LaTeX 数学内容**，不要包含 `$`、`\[`、`\]`、`\begin{equation}` 等外层包裹；多行可用 `\\`/aligned 环境放在数学内容里。
- `kind`：`inline`（行内）、`display`（独立公式）、`text`（位图其实是文字/标签）、`open`（看不清/不确定）、`skip`（确认无需回填）。
- `open`/`skip` 必须写 `notes` 说明原因；`tex` 可为空串。
- `confidence`：`high|medium|low`。
- 保留原公式符号、上下标、粗体/正体（`\mathrm`/`\mathbf`）与标点；数字和希腊字母不得改写。
- **版式规范**：多行公式用左对齐（或居中）`aligned`，每行至多一个对齐 `&`；不要用行首 `&&` 复刻原图右对齐。条件竖线用 `\mid`。
- **源书疑点**：遇到明显 OCR/原书笔误（游离花括号、`\equiv,`、`, \cap \ldots`、上下文明显矛盾的变量）不要静默改写；保留原样并在 `notes` 写清疑点，`confidence` 用 `medium/low`。

## 规则

- 不要修改其他任何文件；不要运行 LaTeX；不要开 rex pane。
- 一次处理不完就分批写入前先写已确认的条目并最终覆盖完整 JSON；确保最终文件是合法 JSON。
- 完成后在最终输出给一句话摘要：`task_NNN: N/N 条，open=…，skip=…`。

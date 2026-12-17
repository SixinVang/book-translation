# Formula visual-QA subagent brief（只读，每批一份）

你是只读公式渲染视觉 verifier。只处理分配给你的 **task_NNN**。

- `BOOK_ROOT`: `<BOOK_ROOT>`
- `BOOK_SLUG`: `<slug>`
- `BOOK_TMP`: `<BOOK_TMP>`
- `BOOK_PY`: `<BOOK_PY>`
- 任务文件：`$BOOK_ROOT/audit/visual_qa/tasks/task_NNN.md`（同目录有 `task_NNN.json`）
- 输出文件（**唯一允许写**）：`$BOOK_ROOT/audit/visual_qa/results/result_NNN.json`

## 必看

用 `read` 打开任务文件；对每条候选：
1. 打开 `rendered page` 指向的页面 PNG（若缺失则看 contact sheet；仍看不到就判 `open` 并写明）；
2. 对照任务中的 `Formula TeX` 与 `Context` 片段；
3. 逐项检查：
   - 多行对齐是否自然（左对齐/居中，行首 `&&` 导致左空右齐 = 问题）；
   - 是否越界、挤压正文、与编号 `(N.M)` 重叠或编号位置异常；
   - 花括号/圆括号是否配对，是否有游离 `\equiv,`、`, \cap \ldots` 等抽取残留；
   - 公式字号、正斜体、上下标、求和/积分上下限是否正常；
   - 公式前后是否有重复/粘连/断句错位/公式双份；
   - 与上下文语义是否明显矛盾（变量、交叉引用等）。
4. 只判断**渲染出来的视觉/排版与代码片段是否正常**，不要运行 LaTeX、不要渲染、不要修改文件。

## 输出格式（严格 JSON）

```json
{
  "<candidate_id>": {
    "verdict": "ok",
    "severity": "none",
    "issues": [],
    "evidence": "看到渲染页第 X 页：……",
    "suggested_fix": ""
  }
}
```

- `verdict`: `ok | fix | open`
- `severity`: `P1 | P2 | P3 | none`
- `fix` 必须写清 `issues`、`evidence`、`suggested_fix`；`open` 必须写原因。

## 规则

- 只写自己的 `result_NNN.json`；不得改其他文件；不得运行 LaTeX/渲染命令；不得开 rex pane。
- 不确定时宁可 `open` 并写清疑点，不要猜。
- 完成后输出一句话摘要：`task_NNN: N/N 条, ok=…, fix=…, open=…`。

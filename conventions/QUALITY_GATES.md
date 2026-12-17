# 质量门禁（阶段验收标准）

数字来自 ML4T（1207 页双语 / 740 页中文）、Lustre（1013 页双语 / 671 页中文）、
Jane Street（23/14 页）三本书的实际运行；未达标即不得进入下一阶段（或必须记录 OPEN + 证据）。

## 阶段 1 — 精翻（refine）

| 门禁 | 标准 | 检查 |
|---|---|---|
| 代码保护往返 | prep+restore 与源 EPUB **字节一致** | `"$BOOK_PY" "$REPO/skills/book-refine/scripts/prep.py" --check` → `round-trip: identical` |
| 翻译完成 | `N/N chunks, 0 failed`；`report.txt` 无 untranslated/approximate 警告 | 读 `book.zh-bilingual.report.txt` |
| 哨兵还原 | `MISSING 0 sentinels` | `restore.py` 输出 |
| 结构完整 | XML 可解析、`<pre>` 逐字出现（bilingual 2x）、表行数不减、无残留 `ZQCODE/ZQTERM`、译文侧 CJK 占比 ≥ 0.35 | `"$BOOK_PY" "$REPO/skills/book-refine/scripts/verify.py"` → `problems 0` |
| 漏译回填 | `fill_gaps.py` 剩余失败 0（或逐条说明） | 其输出 `N blocks filled, 0 failed` |
| 碎片修复 | `fix_fragments.py` 幂等（再跑 0 removed） | 输出 `fragment prefixes removed: 0` |
| 库表 | `glossary/glossary.json` 存在；`glossary/style.yaml` 存在（或明确 none） | 文件存在 + 非空（≥1 条术语或明确 none） |
| 标题/公式邻域 | 无“上一段尾句并入下一标题”；`<math>` 内无中文汉字/中文标点；`informalEquation` 无扁平公式纯文本残留；无整章双语包裹 | `skills/book-review/scripts/audit_structure_contamination.py --epub <epub> --strict` → H1/H2/F1/F2/W1 0（或逐条 OPEN+证据） |

## 阶段 2 — 审校（review）

| 门禁 | 标准 |
|---|---|
| 评审完成 | `calls.jsonl` 中 `status==ok` 调用 ≥ 计划段数；0 失败（或已重试并记录） |
| 报告产物 | `out/review/report.md`、`issues.json`（含 `issues`/`term_drift`/`fix_terms`）存在 |
| 术语漂移 | `term_drift` 逐条表态：改词表 / 确认可接受并记录 |
| 高置信问题 | high-confidence issues 全部分类处理（修复 / 明确否决并写理由） |
| 修复链 | `--fix-terms`、`fix_toc_labels.py`、`audit_fixes.py`、`apply_sentence_fixes.py` 的结果落盘；修复后再 review 抽样 ≥ 10% 无新 high |
| 专项审计 | 只读 lane 报告（目录/图/代码/表格/未翻译/白字/**标题-公式邻域**）落盘 `work/<slug>/audit/`，每条 finding 带证据与 P1/P2/P3；`audit_structure_contamination.py --strict` 的 P1/P2（H1/H2/F1/F2/W1/I1）未清零不得进入重排 |
| 结构去污两阶段 | scan 一次列全案例+位置 → fix 写新 EPUB → 复扫 0 → 并行验证 subagents 报告 P1 全清；译文 CJK/公式/锚点守恒（工具：`repair_structure_contamination.py scan/fix`、`audit/verify_*.md`；`structure_rescan` 0 findings） |

## 阶段 3 — 重排（relayout，latex-relayout skill）

| 门禁 | 标准 |
|---|---|
| 样式签收 | 用户对 `sample.pdf` 明确 "ok"，改动回写 `STYLE_GUIDE.md` |
| 内容切片 | `make_slices.py` 断言切片数 == 单元数；公式位图就地标注 `⟦…⟧` |
| 逐节修复 | 每个 `sec*.tex` 有 `issues.md`；`check_defects.py` 单节 `TOTAL 0`（或全部 OPEN 有理由） |
| 核验 | 每章 3 个只读 reviewer 报告齐；fix 波完成；`build_fixlist` 归因主文件 |
| 公式 provenance | 公式缺失 0；交叉引用悬空 0（或有 `provenance_allow.json` 说明） |
| 公式编号/去重 | 有编号公式用 LaTeX 原生 `equation` + `\tag{N.M}`（无 `(N.M)` 散文编号段落）；双语独立公式块只出现一次，含行内公式的散文仍双语 |
| 公式排版规范 | 多行公式左对齐/居中 `aligned`（无行首 `&&` 右对齐模拟）；条件竖线 `\mid`；无游离花括号/`\equiv,`/`, \cap \ldots`；`lint_formula_style.py --strict` findings 0 或逐条 OPEN；`check_defects.py` D23/D24 0 |
| 公式渲染视觉审查（按需） | 默认不主动启动；仅当普通检测结果不理想或用户要求时运行 `formula-visual-qa` 一轮：候选页渲染 + 尽可能多并行只读视觉 verifier，`merge_visual_qa.py --strict` 通过（missing 0、无 fix、无 P1/P2 open）或逐条 OPEN 记录 |
| 构建 | `xelatex` exit 0；`^!` errors 0；`Missing character` 0；`Overfull` 低双位数且 ≤ 8pt（或逐条记录）；`book.toc` 多跑一遍 byte-identical |
| 白字 | `scan_white_text.py` → 白字页 0 |
| 字体 | `pdffonts` 无 `PingFangHK`；全部 emb=yes |
| 结构 | 双语/单语 PDF 页数、书签数、章节 include 数写入 `out/REPORT.md` |
| 中文单语版 | 可选：`make_zh_edition.py` 构建 0 error / 0 缺字；无残留英文正文（`<pre>` 除外） |

## 阶段 4 — 交付（deliver）

| 门禁 | 标准 |
|---|---|
| 产出齐 | `outputs/<slug>/` 有 `REPORT.md` 与要求的所有成品（按 `requirements.outputs`） |
| 报告内容 | 验收数字、门禁逐项结果、OPEN 清单（源缺陷只记录不编造）、已知限制 |
| 状态 | `state.json` 的 `deliver`/`status` 均为 done；`progress.md` 更新 |
| 清理 | 默认保留 `work/<slug>/` 与 `/tmp/book-translation/<slug>/`（可 `--clean-tmp`）；不留裸 `/tmp` 文件 |

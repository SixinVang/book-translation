# outputs/

每本书的可交付成品放在 `outputs/<slug>/`：

```
<Title> (zh-bilingual).pdf     # 中英双语版
<Title> (zh).pdf               # 全中文版
<Title> (zh-bilingual).epub    # 双语 EPUB（源为 EPUB 时）
REPORT.md                      # 验收数字、门禁结果、OPEN 清单、已知限制
```

由编排者 `incremental-parallel-book-translation` 的 deliver 阶段生成（从 `work/<slug>/` 复制并改名）。
中间工作文件在 `work/<slug>/`，临时文件在 `/tmp/book-translation/<slug>/`（见 `conventions/TMP.md`）。

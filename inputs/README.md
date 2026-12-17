# inputs/

把要翻译的书直接放在这个目录（**目前端到端支持 EPUB**；PDF/DOCX/MD 等格式留扩展位，
见 `conventions/FORMAT_ROUTING.md` 与各 skill 的 `pdf/SKILL.md`）。

```
inputs/<Book>.epub                 # 书文件
inputs/<Book>.epub.yaml            # pre-translation 生成的翻译要求 + 自动偏好（手工可改）
```

- 首次放入书后调用 `pre-translation`（或直接调用 `incremental-parallel-book-translation`），
  它会为每本书生成 `<bookfile>.yaml`，并请你过目 `requirements`（目标语言/产出/阶段/模型）与
  `preferences`（领域/风格/术语表/并发参数）。
- 修改 YAML 后无需重跑其他脚本；编排者会读取该契约。把 `review_status.user_reviewed` 改为 `true`
  可表示"已看过"。
- 不要放子目录；不要改名已开始翻译的书（`slug` 与 `work/<slug>/` 关联）。

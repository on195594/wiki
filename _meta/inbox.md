---
title: Inbox
created: 2026-04-16
updated: 2026-12-31
type: meta
status: current
---

# Inbox

只有已获保存授权且适合公开的待处理材料才记在这里；私有任务、会话和个人材料留在原载体。入库规则见 [[wiki-ingestion-workflow]]。

## 待入库

当前无待入库公开材料；新增待处理材料时按以下模板记录：

```markdown
- [ ] 粘贴一个链接，存入 `raw/articles/`
- [ ] 上传一个 PDF，存入 `raw/papers/`
- [ ] 记录一个值得长期保存的问题，整理到 `queries/`
```

## 入库检查清单
- 写入授权与公开准入先于 Inbox 与 `raw/` 落盘（不覆盖已有原始快照）。
- 动笔前先用 `wiki_reverse_lookup.py --source` 查重，优先并入现有主维护页（`NEW / CONFIRM / UPDATE / CONFLICT / SUPERSEDE` 判定见 [[wiki-ingestion-workflow]]）。
- Frontmatter、链接与页面写作规范遵循 [Schema](../SCHEMA.md#frontmatter) 与 [[hermes-wiki-page-writing-standards]]。
- 主题目录、日志追加、元数据同步与 `wiki_maintain.py --check` 门禁按 [Safe metadata synchronization](wiki-health-check-runbook.md#safe-metadata-synchronization) 执行。

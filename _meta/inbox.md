---
title: Inbox
created: 2026-04-16
updated: 2026-12-24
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
- 写入授权与公开准入已确认（先于 Inbox 和 raw 保存）
- 合格原始材料已保存到 `raw/`（不覆盖已有快照），或已引用现有公开规范/来源
- 已用 `wiki_reverse_lookup.py --source` 与窄词检索现有页面，按 `NEW / CONFIRM / UPDATE / CONFLICT / SUPERSEDE` 优先并入现有 owner，避免重复建页
- 已按 [Schema](../SCHEMA.md#frontmatter) 核对正式页必填字段。若使用 `description`，用一句话说明页面用途；若使用 `aliases`，核对文件名与标签冲突。局部 `[!volatile]` 的来源须列入页面 `sources`。
- 已补充至少两个指向其他页面的可点击 `[[wikilinks]]`。需要集中表达关系时再写 `## Relations`，格式见[写作规范](../concepts/hermes-wiki-page-writing-standards.md)。
- 已更新[主题目录](topic-index.md)的页面条目与 `updated`，同步后核对目录计数和章节路由；任务入口变化时同步 `index.md`（`draft` 标草稿，`closed` 历史计划可退出主索引）
- 已在 `log.md` 顶部按日期倒序追加本次公共仓库的 durable delta、证据边界与验证结果
- 已按[健康检查操作指南](wiki-health-check-runbook.md)完成适用检查与修改段落回读；同步清单前审查 raw 新增、删除及其授权，具体同步与验证步骤见 [Safe metadata synchronization](wiki-health-check-runbook.md#safe-metadata-synchronization)。

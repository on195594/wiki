---
title: MiniMax Bunny 的注意力成本与上下文恢复实验
type: raw-source
status: captured
created: 2026-12-26
sources: [https://x.com/Shijie_MiniMax/status/2135958034560291222, https://arxiv.org/abs/2612.13801]
---

# MiniMax Bunny 的注意力成本与上下文恢复实验

来源记录（2026-12-26 查阅，自撰摘要，未转载全文）：

- [@Shijie_MiniMax，《面向人类注意力的 Harness 工程：拆解 MiniMax Bunny 的核心机制》](https://x.com/Shijie_MiniMax/status/2135958034560291222)。文章将人的目标判断与跨任务协调分开，介绍了后台任务、通知分级与验收机制。
- [MiniMax Code: Harness Engineering for Agent Efficiency，arXiv:2612.13801，2026-12-08](https://arxiv.org/abs/2612.13801)。以下数字来自团队技术报告，不是独立复现。

## 读数边界

- 图 20、表 9 与附录 F.1 表 26：以阅读速度和切换耗时等参数折算用户投入。示例 A 中，三任务 G6/G4 为 0.803 倍，五任务 G5/G2 为 0.316 倍。两组使用不同配置，不能据此推断增加并发必然节省注意力。45 组敏感性设置中比较方向一致，不代表各组比值都落在这两个数之间，更不是真人计时。
- 表 6、图 13 与附录 B.4：M3.1-Flash 在 BEAM 1M 子集（8 段对话、144 问）上，保留检索时将压缩触发点从 95% 提前到 60%，均分差的 95% 置信区间为 −0.03 至 +0.09。固定 60% 的摘要轨迹，关闭检索后均分从 0.65 降至 0.47。主请求成本不含后台压缩，不能直接当作全系统成本。

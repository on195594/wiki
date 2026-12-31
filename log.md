# Wiki Log

> Public repository maintenance history. This log records reusable repository changes, not personal runtime state, private sessions, local backups or task transcripts.
> Format: `## [YYYY-MM-DD] action | subject`
> Entries older than 2026-12-01, except the 2026-09-20 public-boundary baseline record kept below, were removed from this file to keep it short; they remain in Git history (`git log -p -- log.md`). A separate in-tree log archive is intentionally not used (the health check treats `_meta/log-archive/` as a retired artifact location).

## [2026-12-31] fix | 修复 7 处 404 死链并切换 4 处 TLS/连接失效外链至官方镜像

- **OpenTelemetry GenAI（6 处 404）**：更新 `concepts/agent-pre-deploy-regression-and-trace-debugging.md` 中迁移/删除的 6 条 `open-telemetry/semantic-conventions-genai` 路径至现行官方文件或 PR（`docs/README.md`、`docs/gen-ai/invoke-agent.md`、`docs/gen-ai/non-normative/token-metrics-design.md`、`pull/440`、`docs/mcp/README.md`、`docs/gen-ai/evaluation.md`），不改动 `verified_at`/`review_by` 与 `[!volatile]` 块。
- **Dunbar 1993（1 处 404）**：将 `concepts/software-engineering-laws/software-engineering-laws-teams.md` 中失效的 UVM PDF 链接切换为 Cambridge Core 官方期刊摘要页（`DOI: 10.1017/S0140525X00032325`），并如实标注为期刊摘要。
- **TLS/连接异常（4 处）**：Horvitz (1999) 切换至微软研究院官方 HTTPS PDF 镜像；Gunawi et al. (2016) 切换至芝加哥大学 UCARE 实验室官方 HTTPS PDF（`socc16-cos.pdf`）；Plan 9 (1995) 切换至 `9p.io` 官方文档归档；Petrov (2006) 因作者站 TLS 证书过期且无第三方官方 HTTPS 镜像，暂改回作者站可用 HTTP PDF 链接。
- 涉及的 7 篇正式页均已更新 `updated: 2026-12-31`（未改动 `verified_at` 与 `review_by`）并同步 `_meta/catalog.json`；验证见本次复核输出。

## [2026-12-31] refactor | 结构化消融数据、收敛治理清单并按季度裁减日志

- 将 `wiki_navigation_ablation.py` 的 Markdown 表格正则抓取迁移至结构化用例文件 `_meta/navigation-ablation-cases.json`（仅存 `H1–H4` 自然语言问句/黄金页及 `CLAIM_12` 断言；`Q1–Q8` 仍由 `_meta/retrieval-benchmark.json` 单点维护，未改动该文件），图边解析复用 `wiki_health_check.WikilinkResolver` 并支持同名词干回退为仓库相对路径，拆分为可读辅助函数。治理文档改动前校验输出与基线字节级一致（`size_input_sha256`、`input_sha256` 及全部指标行零差异），补齐 2 个结构化加载与同名消歧/缺页失败回归测试，并同步 `SCHEMA.md`、`wiki-health-check-runbook.md` 与评测基准页引用。
- 精简 `concepts/hermes-knowledge-base-operating-flow.md` 与 `_meta/inbox.md` 中的重复维护清单，收敛为指向 `SCHEMA.md`、`wiki-ingestion-workflow`、`hermes-wiki-page-writing-standards`、`hermes-wiki-lint-and-health-check-standards` 与 `wiki-health-check-runbook.md` 的动作边界指针，保留外链与 `verified_at`/`review_by` 不变。
- 按季度裁减 `log.md`（移除 `2026-10` 与 `2026-11` 共 186 条旧记录，保留全部 `2026-12-*` 条目含 `2026-12-24` 入链锚点及 `2026-09-20` 公开边界基线；裁减前 1,410 行 / 418,809 B）。同步 `_meta/catalog.json`（仅评测页 `updated: 2026-12-31`）；验证：129 个单测、全量 `wiki_maintain.py --check`（6/6，健康 P0/P1/P2=0，别名 P1/P2=0，公开边界 0 违规 / 0 待复核候选，16 条已复核基线不变）与 `git diff --check` 通过。

## [2026-12-31] refactor | 收敛文件遍历、拆分健康检查缓存并去重标签门禁

- 在 `_meta/scripts/wiki_root.py` 统一收口 `CORE_FILES`、`SKIP_DIR_PARTS`、`rel`、`is_live_file`、`is_backup_candidate`、`is_formal_page`、`iter_live_files`、`iter_markdown_files` 与 `scan_live_and_backups`（目录级剪枝 `.git`、`__pycache__`、`.pytest_cache`、根 `.wiki-state`，保留 `.github/` 等隐藏目录在治理范围内），迁移 `wiki_health_check.py`、`wiki_alias_audit.py`、`wiki_catalog.py`、`wiki_tag_audit.py`、`wiki_status_projection.py`、`wiki_reverse_lookup.py`、`wiki_maintain.py` 与 `wiki_raw_source_urls.py`。
- `wiki_public_content_check.py` 在 Git 仓库内改用 `git ls-files --cached --others --exclude-standard -z` 仅扫描可发布面（本地扫描 374→371，不再误扫被忽略的 `.lycheecache` 与本地客户端配置，强制跟踪的 `.wiki-state` 与 ignored 文件仍阻断）。
- `wiki_health_check.py` 增加单次读盘与去代码缓存、拆分检查函数、新增 P2 `duplicate_tag_in_page`、移除冗余 P2 `missing_sources`（`build_report` 3.778s→3.396s，counts/notes/issues 不变）。
- `wiki_maintain.py --check` 与 `.github/workflows/wiki-checks.yml` 移除重复的 `wiki_tag_audit.py` 门禁步骤（保留独立按需统计 CLI），同步更新 runbook 与单测。验证：127 个单测与全量 `--check`（6/6）通过，独立 `wiki_tag_audit.py` 通过（0 未登记标签）。

## [2026-12-31] fix | 统一维护脚本契约、来源引用匹配与规范页标记

- 将受控 YAML frontmatter 标量/列表解析与日期解析收口到 `_meta/scripts/wiki_markdown.py`，统一处理引号与注释；移除 `wiki_catalog.py` 对 `wiki_alias_audit.py` 的反向依赖及 `wiki_public_content_check.py` 的重复 frontmatter 正则。
- 对齐 `wiki_maintain.py --freshness` 与 `SCHEMA.md` / `wiki_health_check.py` 的 `missing_review_by` 判据（仅 `volatility: high` 且存在 `verified_at` 时提醒）；支持 `--freshness --as-of YYYY-MM-DD` 并拒绝不适用于当前模式的 CLI 参数，同时复用 `wiki_markdown.strip_code` 修复 `wiki_status_projection.py` 的代码剥离差异。
- `unreferenced_raw_source` 改为精确 `raw/` 路径与无歧义链接匹配，消除短文件名裸词干误匹配。
- 为 7 篇核心治理页补齐 `source_policy: normative`（不改动 `verified_at` 与 `review_by`），移除 `wiki_status_projection.py` 的硬编码 `NORMATIVE_RULE_OWNERS` 白名单并同步 `_meta/catalog.json`、`SCHEMA.md` 与 runbook。补齐针对性回归测试；`wiki_maintain.py --check` 与前后 JSON 输出对比通过（未变更对外 `--freshness --format json` 协议）。

## [2026-12-29] update | 双轨投研的项目分工与技术依据

- [协作总纲](concepts/dual-track-investment-research-charter.md)明确 a-share-research 与 a-share-durable 的职责和验收原则；新增[技术对照](comparisons/a-share-research-vs-a-share-durable.md)，分开记录研究入口、提示词、估值、记忆与评价口径。公开版本只支撑相应项目；有限经验不作为可复现实验或收益证据。核对引用版本与算例，目录、健康和公开边界检查通过。

## [2026-12-29] add | A 股双轨投研协作总纲

- [协作总纲](concepts/dual-track-investment-research-charter.md)区分独立发现、同题首判和定向核查，明确研究结论与正式资金决定的边界。以合成算例说明估值规则导致的分歧，不据此推断投资成效。任务导航、主题目录和[公司分析决策地图](queries/company-analysis-decision-map.md)增加入口。目录、标签、公开边界和算例复算通过。

## [2026-12-26] update | 评测分母、上下文对照与检索指标

- [评测基线](concepts/production-agent-evaluation-baselines.md)区分等效和非劣效；[有状态验证](concepts/stateful-agent-environments-and-grounded-verification.md)区分数据库终态、必要输出与流程合规。
- [上下文工程](concepts/agent-context-engineering.md)区分需求呈现对照和失败后的恢复建议；[代码定位](concepts/repository-level-code-intelligence-layer.md)与[文档保真](concepts/ai-agent-document-fidelity-risk.md)按原表校准候选数、样本和降分口径。文献核对不等于实验复现，未延长复查期限。

## [2026-12-26] update | 财报口径、软件工程法则与多智能体实证纠偏

- [公司分析](queries/company-analysis-decision-map.md)区分供应商融资披露、租赁现金流分类和违约样本；[工程决策地图](queries/software-engineering-laws-decision-map.md)区分潜在通道与协调成本、设计原则与授权规则。
- [多智能体失效](concepts/multiagent-systemic-failure-modes.md)区分专家标注、自动标注和绘图样本；[编排](concepts/agent-orchestration-production-tradeoffs.md)分列性能指标和证据限制；[MCP 授权](concepts/mcp-stateless-architecture-and-authorization-boundaries.md)区分资源请求与令牌受众。局部查证未刷新整页核验或延长复查期。

## [2026-12-26] update | 工具成本、实验口径与客户端行为纠偏

- [工具选型](comparisons/agent-tool-and-interoperability-paradigms.md)按原表区分输入与账单、抽样池与实际噪声。删除无充分依据的固定节省比例；[候选缩减](concepts/ai-agent-tool-selection-architecture.md)分开计算召回和回退，[程序编排](concepts/hermes-agent-workflow-layering-and-adoption-order.md)分开计算输入量和实付费用。
- 依据官方文档更新 [Claude Code](concepts/claude-code-practical-workflow-tips.md) 的调度与恢复、[Codex](concepts/codex-agent-workflow-layering.md) 的技能发现及[模型适配](concepts/hermes-model-specific-harness-profiles.md)的局部核验。未复现实验或推定具体环境可用，未延长复查期限。

## [2026-12-26] update | OKF v0.3 读取边界、来源反查与历史页承接

- 对照 [OKF v0.3 原文](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md) 修订[字段对照](SCHEMA.md#local-fields-vs-okf-v02--v03)，说明[直接读取仓库](queries/okf-for-hermes-wiki-governance-assessment.md#直接读取仓库会遇到什么)时的发现范围、保留文件与核验语义。保留本地格式，未声明整包合规。
- [检索入口](operations/agent-shared-wiki-index.md)区分来源反查和替代关系反查。[主题目录](_meta/topic-index.md)和两篇已关闭记录给出现行方法入口。
- 补入正文引用的论文版本和原始材料，限定实验数字与会计准则的适用范围。[工具选型](comparisons/agent-tool-and-interoperability-paradigms.md)中 Arcade 输入 Token 降幅有两种记录，保留分歧待核。此次编辑未重验整页或调整复查期限。

## [2026-12-26] update | 多任务协调的注意力成本与压缩后回查

- 对照 MiniMax Bunny 文章与技术报告，在用户结果、子代理编排、资源优化和上下文工程四页补充通知分级、统筹边界、合格交付成本与决策恢复测试。区分模拟注意力与实测时间，保留实验条件，不设通用阈值。

## [2026-12-24] update | 常驻任务与编排恢复的适用条件

- 对照 [LangChain 的常驻 Agent 示例](https://www.langchain.com/blog/patterns-for-building-persistent-agents)，区分未回应的原提议与其他提议，明确每位用户的心跳范围。笔记清理前核对版本属于本库的并发保护建议。
- 通过 [Whitemon 同一文章 ID 的公开镜像](https://nitter.cf/0xWhitemon/article/2119430401701621865)核对七种症状、提前启动测试与已验收产物的保留方式。两篇文章各能反查到三页。此次核对限于新增段落，未重验整页或实测运行效果。

## [2026-12-24] fix | 三篇第三方全文改引发布页

- 因未确认全文公开再发布依据，移除三份网页快照及对应指纹。书目信息、原文链接和自写摘要分别保留在 [Anthropic 记忆实验](concepts/agent-experience-consolidation-loops.md#online-capture-and-offline-consolidation)、[GitHub Copilot 成本实验](concepts/ai-coding-assistant-context-budget-management.md#31-the-local-metric-trap-and-selective-output-compaction) 和 [Awan 的研究助手教程](concepts/agent-research-evidence-gate.md#summary)。
- 15 个正式页改用发布页 URL。Q5 的事后核对项区分教程行为与本库建议，题目、参考集、历史证据包和评分不变。同日的证据选择对照使用移除前的语料，后续复算应另记输入指纹。
- 按发布页反查分别命中 10、3、2 页，其他 185 个原始文件的指纹未变。移除后用默认窗口重新生成 Q1–Q8 的 `catalog` 证据包（输入指纹前缀 `1f86dcad3b5f`），均在 9,000 字节预算内，未重评历史回答。

## [2026-12-24] update | 来源追溯、导航同步与证据选择

- 目录、健康检查、关系反查和状态视图共用 Markdown 解析规则。来源反查识别 HTTP(S) 地址的 `docs:` 前缀，外链清单补入 11 份历史快照的来源地址。
- 两个清单写入入口都拒绝未经逐项复核的原文变动或缺失。[维护指南](_meta/wiki-health-check-runbook.md)说明章节路由、主题目录页数和显示日期的同步范围。OpenWiki 实验数据集中维护在[证据页](concepts/hermes-knowledge-freshness-and-claim-evidence.md#来源实验的机制与诊断信号)。
- [证据选择对照](queries/wiki-cross-source-evidence-navigation-benchmark.md#证据选择对照)分别记录候选命中与实际入包路径。新增五题在部分策略下少命中原始材料，保留默认 12 行窗口。本轮只评测离线检索，历史问答结果不变。
- 118 项测试通过，143 个正式页的健康检查和公开边界检查均无问题。重复同步后文件内容一致，188 份原始文件的指纹未变。外链工具离线提取到全部 187 个来源地址，未逐一检查网络可达性。

## [2026-12-21] update | 常驻 Agent 的注意力、调度与记忆整合

- 根据 [Patterns for building persistent agents](https://www.langchain.com/blog/patterns-for-building-persistent-agents) 更新 [[ai-agent-human-outcome-design-principle]]、[[hermes-agent-workflow-layering-and-adoption-order]]、[[hermes-memory-skills-wiki-boundaries]]，区分主动提议与约定交付、目标与唤醒机制、候选笔记与长期写入。示例频率不作为默认策略。

## [2026-12-16] update | Agent 故障初筛、并行依赖与局部恢复

- [失败闭环评估](concepts/agent-failure-closed-loop-evaluation.md)按七种症状引导取证。[子代理编排](concepts/subagent-orchestration-patterns.md)区分提前启动与安全并发。[生产编排](concepts/agent-orchestration-production-tradeoffs.md)补充已验收产物的条件复用和局部重跑。
- [Whitemon 的工程经验文章](https://x.com/0xWhitemon/status/2119430401701621865)提供初筛问题、提前启动测试与冻结产物的思路。读写冲突复核、依赖失效范围与恢复成本判断为结合已有知识的提炼。

## [2026-12-15] update | 持续任务的身份、调度与评测

- [会话路由](concepts/chat-to-agent-session-routing.md)区分多人线程中的私有上下文、执行身份和披露受众；[生产运行时](concepts/agent-production-harness-and-cloud-runtime-boundaries.md)补充续接时的授权复核、撤权与取消。
- [工作流分层](concepts/hermes-agent-workflow-layering-and-adoption-order.md)区分规则、定时判断与有界目标循环；[失败闭环](concepts/agent-failure-closed-loop-evaluation.md)以搜索占位符和截断写入说明评测器自检。
- [LangChain 工程自述](https://www.langchain.com/blog/how-we-rebuilt-langsmith-chat-into-a-persistent-agent)仅作为案例；受众审查、任务约束及回归断言为设计提炼。来源反查命中上述四页，主题目录仍为 143 页。

## [2026-12-14] add | 智能体中心与能力中心的跨端选型

- 新增 [架构对照](comparisons/agent-centric-vs-capability-centric-architecture.md)，用合成试算案例区分外部客户端的自主分析、应用托管的会话和独立计算规则；从架构任务入口、主题目录和 Harness 薄宿主小节接入。
- 工具可见性、会话元数据、单写进程和提交去重仅依据 Pi Durable 1.10.0 的公开文档与源码；选型建议是设计推论，不代表端到端验证。
- 验证：来源和关系反查均指向新增对照页；108 项维护测试通过，健康检查与公开边界检查均无问题。

## [2026-12-11] fix | 对齐治理规范、健康检查与维护脚本契约

- **健康检查与 YAML 1.2 受控子集校验**：`_meta/scripts/wiki_health_check.py` 新增正式页 YAML 1.2 受控子集语法校验（P1 `invalid_frontmatter_yaml`）与标量外层引号剥离（同步避免外层引号写入 `_meta/catalog.json`）；补齐正式页小写连字符文件名（P1 `invalid_formal_filename`）、非空 `title`、`created` / `updated` 日期格式（P1 `malformed_created` / `malformed_updated`）、`type` 与所在目录一一对应（P1 `formal_type_directory_mismatch`）、`entities/` 本地来源路径校验、`_meta/topic-index.md` 的 `Indexed pages` 计数核对（P1 `topic_index_count_mismatch`），以及排除 `log.md` 历史提及并覆盖 `raw/assets/` 全量原始文件的活跃引用校验（P1 `unreferenced_raw_source`）；新增正式页至少 2 个出向双链（P2 `insufficient_wikilinks`）、正文正式页双链反引号包裹（P2 `backticked_formal_wikilink`）与 `## Related` 到 `## Relations` 同步校验（P2 `related_missing_from_relations`）。
- **根目录解析、退出码与范围对齐**：`wiki_navigation_ablation.py` 接入 `wiki_root.resolve_root`（`--root` → `OBSIDIAN_VAULT_PATH` → 脚本所在仓库根）；`wiki_catalog.py`、`wiki_maintain.py`、`wiki_navigation_ablation.py` 与 `wiki_raw_source_urls.py` 在 CLI/运行时错误上统一返回退出码 `2`；`wiki_alias_audit.py` 与 `wiki_status_projection.py` 统一复用 `is_live_file`（仅跳过 `.git`、`.pytest_cache`、根 `_backups` 与根 `.wiki-state`，保留 `.github/` 等隐藏目录受检），补齐 `closed` 页与 `supersedes` 后继页双向词干重叠豁免及 `source_policy: normative` 动态排除；`wiki_retrieval_benchmark.py` 改为通过 `WikilinkResolver` 解析含路径前缀的 `## Relations` 目标并支持 `--cases` 指定题集。
- **规范与运维手册同步**：校准 `SCHEMA.md`、`[[wiki-health-check-runbook]]`、`[[managed-agents-knowledge-wiki-vs-governed-markdown-wiki]]`、`[[hermes-retrieval-priority-and-answer-path]]`、`[[hermes-wiki-page-writing-standards]]` 与 `[[wiki-ingestion-workflow]]` 中的脚本引用、来源前缀、目录清单与 CI 步骤描述，并补充离线回归单测（108 项单测全绿）。

## [2026-12-08] fix | 收紧健康检查与维护门禁契约

- 健康检查、catalog、标签审计与反向查询在 `.git` 之外只额外跳过根 `.wiki-state/`，它不再进入正式页或 catalog；`.github/` 等其他隐藏目录仍受检，公开边界检查对误跟踪状态目录的 `tracked-runtime-state` 不变。
- 新增 P1：`unterminated_frontmatter`、`missing_raw_source`（清单记录的 raw 已删除）、`missing_source_target`（`sources` 中的库内路径不存在，已存在的目录仍可引用；退役证据改用 `repository:<commit>` 或公开 URL）、`invalid_sources`（`sources` 改用反向查询同一套引号/块列表解析，`"raw/a,b.md"` 不再被逗号拆开）。新增 P2：`duplicate_relation_key`、`invalid_relation_target`（指向 index/log/`_meta`/raw 或歧义裸名）。
- 主题目录被首页链接时，只有它计入正式页收录；缺席的 draft query 仍为 P2 提醒。catalog 的 `aliases` 复用别名审计的引号感知解析。
- `wiki_maintain.py` 各模式互斥（`--check --fix` 改为用法错误），`--check` 同时检查未暂存与已暂存改动的 `git diff --check`；同步 [[wiki-health-check-runbook]]，补充离线回归测试。

## [2026-12-07] improve | 升级 AI 编程工程、仓库级代码智能与代码审查治理专题（P0+P1+P2）

- **P0 仓库级代码检索与安全审查一手实证补强**：在 [[repository-level-code-intelligence-layer]] 补入精确正则检索（Agentic/Instant Grep）与预构建向量代码索引的取舍及“空结果可行动性”边界（Cursor 2025-11 语义搜索对照与 2026-07 官方论坛确认停用嵌入索引、Max Nardit 2026-11 对 Claude Code 的二手转述）及 RefactorPlatform（`arXiv:2609.04898v2` 单模型消融，LSP 诊断平均仅 `+3.7 pp`）实证，更新 `R_loc` / `P_sym` 裁决矩阵并刷新 `verified_at: 2026-12-07`；在 [[ai-code-review-governance-and-convergence]] 新增安全默认通过率停滞（Veracode 2026 `56%` / `arXiv:2609.23270v1`）、包名幻觉与 Slopsquatting 供应链投毒（Spracklen USENIX Security 2025、`arXiv:2605.17062v4` 前沿复现 `3.6%–5.0%` 与 `23` 个曾含恶意软件建议名、CSA 2026-04 非官方简报）及代码克隆膨胀（GitClear 2025/2026），刷新 `verified_at: 2026-12-07` 并补挂与 [[repository-level-code-intelligence-layer]] 的横向关联边。
- **P1 SSOT 去重、安全拦截与中文风格统一**：在 [[how-i-should-use-hermes-for-ai-coding-with-typed-boundaries]] 第 6 节与反合理化拦截表新增禁止无校验直接 `pip/npm install` 未知包门禁，按单点事实源精简与概念页重复的 METR / Watanabe / Tian / ImpossibleBench 详细数字为路由引用；在 [[ai-coding-assistant-context-budget-management]] 精简第 4 节与仓库代码智能页重叠的 RepoMap / Agentless 展开并将末尾英文小节与 `章节路由:` 统一为中文。
- **P2 图谱闭环、目录同步与波次错峰**：为 [[how-i-should-use-hermes-for-ai-coding-with-typed-boundaries]] 与 [[ai-coding-agent-workflow-types]] 补齐缺失的横向 `## Relations` 边；仅对本次完成整页复核的 [[repository-level-code-intelligence-layer]] 与 [[ai-code-review-governance-and-convergence]] 顺延 `review_by`（`2027-04-24` / `2027-05-01`）；只做局部去重与路由的三页保留 `verified_at: 2026-11-02` 与 `review_by: 2027-01-31`，不以调日期代替复核；同步更新 `_meta/topic-index.md` 摘要。

## [2026-12-07] ingest | Agent 工单与异步交接

- 新增 [[agent-ticketing-for-async-handoffs]]：按发起者与执行者区分四种工单，提炼最小交接记录，并区分工单状态、验收证据和执行授权。LangChain 原文为案例证据，登记公开来源，不归档全文或配图；同步任务入口、主题目录和自主度／子代理编排关联。
- 来源反查命中新页，关系反查命中两条入边；Wiki 健康检查通过。

## [2026-12-03] improve | 多智能体编排专题 6 篇核心页补入 2025–2026 一手实证与安全治理边界

- **拓扑权衡与框架演进**：[[agent-orchestration-production-tradeoffs]] 补入 Kim 等预印本 v3 的协调轮次拟合（$T = 2.72(n+0.5)^{1.724}$，区别于摘要总体拟合 $R^2 = 0.373$）、SWE-bench Verified `20` 题子集与 BrowseComp-Plus 强弱混配小样本观测，Anthropic Multi-Agent Research System 与 BenchAgent（6 种 MAS 中 5 种落后单代理；PAE 设置下 Claude Code 风格运行时工作流）对照；补记 MAF 1.0 GA（2026-04-02，汇合 AutoGen 与 Semantic Kernel）及 AutoGen 归档。
- **子代理交接与跨边界委托**：[[subagent-orchestration-patterns]] 补入 OpenAI Agents SDK `is_enabled` / `on_handoff` 授权时机、ADK 2.0 Event `isolationScope`、外部存储引用交接、A2A 加入 AAIF（2026-08-27 公告）、A2ABreak v3（`37` 状态 / `76` 转移，`11` 个新漏洞）、委托链不累积权限与 `cline@2.3.0` 混淆副手案例。
- **系统性失效**：[[multiagent-systemic-failure-modes]] 补入共享失效下的选择性复核反转、竞争式辩论坍塌与同构协作边界、Flip-Test 翻转毁掉正确答案约 `2.4×`（8B 模型）、Minority Sentinel 少数派正确率、PROVE 共谋抑制、OWASP Q3 2026 评测代理遏制失效事件及 `ASI08` 与谱系图治理层。
- **自主度、有界循环与端云委派**：[[agent-autonomy-ladder-for-hermes-workflows]] 补入 CSA 非官方 AI 辅助研究稿 v2.0 的复合自主度与 L4 一分钟停机开关、LangGraph / ADK / OpenAI 护栏的 HITL 实现陷阱；[[loop-engineering-hermes-agent-workflow]] 补入执行停止与有效终止之分、Verdict 代理四态与周期预算、静默失败分类与接缝缩减；[[ai-task-delegation-patterns-from-local-cloud-hybrid-llms]] 补入 Minion/MinionS、xRouter、Planner-as-Router 实证与 `章节路由:`。三页及上述页面同时去除私有工具简写与聊天渠道名。
- **证据边界**：新增数字均回读原文或官方页面；Kim v3 附加分析与 Chen 表 9 的部分数字来自页面摘录而非逐字核对，CSA 框架为其自标的非官方 AI 辅助研究稿。各页 `verified_at` / `review_by` 保持原值，因未重核整页既有结论。

## [2026-12-03] improve | 完成 LifeOS 领域簇 P1/P2 扩展、跨页去重与图谱校准

- **同日审查校准**：SuperLocalMemory 4.0 改引 v2（作者已撤回 v1 的 `1.687–2.728 ms` 开销数字）；AIOS 改述为 Agent OS 软件分层；Vercel `71–98%` 改为其引用研究中的推理占比；Chronicle 补齐 `6` 个模拟事故的样本边界；下班心理脱离证据收口到 [[work-and-career-operating-model]] 并更正 $I^2$ 归属，[[personal-growth-operating-model]] 与 [[lifeos-overview]] 改为路由，后者把财务担忧耦合降为 `[推论]`。
- **补齐个人成长睡眠与心理脱离边界**：在 [[personal-growth-operating-model]] 新增第 5 条决策原则，补入慢性睡眠限制与主观困倦失准实证（Van Dongen 2003、Belenky 2003、Wüst 2024 单夜边界）及下班心理脱离元分析与纵向证据（Sonnentag & Fritz 2007/2015、Wendsche & Lohmann-Haislah 2017 含创造力/反刍边界、Blake 2025），为周成长净投入 `P` 建立客观恢复底线，并刷新 `verified_at: 2026-12-03`。
- **更新可执行架构前沿实证并按 SSOT 去重**：在 [[hermes-lifeos-executable-architecture]] 补充 Chroma Context Rot（2025-07，18 模型对比）、SuperLocalMemory 4.0（2026-08，v2 口径）与 AIOS（COLM 2025，Agent OS 软件分层而非内核级隔离）实证，精简与 [[hermes-lifeos-layer-boundary-contract]] 重复的逐层越界与术语细目，补建与 [[system-governance-operating-model]] 的关联边，刷新 `verified_at: 2026-12-03` 并将 `review_by` 顺延至 `2027-06-03`。
- **强化总览跨域认知带宽耦合与文件系统页笔误修复**：在 [[lifeos-overview]] 补入睡眠底线、心理脱离与持续财务担忧对 `E / T_c / P` 认知余量的跨域耦合说明并补挂 [[money-as-tool-and-investment-vs-consumption-framework]] 关联边（刷新 `verified_at: 2026-12-03`）；在 [[companyos-to-lifeos-filesystem-philosophy]] 修正繁体“标准的狀態转换”笔误、补充 Context Rot 检索卫生衔接并关联 [[hermes-lifeos-executable-architecture]]（仅刷新 `updated`）；同步更新 `_meta/topic-index.md`。

## [2026-12-03] improve | 补强 LifeOS 领域簇 4 篇核心运行模型的一手学术与控制论实证（P0）

- **补强系统治理控制论根基**：在 [[system-governance-operating-model]] 引入 Ashby 必要多样性定律（1956）、Conant & Ashby 良调节器定理（1970，区分原因控制与误差控制）、Donella Meadows 12 杠杆点（1999）及 SuperLocalMemory 4.0（2026-08，按 v2 口径：撤回 v1 写入开销数字、原位约 11.0 ms 受治理写入以“实现 ≠ 有效”负面结果），补建与 [[hermes-lifeos-layer-boundary-contract]] 及 [[hermes-wiki-lint-and-health-check-standards]] 的 `Relations`，并刷新 `verified_at: 2026-12-03` / `review_by: 2027-12-03`。
- **补齐行为金融学一手支柱**：在 [[money-as-tool-and-investment-vs-consumption-framework]] 补充财务稀缺与认知带宽实证及复现校准（Shah 2012、Mani 2013 平衡对照 Wicherts & Zand Scholten 2013、de Almeida 2024 元分析与 Szecsi 2025 注册报告）、花钱买时间实验（Whillans 2017 *PNAS* 及倒 U 边界）与心理账户自律/可替代性扭曲（Thaler 1999）；补挂 `lifeos` 标签并补建与 [[lifeos-overview]]、[[work-and-career-operating-model]] 的关联边。
- **更新 AI 时代职业人力资本与下班脱离边界**：在 [[work-and-career-operating-model]] 补充 2024–2026 AI 劳动力经济学实证（Brynjolfsson/Chandar/Chen 2026-08 ADP 描述性缺口、Chandar & Klein Teeselink 2026-11 41 国资历偏向 IV、Levy Yeyati 2026-10 学历折价与实践经验溢价、Dell'Acqua 2026 锯齿前沿、Brynjolfsson/Li/Raymond 2025 *QJE*、Acemoglu 2024/2025 宏观 TFP 上限及 Autor & Thompson 2025），并为投入上限 `E` 补入下班心理脱离实证（Sonnentag & Fritz 2007/2015、Wendsche & Lohmann-Haislah 2017 与 Blake 2025）。
- **泛化家庭教育学段并补齐自主支持与 AI 学习护栏实证**：在 [[family-education-operating-model]] 将核心目标由“小学阶段”泛化至全成长学段，补充 Vasquez 等（2016，*Educational Psychology Review*）父母自主支持元分析（双亲协同 > 单亲，标注相关性非因果）与 Bastani 等（2025，*PNAS*）高中数学 AI 学习拐杖 RCT（无护栏练习 +48% 但闭卷 -17% 且学生无感知，护栏版消除伤害但无净迁移增益），并补建与 [[ai-assistance-cognitive-substitution-and-skill-formation]] 的关联边；同步更新 `_meta/topic-index.md`。

## [2026-12-03] improve | 升级生产级 Agent 运行时、Harness、执行沙箱与有状态验证领域簇（P0+P1+P2）

- **P0 架构契约与前沿补强**：在 [[agentic-programming-system-engineering]] 将五参数运行时契约扩展为六参数，新增 `I_iso / S_gui` 指向 [[agent-execution-sandboxing-and-browser-isolation]] 并补建 `Relations`（仅刷新 `updated`）；在 [[agent-harness-search-regularization]] 补齐 RRSI Harvey LAB Table 1/2 定量对照、跨任务/跨模型迁移与 Token 口径核对、Anthropic Harness 半衰期重基线与 OpenAI 仓库级渐进披露约束并补建三条横向关联边；在 [[agent-execution-sandboxing-and-browser-isolation]] 扩展 V8 Isolates、Wasmtime Component Model 与 gVisor 2026-11 快速检查点恢复（`71 ms` / `939 ms` + `cuda-checkpoint`），补充网络层防 `HTTP_PROXY` 绕过、凭据注入后困惑副手风险、AgentShield/MIRAGE 隐蔽视觉注入及非 Sitemap 站点的生产浏览器防护，并补齐长页逐字 `章节路由:`。
- **P1 持久化运行时、OTel/切点回放与有状态基准演进**：在 [[agent-production-harness-and-cloud-runtime-boundaries]] 新增 Cloudflare Agents Fibers 显式检查点、DBOS 2026 热补丁与零资源挂起、71–98% 等待态计费与懒加载/热池延迟经济学，并将 Temporal 历史硬限与 IETF `draft-ietf-httpapi-idempotency-key-header-09` 纳入 `[!volatile]` 块（`review_by: 2027-03-03`）；在 [[agent-pre-deploy-regression-and-trace-debugging]] 补充 OTel 2026-11 `weaver registry live-check`、`execute_tool` 细化、`gen_ai.evaluation.result`、Chronicle 切点回放与 `Development` 状态 `[!volatile]` 块，补建与有状态验证及正则化页的关联边；在 [[stateful-agent-environments-and-grounded-verification]] 修正繁体“終态”笔误，补充 2026 跨域基准防作弊（SWE-bench Verified 退役、SWE-Bench Pro V2 锁网与洁净重评、OSWorld 2.0 / Terminal-Bench 4.1 / τ-bench 2.0）与 gVisor 快速重置，并补齐长页逐字 `章节路由:`。
- **P2 去重、目录同步与波次错峰**：精简 [[agent-development-lifecycle]] 中与子页重复的四条 Harness 要点为单点路由段落（保留原 `verified_at` / `review_by`）；同步 `_meta/topic-index.md` 对应摘要；对 5 篇完成外部一手复核的概念页刷新 `verified_at: 2026-12-03` 并将 `review_by` 错峰至 `2027-04-03`–`2027-04-17`，缓解 Wave A1 到期集中度。

## [2026-12-03] ingest | Agent 实现成本下降后的产品验证与取舍

- 将 Addy Osmani 的四类产品探索、分阶段验证及实验退出条件并入 [[ai-agent-human-outcome-design-principle]]；公开来源登记于 `sources`，不转载全文与配图。文章数字只作作者示例；同步主题目录，保留页面原有的核验日期与复核期限。
- 原文来源反查命中该页，章节路由、目录和公开边界通过检查。

## [2026-12-03] fix | 校正投资风控口径与上下文计费边界

- 区分计划止损与成交损失、超额对数增速与破产；国际债券按支出币种对冲，通胀卫星按拟用权重评估跟踪误差，区分相关性增强与变号。
- 区分跨工具载荷占用的上下文窗口与后续轮次可能享受的前缀缓存折扣。

## [2026-12-03] improve | 按单点事实源（SSOT）收敛三组跨页重复的量化基准与风控公式推导

- **收敛 Code Mode / PTC 与前缀缓存拐点五页重述簇**：将 CodeAct 多工具实证、Cloudflare 2,500+ 端点压缩读数与 Anthropic PTC 复杂研究任务降幅统一补齐至主对照页 [[agent-tool-and-interoperability-paradigms]]（同步补登对应 `sources`）；精简 [[hermes-agent-workflow-layering-and-adoption-order]]（仅保留分层职责与二次方累积成本损益不等式）、[[typed-ai-agent-boundaries]]（仅保留强类型桩、断网能力绑定与逐次 Tool Gate 契约）、[[ai-agent-tool-selection-architecture]]（仅保留四阶条件概率漏斗结构修正与三代控制流分界）及 [[ai-coding-assistant-context-budget-management]]（仅保留编码会话上下文预算隔离准则）中的重复实验数字。
- **收敛多智能体协作收益、错误放大与跨边界协议双页重叠**：将 Kim et al. (2026) 260 种配置规模说明与净效用账本不等式 $\Delta U_{\text{multi}}(k) > 0$ 归口至 [[agent-orchestration-production-tradeoffs]]；精简 [[subagent-orchestration-patterns]] 中重复展开的效用账本与 A2A / A2ABreak 协议字段细目，保持子代理生命周期分级、角色上下文交接与 Bernstein 并发不交条件主线聚焦。
- **收敛交易路由地图页重复的凯利与止损公式推导**：精简 [[tactical-trading-execution-decision-map]] 中重复展开的 Thorp (2006) 连续高斯扩散分数凯利推导、Kaminski & Lo (2014) 序列相关与制度切换代数条件及 Odean (1998) 账户比率明细，保留结论性门禁触发规则并分别指向 [[position-sizing-method]]、[[investment-risk-control-framework]]、[[leontraveller-trading-and-investment-system]] 与 [[winning-position-risk-management]] 单点事实源（全部受影响正式页仅刷新 `updated: 2026-12-03`，原样保留既有 `verified_at` 与 `review_by`）。

## [2026-12-03] fix | 修复日志模板破损、伪标签污染、章节路由尾注及跨页计数与导航链接

- **恢复 `log.md` 页头模板说明并清理伪标签污染（P1）**：修复 `log.md` 中段被 `2026-11-06` 记录劈裂的 `> Format:` 说明行与归档说明并归位至页头，还原 `## [2026-11-06] fix | Harden navigation compatibility...` 二级标题，同时移除 `log.md` 行内前导井号与 [[competitive-advantage-period-and-capital-allocation]] 正文 `Tutorial No. 9` 的井号以消除运行期 `metadata.tags` 数字/锚点污染。
- **对齐长页章节路由、跨页滞后计数与便携相对链接（P2）**：移除 [[ai-agent-human-outcome-design-principle]] 首屏 `章节路由：` 多余括号尾注以逐字匹配二级标题；将 [[tactical-trading-execution-decision-map]] 的“七张公司分析方法卡”同步为“八张”，更新 [[okf-for-hermes-wiki-governance-assessment]] 的正式页计数至 `141` 篇（以 `_meta/topic-index.md` 为动态唯一事实源）与 [[progressive-knowledge-system-growth]] 的目录/入口职责说明；将 [[hermes-knowledge-base-operating-flow]]、[[agent-shared-wiki-index]]、[[okf-for-hermes-wiki-governance-assessment]] 及 `_meta/wiki-health-check-runbook.md` 残留的导航 wikilinks 统一改为标准相对 Markdown 链接，并将 [[software-engineering-laws-decision-map]] 与日志中指向现存 `source-notice.txt` 的硬编码仓库 URL 改为仓库内相对路径（全部正式页保留既有 `verified_at` 与 `review_by` 不变）。

## [2026-12-02] improve | 为 5 篇单入边准孤岛活跃正式页补强相邻主卡横向关联边

- **清零活跃正式页单入边准孤岛（5 处横向语义边补齐）**：在不改动既有 `verified_at` / `review_by` 的前提下，分别为 [[hermes-ai-workflow-formalization-principles]] 补充 `related: [[dijkstra-ewd667-vs-ai-programming-article]]`（对齐双来源形式化对照）、为 [[production-ai-agent-evaluation-framework]] 补充 `related: [[fixed-budget-optimizer-selection-aca-case]]`（回接固定预算参数与有效样本核验案例）、为 [[hermes-python-engineering-capability-checklist]] 补充 `related: [[software-engineering-laws-scale]]`（衔接自由线程 GIL 串行瓶颈与 Amdahl / Gustafson 加速法则）、为 [[subagent-orchestration-patterns]] 补充 `related: [[software-engineering-laws-teams]]`（衔接多智能体协调成本与 Brooks / Conway / Ringelmann 团队规模法则）、为 [[hermes-layer-routing-decision-checklist]] 补充 `related: [[hermes-layer-routing-sample-cases]]`（回接五维层间路由典型校准样例）。至此，全库 `139` 篇非 `closed` 活跃正式页在 `## Relations` 中均具备至少 `2` 条独立入站语义边。

## [2026-12-02] fix | 补齐 5 篇正式页正文一手外链溯源并归一 6 篇正式页重复 arXiv 来源条目

- **补齐正文一手外链至 `sources`（消除反查盲区）**：为 [[ai-code-review-governance-and-convergence]]（补入 `https://claude.dev/blog/solving-code-review-at-anthropic/`）、[[fixed-budget-optimizer-selection-aca-case]]（补入仓库根 `https://github.com/JQSakaJoo/Population-optimization-algorithms-MQL5`）、[[hermes-ai-workflow-formalization-principles]]（以 `%2C` 百分号编码转义 URL 路径内嵌逗号补入 `plan-mode-is-dead.html`，避免行内列表切裂）、[[llm-context-engineering-layer]]（补入 `https://doi.org/10.1038/s44482-026-00048-0`）及 [[llm-engineering-knowledge-map]]（补入 `https://github.com/calmrocks/ai-engineer-notebooks`）登记正文已引用的一手外部链接，使 `wiki_reverse_lookup` 可精确反查到对应宿主页。
- **清理单页重复并列的同源 arXiv `abs` 与 `html` 双条目（6 篇共 8 组）**：在不改动正文深链与既有 `verified_at` / `review_by` 的前提下，将 [[agent-experience-consolidation-loops]]（`2602.16313`、`2410.10813`、`2606.24322` 三组）、[[agent-knowledge-evolution-and-meta-skills]]（`2604.27707`）、[[agent-skill-governance-and-reversible-state]]（`2602.16313`）、[[ai-agent-document-fidelity-risk]]（`2604.15597`）、[[multiagent-systemic-failure-modes]]（`2503.13657`）与 [[stateful-agent-environments-and-grounded-verification]]（`2406.12045`）的页面级 `sources` 统一收敛为单一规范 `https://arxiv.org/abs/<id>` 条目。

## [2026-12-02] improve | 深化个人长期资产配置、多资产组合构建与风控微观结构边界（P0+P1+P2）

- **新建多资产组合构建专题页 [[portfolio-construction-and-multi-asset-diversification]]**：系统沉淀跨国分散与股债汇率对冲不对称性（Campbell, Serfaty-de Medeiros & Viceira 2010、Perold & Schulman 1988、Vanguard 2018 & 2025-11、LGT 2026-09：外债默认对冲降波 36%–55%，外股对冲取决于本币避险/顺周期属性）、通胀制度切换下替代分散工具的胜率与常态机会成本对照（Neville et al. 2021、AQR Q3 2026、Vanguard 2026-05、Harvey 2025-10：TIPS/黄金/商品/趋势跟踪及 2.5%–3.1% 跟踪误差代价），以及因子投资出版后衰减与拥挤踩踏陷阱（McLean & Pontiff 2016 的 26%/58% 衰减、Alpha Architect 2026-11、MSCI 2026-08、RAFI 实际回撤与 200 bps 行为损耗），配齐首屏 `章节路由：` 与 `verified_at: 2026-12-02`。
- **修复 8 卡路由漂移并升级 [[ordinary-investor-investment-system]]**：将过时的“七张公司分析方法卡”同步为八卡并接入 [[corporate-governance-and-agency-risk]]（正文与 `## Relations`）；补入 Morningstar *Mind the Gap US 2026*（`-1.2 pp` 行为差距、ETF `-1.6 pp` 悖论、波动率五分位及机械定投边界）、SPIVA Mid-Year 2026 & Persistence YE 2025（美/欧/亚太跑输率及 `0.00%` 5 年连续前四分位持续性）与 Bessembinder (2018/2023/2026) 个股收益极度右偏实证基线，同步更新 `verified_at: 2026-12-02` 与 `review_by: 2027-12-02`。
- **收口风控数学与微观结构边界至 [[investment-risk-control-framework]]**：补入无杠杆方差拖累（$g \approx \mu - \frac{1}{2}\sigma^2$）与分数凯利估计误差 20:2:1 收缩边界（Thorp 2006、MacLean-Thorp-Ziemba 2010）、Grossman & Zhou (1993) / Cont & Tankov (2009) / Colaneri et al. (2024) 跳空穿底现金锁（Cash-Lock）风险，以及涨跌停流动性锁死与 A 股 T+1 非对称隔夜负收益对 `1R` 止损与 `G_max` 的约束（Chen et al. 2024、Bongaerts et al. 2024、Bao Qi 2023、Zhang et al. 2023 磁吸分歧、Qiao & Dam 2020、An et al. 2022），增配首屏 `章节路由：` 并保留原页面级 `verified_at` 边界（新段落标注 `2026-12-02` 局部核对）。
- **关联页与目录同步**：更新 [[household-fund-layering-model]]（中期目标桶国际债汇率对冲接口）、[[leontraveller-vs-ordinary-investor-investment-system]]（通胀期趋势微笑凸性实证）、[[combining-two-investment-frameworks]]（跳空/跌停穿损禁转核心仓条款）、`_meta/topic-index.md`（正式页计数更新为 `141`）及 `index.md` 投资任务入口。

## [2026-12-02] improve | 深化公司基本面分析体系：新增公司治理排雷卡并升级 CAP/资本配置、动态违约与错报诊断边界

- **新建第 8 张公司分析方法卡 [[corporate-governance-and-agency-risk]]**：覆盖控股股东两权分离（Wedge > 15%）与掏空通道（Johnson et al. 2000、Claessens et al. 2002、Jiang et al. 2010 `ORECTA`）、股权质押跨市场方向分化（Dou et al. 2019 *RFS*、AEA 2022、CMDF 2026 vs 美国强治理反例 Chen & Hu 2024）、高管薪酬指标博弈（Curtis et al. 2021、Almeida et al. 2016 削减研发凑 EPS 回购、Edmans et al. 2022 归属窗口反转）以及审计红旗（Huang & Scholz 2012 审计师主动辞任、Donelson et al. 2017 公司层面内控重大缺陷、JFAR 2025 延迟披露与 2026 CAM 跨年持续性）。
- **深度升级 [[competitive-advantage-period-and-capital-allocation]]**：补入 Mauboussin & Callahan（2023/2024/2025/2026）9 大板块由 5 年 ROIC 相关性推得的年衰减率 $f$ 与 Holland 终值衰减公式、1990–2022 年 3 年 ROIC 五分位转移矩阵与 TSR 映射、股票回购黄金法则与 EPS 增厚陷阱充要条件（$V < P < E/[r(1-T)]$）、Rappaport & Sirower 并购 SVAR 现金 vs 固定股数换股公式及 Sirower & Weirens (2022) / KPMG (2025) 并购实证基准率，并配置首屏 `章节路由：`。
- **补强 [[balance-sheet-solvency-and-distress-risk]] 与 [[earnings-quality-and-cash-conversion]]**：前者新增 Shumway (2001) 动态 Hazard Model、Bharath & Shumway (2008) Naive DD 公式与 Campbell et al. (2008) 困境风险之谜（及 2026 中国 A 股复现），并配置首屏 `章节路由：`；后者在坚守“不做自动舞弊打分”前提下增补 Beneish (1999/2013) M-Score 与 Dechow et al. (2011) F-Score 的诊断分项边界、Type I/II 术语反转提示与 Beneish & Vorst (2022) 极低基率高误报警告（`168:1–324:1`）。
- **路由与风控闭环同步**：更新 [[company-analysis-decision-map]]（四步尽调纳入治理闸门、补齐 `verified_at: 2026-12-02`）、[[investment-risk-control-framework]]（明确治理与审计红旗触发复核，确认触及事前治理底线才执行核心仓个股 Thesis Stop，保留原 `verified_at` 边界）及 `_meta/topic-index.md`（正式页计数更新为 `140`）。

## [2026-12-02] improve | 完成剩余 P2 与 P3 共 19 篇长页补齐，实现全库超 15 KB 正式页 100% 首屏章节路由覆盖

- **按 [[hermes-wiki-page-writing-standards]] 合并补齐 P2（8 篇常驻伴随页）与 P3（11 篇领域存量页）首屏 `章节路由：`**：针对 [[wiki-cross-source-evidence-navigation-benchmark]] 盘点中剩余的 8 篇 `Top-6` 非黄金伴随长页——[[agent-development-lifecycle]]（`L25`）、[[llm-context-engineering-layer]]（`L37`）、[[hermes-skill-refactoring-methodology]]（`L24`）、[[how-i-should-use-hermes-for-ai-coding-with-typed-boundaries]]（`L48`）、[[growth-reinvestment-and-return-on-capital]]（`L38`）、[[agent-production-harness-and-cloud-runtime-boundaries]]（`L59`）、[[multiagent-systemic-failure-modes]]（`L37`）、[[hermes-retrieval-priority-and-answer-path]]（`L24`）——以及 11 篇零触达领域长页——[[agent-closed-loop-learning-from-corrections-to-rules]]（`L26`）、[[ai-coding-agent-workflow-types]]（`L38`）、[[loop-engineering-hermes-agent-workflow]]（`L32`）、[[ai-assistance-cognitive-substitution-and-skill-formation]]（`L45`）、[[repository-level-code-intelligence-layer]]（`L24`）、[[public-info-monitoring-automation-methodology]]（`L32`）、[[leontraveller-trading-and-investment-system]]（`L33`）、[[human-machine-scientific-discovery-verification-scarcity]]（`L26`）、[[software-engineering-laws-decision-map]]（`L20`）、[[software-engineering-laws-decisions]]（`L20`）与 [[software-engineering-laws-architecture]]（`L20`）——在 `## Summary` 末尾增补按正文实际顺序排列的二级标题 `章节路由：` 行（全部落于 `L20–L59`，均处于前 `60` 行渐进读取首屏窗口内）。
- **全库超 15 KB 正式页 100% 首屏显式路由收官与元数据不变量保护**：至此，全库 `57` 篇超 `15,360 B` 可检索正式页（连同基准页自身共 `58` 篇超 `15 KB` 正式页）已达到 **`100%`（`57 / 57`）** 首屏显式路由覆盖，首屏可见章节名；跳读所需的标题行号定位仍计费；本批 19 篇正式页仅刷新 `updated: 2026-12-02`，原样保留各自既有 `verified_at`、`review_by` 与全部正文断言不变。

## [2026-12-02] improve | 为第二批 14 篇评测集单题黄金长页补齐首屏章节路由

- **按 [[hermes-wiki-page-writing-standards]] 补齐 P1 批次 14 篇核心黄金长页首屏 `章节路由：`**：针对 [[wiki-cross-source-evidence-navigation-benchmark]] `Q1–Q8` 与 `H1–H4` 共 12 题中剩余未配显式目录路由的全部 14 篇超 `15 KB` 黄金正式页——[[deterministic-analytics-llm-reasoning-boundary]]（`L48`）、[[agent-skill-provider-governance-boundary]]（`L32`）、[[hermes-vs-google-sre-agentic-incident-response]]（`L50`）、[[hermes-knowledge-freshness-and-claim-evidence]]（`L22`）、[[google-sre-gemini-cli-incident-response]]（`L53`）、[[hermes-python-engineering-capability-checklist]]（`L53`）、[[ai-code-review-governance-and-convergence]]（`L50`）、[[document-parsing-structural-fidelity]]（`L24`）、[[companyos-to-lifeos-filesystem-philosophy]]（`L22`）、[[agent-evaluation-rubric-calibration]]（`L24`）、[[hermes-lifeos-executable-architecture]]（`L22`）、[[agent-research-evidence-gate]]（`L26`）、[[ordinary-investor-investment-system]]（`L30`）与 [[hermes-lifeos-layer-boundary-contract]]（`L24`）——在 `## Summary` 末尾增补按正文实际顺序排列的二级标题 `章节路由：` 行（全部落于前 `60` 行渐进读取首屏窗口内）。
- **黄金长页 100% 首屏路由覆盖与元数据不变量保护**：全库 `57` 篇超 `15,360 B` 可检索正式页的首屏显式路由覆盖率由 `24 / 57`（`42.1%`）提升至 `38 / 57`（`66.7%`），12 道评测题所绑定的全部超 `15 KB` 黄金正式页已 100% 具备首屏显式路由（可从首屏识别章节名，不据此扣除跳读定位开销）；14 篇正式页仅刷新 `updated: 2026-12-02`，原样保留各自既有 `verified_at`、`review_by` 与全部正文断言不变。

## [2026-12-02] improve | 为第一批 9 篇跨题高频评测枢纽长页补齐首屏章节路由

- **按 [[hermes-wiki-page-writing-standards]] 补齐 P0 批次 9 篇高频枢纽长页首屏 `章节路由：`**：针对 [[wiki-cross-source-evidence-navigation-benchmark]] `Q1–Q8` 与 `H1–H4` 共 12 题三策略 `Top-6` 候选池中跨题反复触达且尚缺显式目录路由的 9 篇超 `15 KB` 正式页——[[hermes-ai-workflow-formalization-principles]]（`L26`）、[[agent-context-engineering]]（`L50`）、[[agent-pre-deploy-regression-and-trace-debugging]]（`L47`）、[[agent-context-history-state-and-bounded-processing]]（`L42`）、[[ai-coding-assistant-context-budget-management]]（`L21`）、[[ai-agent-tool-selection-architecture]]（`L40`）、[[agent-orchestration-production-tradeoffs]]（`L37`）、[[agent-autonomy-ladder-for-hermes-workflows]]（`L37`）与 [[agent-skill-governance-and-reversible-state]]（`L33`）——在 `## Summary` 末尾增补按正文实际顺序排列的二级标题 `章节路由：` 行（全部落于前 `60` 行渐进读取首屏窗口内）。
- **覆盖率与元数据不变量保护**：全库 `57` 篇超 `15,360 B` 可检索正式页的首屏显式路由覆盖率由 `15 / 57`（`26.3%`）提升至 `24 / 57`（`42.1%`），使首屏包含章节名；实际返回字节按 §7 的定位与跳读规程复算；9 篇正式页仅刷新 `updated: 2026-12-02`，原样保留各自既有 `verified_at`、`review_by` 与全部正文断言不变。

## [2026-12-02] improve | 增补 H1–H4 跨源开发回归题、受控双入边消融预演与 12 题 Top-6 渐进读取离线校准

- **新增 4 道跨源开发回归题（`H1–H4`）与章节级锚点映射（[[wiki-cross-source-evidence-navigation-benchmark]] §7）**：选取 `Q1–Q8` 未覆盖的四个独立知识域——无状态 MCP 鉴权与多源技能治理（[[mcp-stateless-architecture-and-authorization-boundaries]] ↔ [[agent-skill-provider-governance-boundary]]，联动 [[agent-security-architecture-and-prompt-injection-defense]]、[[agent-tool-and-interoperability-paradigms]]、[[hermes-agent-workflow-layering-and-adoption-order]]）、生产事故响应与遥测轨迹排障（[[google-sre-gemini-cli-incident-response]] ↔ [[agent-pre-deploy-regression-and-trace-debugging]]，联动 [[hermes-vs-google-sre-agentic-incident-response]]、[[agent-autonomy-ladder-for-hermes-workflows]]）、LifeOS 保护域契约与本地优先同步（[[hermes-lifeos-executable-architecture]] ↔ [[local-first-sync-confirmed-mirror-outbox-conflict-policy]]，联动 [[hermes-lifeos-layer-boundary-contract]]、[[companyos-to-lifeos-filesystem-philosophy]]，静态一跳重合度 `0.000` 跨孤岛）及跨准则现金流估值与交易风控门禁（[[free-cash-flow-and-valuation-basis]] ↔ [[pre-trade-risk-checklist]]，联动 [[earnings-quality-and-cash-conversion]]、[[investment-risk-control-framework]]、[[ordinary-investor-investment-system]]），共绑定与 `Q1–Q8` 零交集的 `18` 篇黄金正式页（`15/18` 超 `15 KB`）与 `8` 篇黄金 `raw/` 原始源，并补充双轨证据映射与端到端实验用自然语言问句。
- **可复算的 12 题开发集消融（§5、§7）**：H1、H2 的漏召参与受控入边规则选型，H1–H4 不再作为独立留出集。`_meta/scripts/wiki_navigation_ablation.py` 固定问句来源、输出输入指纹与逐题排名。自然语言开发题上，受控入边由 Top-4 放宽至 Top-6 时正式页平均召回从 `0.606` 升至 `0.786`；Top-6 全读与渐进的每题平均返回分别为 `99,030 B` 和 `57,394 B`。渐进臂只按可见标题选段，并计入定位返回；这些字节数不证明章节覆盖或回答质量。
- **历史锁定指纹与状态边界保护**：同步更新 `_meta/topic-index.md` 摘要及 [[wiki-cross-source-evidence-navigation-benchmark]] 的 `sources` 与 `## Relations`（触达正式页仅刷新 `updated: 2026-12-02`，保持 `verified_at: 2026-11-06` 与 `review_by: 2027-03-02` 不变）；100% 原样保留第 2–4 节 `Q1–Q8` 原表与 `2026-11-26` 拓扑快照指纹、第 5–6 节 `2026-11-06` / `2026-11-09` 历史基线及 `_meta/retrieval-benchmark*.json`，真实多轮自由检索端到端问答仍为 `NOT_RUN`。

## [2026-12-01] fix | 补齐原文分发依据，校正风控分母、消歧实验及来源反查

- 移除 Anthropic《The AI-Native SDLC Playbook》和 Towards Data Science《Designing a Persistent Knowledge Layer That Refuses to Guess》的正文快照，因缺少适用于这两篇正文的公开再发布依据。正式页保留书目信息并改引出版方原文。软件工程法则的 56 份快照保留，归档随附[作者许可、提取范围和比对结果](raw/articles/laws-of-software-engineering/source-notice.txt)。
- [[wiki-ingestion-workflow]] 校正实体消歧实验的条件：原系统已加载既有 Wiki 并执行别名匹配，仍从 21 份文档提取出 149 个概念对象，人工图谱有 19 个。架构页与相关治理表同步修正归因。
- [[position-sizing-method]]、[[position-scaling-method]] 与交易决策地图统一按隔离进攻仓当前净值核算风险预算。[[mcp-stateless-architecture-and-authorization-boundaries]] 登记正文使用的版本探测与缓存规范，使两个 URL 均能反查到本页。
- 写作清单、编译流程、Inbox 与模板统一按 Schema 区分必填字段、可选的 `description` 和按需使用的 `## Relations`。
- 验证覆盖 91 项测试、结构健康、目录、标签、别名、公开内容与差异格式。两份退役快照的出版方原文分别反查到 3 篇与 4 篇正式页；原有 raw 文件中继续保留的 187 项哈希一致。交易地图的公开内容候选经上下文复核，所涉文字是通用情境问题。

## [2026-12-01] governance | 收口实体目录非镜像边界、修复长页首屏 Summary 顺序与章节路由，并补齐近期会计新规局部复核锚点

- **收口 `entities/` 纯公网产品文档非镜像边界与任务首页锚点**：在 `SCHEMA.md`、[[wiki-ingestion-workflow]]、[[hermes-wiki-page-writing-standards]]、[[hermes-knowledge-architecture]] 与 [[hermes-knowledge-base-operating-flow]] 统一对齐 `_meta/topic-index.md` 的准入边界（公网可直接查核的产品、框架与 CLI 文档直接核对官方源，不在库内重复新建或维护镜像）；将 `index.md` 底部误导性的 `[产品与工具]` 导航改为明确的实体边界说明链接；并在 [[claude-code-practical-workflow-tips]] 与 [[codex-agent-workflow-layering]] 将 `## Summary` 前置至标题正下方，声明局部 `[!volatile]` 块仅作工作流机制取证快照而非完整命令手册镜像。
- **修复入库规范页首屏顺序并为超 15 KB 核心大页补齐 `章节路由：`**：将 [[wiki-ingestion-workflow]] 中抢占首屏的 `## Goal` 移至 `## Summary` 之后以消除自指违背，并为近期大修超 `15 KB` 的 [[agent-tool-and-interoperability-paradigms]]、[[mcp-stateless-architecture-and-authorization-boundaries]]、[[agentic-graphrag-pattern-selection]]、[[agent-security-architecture-and-prompt-injection-defense]]、[[earnings-quality-and-cash-conversion]] 与 [[free-cash-flow-and-valuation-basis]] 补齐与正文二级标题严格一致的 `章节路由：` 行。
- **补齐近期生效会计新规局部复核窗口并澄清低波动日期规则**：在保持主体方法 `volatility: low` 与页面级 `verified_at` 不变的前提下，为 [[earnings-quality-and-cash-conversion]]（FASB ASU 2024-03 / 2025-01 `2026-12-15` 后生效）与 [[free-cash-flow-and-valuation-basis]]（IFRS 18 / IAS 7 `2027-01-01` 生效）增设 `review_by: 2027-03-31` 的局部 `[!volatile]` 财报季复核锚点，并在 [[hermes-wiki-page-writing-standards]] 明确纯原典方法论不强制按年龄加日期与已排期低波动页不无故删日期的共存边界。

## [2026-12-01] fix | 同步跨页评测一跳基线数值、OpenRisk 严格不等式边界与八类结构回归探针计数

- **跨页引用一跳拓扑基线数值对齐（[[hermes-retrieval-priority-and-answer-path]]、[[agentic-graphrag-pattern-selection]]）**：对照主维护页 [[wiki-cross-source-evidence-navigation-benchmark]] 第 3 节 `2026-11-26` 实测快照，将两篇概念页括号引述的 Q1/Q3/Q5/Q6 枢纽侧一跳范围从旧值（`26–32` 页、`252.9–306.1 KiB`、`0.14–0.16`）同步为 `26–36` 页、`371.9–624.9 KiB`、黄金正式页精确率 `0.11–0.16`。
- **风控在途总敞口严格不等式契约对齐（[[pre-trade-risk-checklist]]、[[position-sizing-method]]、[[position-scaling-method]]）**：对照单一事实源 [[investment-risk-control-framework]] 参数契约表（`GrossExposure <= G_max`、`ClusterRisk <= R_cluster`、`OpenRisk < R_open`、`DD < D_max`），消除下游核对清单与仓位/分批页将 `R_open` 与 `<=` 上限混写为“未突破 `R_open`”的边界点冲突。
- **部署前结构回归探针数量跨页对齐（[[production-ai-agent-evaluation-framework]]、[[agent-development-lifecycle]]、[[agent-failure-closed-loop-evaluation]]）**：对齐子页 [[agent-pre-deploy-regression-and-trace-debugging]] 纳入“部分成功与 HTTP 200 静默截断探针”后的八类回归矩阵，消除父页及关联页残留的“七类探针 / 七项清单”滞后表述（仅刷新触达页 `updated: 2026-12-01`，保持既有 `verified_at` 与 `review_by` 不变）。

## [2026-12-01] fix | 勘误 IAS 7.34A 现金流条款、CVE-2026-61459 仓库归属、MCP 授权 iss 条件语义与 OKF v0.3 日期口径

- **会计准则条款号精准归位（[[free-cash-flow-and-valuation-basis]]）**：对照页面已列来源 [IAS 7 汇编版](https://www.ifrs.org/content/dam/ifrs/publications/html-standards/english/2026/issued/ias7.html)（IFRS 18 修订后第 33A、34A 段；[KPMG 解读](https://kpmg.com/us/en/articles/2026/ifrs-18-changes-statement-cash-flows.html)只核对分类结果，不含条款号），在 §2.1 跨准则对照表区分股利支付一律计入 CFF（`IAS 7.33A`）与一般非特定主业企业支付利息计入 CFF（`IAS 7.34A`），并将“收到的利息与股利强制计入 CFI（特定主业除外）”的引用法条由误写的 `IAS 7.33A` 更正为 `IAS 7.34A`。
- **安全公告发行包生态勘误（[[hermes-vs-google-sre-agentic-incident-response]]）**：对照 [GHSA-wmg3-h8mf-wgvr](https://github.com/advisories/GHSA-wmg3-h8mf-wgvr) 源码提交与 [JLS Technology 修复传播研究（2026-10）](https://jlstech.com/mcp-remediation-propagation-2026/)，将 `CVE-2026-61459` 从“独立 Python/pip 包”更正为与 `CVE-2025-66404` 同源的 TypeScript/npm 仓库 `Flux159/mcp-server-kubernetes`（`< 3.9.0`；系早期 GHSA 元数据误标 `pip`，已由 `github/advisory-database#10247` 修正回 `npm`），同步补齐 `sources` Provenance 并勘误下方 `2026-11-27` 历史日志括号简述。
- **协议规范条件化语义对齐（[[mcp-stateless-architecture-and-authorization-boundaries]]）**：对照 [MCP 2026-07-28 官方授权规范](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)，明确该版中授权服务器返回 RFC 9207 `iss` 为 `SHOULD`（仅当元数据声明支持或响应实际携带 `iss` 时客户端必须严格比对，均缺省时 `Proceed` 放行），并注明已弃用的 `RFC 7591` DCR 仍以 `MAY` 级别保留向后兼容。
- **规范定版日与当前目录计数对齐（[[okf-for-hermes-wiki-governance-assessment]]）**：区分 [OKF v0.3 规范指南](https://okf.md/spec/) 定版迁仓日（`2026-11-18`）与 [Google Cloud 官方博客发布日](https://cloud.google.com/blog/products/data-analytics/introducing-okf-v0-3)（`2026-11-19`），并将 `_meta/catalog.json` 覆盖正式页计数同步至截至 `2026-12-01` 的 `139` 篇（仅刷新触达页 `updated: 2026-12-01`，保持既有 `verified_at` 与 `review_by` 不变）。

## [2026-12-01] governance | 退役 Nimbus 文档框架实体页并对 68 篇正式页执行波动率重定级与周度错峰排期

- **退役纯公网产品文档镜像（`entities/nimbus-docs.md`）**：参照 `2026-11-27` Flutter 实体退役边界，停止在库内维护可直接查核 [Nimbus 官方文档](https://nimbus-docs.com/index.md)与 [cloudflare/nimbus 仓库](https://github.com/cloudflare/nimbus)的高频变动框架镜像，删除 `entities/nimbus-docs.md`（原文可从 Git 历史恢复），同步清理 [[agentic-content-pipeline-design-patterns]]、[[agent-shared-wiki-index]]、`_meta/topic-index.md`（正式页由 `140` 减至 `139`，`raw/` 不变）及历史日志内联链接。
- **古典数理与系统原典方法页重定级（12 篇，`medium → low`）**：在核实无快速变动厂商产品/CLI/API 依赖后，将 [[repeated-measures-statistical-power-for-ai-evaluation]]、[[public-info-monitoring-automation-methodology]]、[[local-first-sync-confirmed-mirror-outbox-conflict-policy]]、[[chat-to-agent-session-routing]]、[[constrained-toolbox-evaluator-loop]]、[[first-edit-economy-for-coding-agents]]（`review_by: 2027-10-24`）与 [[llm-summary-identification-step]]、[[human-machine-scientific-discovery-verification-scarcity]]、[[hermes-lifeos-layer-boundary-contract]]、[[hermes-memory-skills-wiki-boundaries]]、[[system-governance-operating-model]]、[[llm-engineering-knowledge-map]]（`review_by: 2027-10-31`）重定级为 `volatility: low` 并按年审窗口分两批排期。
- **同日到期洪峰按主题簇前移错峰（56 篇调整 + 8 篇留守，消除 `2027-03-02` 76 页悬崖）**：严守 `SCHEMA.md`“排期编辑不得虚延未核验期限”原则，保持全部触达页既有 `verified_at` 与局部 `[!volatile]` 块到期日不变（近期临期的 4 篇页面保持原核验日），将 56 篇 `medium` 页按外部证据演进速度由快到慢前移拆分为 `2027-01-17` 至 `2027-02-28` 连续 7 个周日主题簇（每批 `8` 篇），余下 `8` 篇内部 Wiki 治理规范页原位留守 `2027-03-02`，使全库单日到期峰值降至 `8` 篇、120 天状态投影 `review_cliffs` 归零。

## [2026-12-01] improve | 清理活跃页面对关闭记录的冗余弱关联边并为五大超长核心枢纽补齐首屏章节路由

- **收口关闭页关系边并保持评测基线与非孤立不变量**：移除 [[agent-shared-wiki-index]] 对已替代旧计划 [[hermes-wiki-knowledge-freshness-improvement-plan]] 的无正文冗余 `related` 边，以及 [[agent-skill-governance-and-reversible-state]] 对历史评估记录 [[hermes-agent-experience-consolidation-capability-assessment]] 的无正文冗余 `related` 边；将方法主维护页 [[agent-experience-consolidation-loops]] 对该历史评估页的关系由平面 `related` 明确为 `supersedes`（保留正文可点击历史评估入口与目标页正式入边）；[[wiki-cross-source-evidence-navigation-benchmark]] 因第 2、4、7 节锁定的 Q2 替代链测试样例显式引用 [[hermes-wiki-knowledge-freshness-improvement-plan]]，按正文与关系块对齐门禁原样保留。
- **补齐五大超 15 KB 核心枢纽首屏章节路由并收口尾注小节**：按 [[hermes-wiki-page-writing-standards]] 为 [[agent-self-validation-loops]]、[[subagent-orchestration-patterns]]、[[typed-ai-agent-boundaries]]、[[production-ai-agent-evaluation-framework]] 与 [[agent-experience-consolidation-loops]] 在 `## Summary` 末尾补齐与正文二级标题逐字对齐的 `章节路由：` 行（全部落于前 `50` 行内），并将 [[production-ai-agent-evaluation-framework]] 末尾残留的单条 `## Related` 说明并入 `### Relationship to existing concepts`（仅刷新触达页 `updated: 2026-12-01`，保持既有 `verified_at` 与 `review_by` 不变）。

## [2026-12-01] improve | 精简主题目录 140 篇正式页摘要以恢复人类 30 秒扫读体验

- `_meta/topic-index.md`：按页头摘要约定，在 100% 保留全部 `140` 篇正式页链接、分类锚点（`entities` / `concepts` / `operations` / `comparisons` / `queries`）与关键边界声明（`已关闭记录`、`仍为 NOT_RUN`、`1952 原论文全文待补核`、`不保存个人状态` 等）前提下，将条目摘要统一收拢至 `36–81` 字（中位 `51` 字、均值 `51.9` 字），移除目录层的论文作者/arXiv 编号堆叠与冗长从句，同时保留证据口径限定（`RRSI 数值只限其评测条件`、`来源人工修正口径待核实`、`仅依据固定 GitHub 提交`、`不把体积比或效用示意式作为自动退役授权`）（总体积由 `53,970 B` 降至 `34,688 B`，净减 `35.7%`），不改动任何正式页正文或 `verified_at`。

## [2026-12-01] improve | 将超 15 KB 长页首屏契约从行数预算收敛为“Summary 前置 + 章节路由”原则

- [[hermes-wiki-page-writing-standards]]：删去首屏行数算术（文件前 `60` 行、正文前 `30` 行、frontmatter `25` 行、续读 `30` 行等），只保留 `15 KB` 触发条件与写作原则——`## Summary` 先给结论与关键阈值、再给适用前提与边界及入口，末尾 `章节路由：` 与正文二级标题一致，多行 `sources` 不为缩短开头而合并或删减；固定行数缺少实测依据，且与常见的字节预算或较大行区间读法不符。`## Relations` 段改为允许/禁止清单（规则不变），检查清单同步收敛；页面体积低于改动前（仅刷新 `updated`，`verified_at` 不变）。
- [[agent-shared-wiki-index]]：读取规程改为“先读开头定向（行区间或字节预算均可，frontmatter 较长时读到 Summary 结束）→ 无路由时按标题行号定位 → 定段跳读”，并说明 `_meta/catalog.json` 只含生命周期与时效字段、不含 `sources`。
- `_meta/topic-index.md` 页头新增摘要约定：一两句可扫读，证据限定语不得为压缩字数删除（取代原拟写入写作规范的 40–80 字建议）；`_meta/page-template.md` 的 `## Summary` 提示同步。
- [[managed-agents-knowledge-wiki-vs-governed-markdown-wiki]] 本库侧描述改为“Summary 前置与章节路由、未照搬上游行数上限”；[[wiki-cross-source-evidence-navigation-benchmark]] 的 `wiki_light_progressive` 臂注明本臂自行固定读前 `60` 行，保持评测协议可复现（两页仅刷新 `updated`）。

## [2026-12-01] fix | 统一 6 处跨页外链来源前缀并校准公开边界基线计数

- 统一 6 个跨页重复外链的 `sources` 前缀以消除精确来源反查盲区：[[agent-tool-and-interoperability-paradigms]] 补齐 `docs:https://agentskills.io/specification`，[[agent-architecture-primary-paper-map]] 补齐 `docs:https://arxiv.org/abs/2504.13171`；[[agent-failure-closed-loop-evaluation]]、[[subagent-orchestration-patterns]] 与 [[ai-task-delegation-patterns-from-local-cloud-hybrid-llms]] 将 `arxiv:2503.13657`、`s42256-026-01268-y`、`arxiv:2512.08296` 与 `arxiv:2605.26128` 统一为裸 `https://`（仅刷新 `updated: 2026-12-01`，保持既有 `verified_at` 与 `review_by` 不变）。
- 校准 [[wiki-health-check-runbook]] 中 `Baseline candidate adjudication (2026-11-19)` 段落的笔误计数（`15` 处 / `13` 文件 → `16` 处 / `14` 文件），与下方 16 行明细表及实时扫描 `candidate_count=16` 对齐。

## [2026-12-01] ingest | 区分人机判断中的证据重叠与信任权重

- [[ai-agent-human-outcome-design-principle]] 新增信任校准小节：按可核查的增量证据评估第二意见，并关联 [[multiagent-systemic-failure-modes]]。对照 Kong 等预印本 v1 表 2，保留 ChatBench 模拟规则的全样本口径与模型差异（GPT-4o +2.6、Llama-3.1-8b −1.4 个百分点），不外推通用收益；同步主题目录与机器可读目录。

## [2026-12-01] improve | 启用正式页别名审计和按需状态投影

- `wiki_maintain.py --check`、暂存快照门禁和 CI 均启用正式页别名审计（`wiki_alias_audit.py`）：P1 阻断、P2 仅提醒，逐条检查码与级别写入 [[wiki-health-check-runbook]]；标签遮蔽判定复用 `wiki_health_check.declared_tags()`，并修正其在 `## Tag Taxonomy` 为末节时匹配为空的问题。`--status-view --as-of YYYY-MM-DD`（`wiki_status_projection.py`）独立报告冲突边、关闭页承接、集中到期和正文缺口候选，不写入汇总文件。同步补充离线测试。
- 链接解析统一为 `wiki_health_check.WikilinkResolver`：替换健康检查的 `resolve_wikilink` / `resolve_wikilink_path`、`wiki_reverse_lookup.resolve_target` 内部候选生成与新增的 `FormalRelationTargets`，按调用方选择路径全集（全部现存文件 / 正式页 / 全部 Markdown）与歧义策略；显式 `./`、`../` 仅相对当前页解析。全库 4774 条 wikilink 与 1232 个 Relations 目标逐条对比新旧解析零差异，健康检查、别名审计、状态投影与反查输出与改动前一致；规则写入 [[wiki-health-check-runbook]]。
- [[hermes-wiki-lint-and-health-check-standards]]：更新 `updated: 2026-12-01`（保持 `verified_at: 2026-11-02` 不变），`sources` 登记两个新脚本；别名四项判据由“目标级别”改为现行级别（含与其他正式页词干碰撞），并消除逗号切裂提示与纯 ASCII `lowercase-kebab-case` 约束的矛盾、在单源短路中补入切裂残片。

## [2026-09-20] governance | Public knowledge boundary remediation
- Applied the public boundary to formal pages, raw sources, `_meta`, operations, scripts and repository logs before content is admitted.
- Removed personal instance-state dashboards, private session/task artifacts and local-only provenance pointers; generalized mixed pages without promoting private observations to public facts.
- Made maintenance-script root resolution portable and added deterministic public-content violations plus non-blocking review candidates with synthetic regression tests.
- Updated indexes, relations, source rules and the raw-source hash manifest for the resulting public set.
- Classified all 447 baseline tracked files: 170 retained unchanged, 120 generalized and 157 removed; reviewed four new maintenance/test files. All files were readable UTF-8 text, so no attachment remained unreviewed.
- Validation: 35 unit tests passed; Wiki health P0/P1/P2=`0/0/0`; tag audit found no undeclared tags; public-content violations=`0`; all 65 changed raw sources passed reverse lookup with 88 formal references; `git diff --check` passed.
- Boundary: this is a local isolated-branch change. It does not publish the branch, change repository visibility, clean Git history, or authorize any Hermes runtime/configuration action.

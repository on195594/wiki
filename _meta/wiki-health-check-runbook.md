---
title: Wiki health check runbook
created: 2026-05-11
updated: 2026-12-26
type: meta
status: current
---

# Wiki Health Check Runbook

## Summary

Run `wiki_maintain.py --check` for the offline checks. Check, lookup, freshness and status modes are read-only. Use one maintenance mode per invocation. Only `--fix` synchronizes raw additions, generated navigation and the catalog together. Direct catalog and raw writers update their respective files. Hook installation is a separate local Git operation.

## Root resolution

All maintenance and benchmark scripts resolve the repository root via `_meta/scripts/wiki_root.py` in this order:

1. explicit `--root`;
2. existing `OBSIDIAN_VAULT_PATH`;
3. the repository containing the script.

The fallback is independent of the caller's working directory and does not depend on a username. For isolation-sensitive work, pass `--root` explicitly and set `OBSIDIAN_VAULT_PATH` to the same clone.

## Core commands

### Safe metadata synchronization

1. Inspect the working tree, including earlier uncommitted changes. Verify the scope, public suitability and redistribution basis of new captures. Compare raw paths with the existing manifest.
2. Restore unexplained missing or altered raw files. For an authorized exception, follow [Raw hash manifest](#raw-hash-manifest) first. Both writers refuse silent baseline changes.
3. Run `--fix` only when authorized to update the generated fields. Review the manifest, chapter routes, topic header and catalog diff against the pre-sync tree. The script keeps hand-written topic groups and summaries. Edit the topic directory’s `updated` when you edit it. Its displayed date comes from this field, its count from distinct indexed pages. [Writing standards](../concepts/hermes-wiki-page-writing-standards.md) define chapter routes. Review any `manual_chapter_route` warning in place.
4. Run `--check` separately and review the content. No sync command refreshes verification dates or grants redistribution rights.

### Commands

From the repository root:

```bash
WIKI_ROOT=/path/to/wiki

# 一键自动化质量门禁（单测、catalog.json、健康检查、标签和别名审计、公开边界、git diff）：
python3 _meta/scripts/wiki_maintain.py --root "$WIKI_ROOT" --check

# Review raw additions before syncing, then inspect all generated changes and run --check.
python3 _meta/scripts/wiki_maintain.py --root "$WIKI_ROOT" --fix

# 页面与局部断言的到期预警扫描（默认未来 30 天）：
python3 _meta/scripts/wiki_maintain.py --root "$WIKI_ROOT" --freshness --days 30

# 按需只读状态投影与集中到期预警（必须显式传入 UTC 基准日）：
python3 _meta/scripts/wiki_maintain.py --root "$WIKI_ROOT" --status-view --as-of 2026-12-01 --format markdown
python3 _meta/scripts/wiki_status_projection.py --root "$WIKI_ROOT" --as-of 2026-12-01 --days 30 --cliff-days 120 --cliff-threshold 10 --format markdown

# 安装本地 Git pre-commit 钩子（已有自定义钩子时显式加 --force 覆盖；设置 SKIP_WIKI_CHECKS=1 可单次跳过本地 pre-commit 门禁）：
python3 _meta/scripts/wiki_maintain.py --root "$WIKI_ROOT" --install-hooks

# 单独调用细分工具（wiki_catalog.py 可用 --output 指定外部输出路径）：
python3 _meta/scripts/wiki_health_check.py --root "$WIKI_ROOT"
python3 _meta/scripts/wiki_health_check.py --root "$WIKI_ROOT" --format markdown
python3 _meta/scripts/wiki_catalog.py --root "$WIKI_ROOT" --check
python3 _meta/scripts/wiki_tag_audit.py --root "$WIKI_ROOT"
python3 _meta/scripts/wiki_alias_audit.py --root "$WIKI_ROOT"
python3 _meta/scripts/wiki_alias_audit.py --root "$WIKI_ROOT" --format markdown
python3 _meta/scripts/wiki_public_content_check.py --root "$WIKI_ROOT"
python3 -m unittest discover -s _meta/scripts -p 'test_*.py' -v
git diff --check
```

`wiki_health_check.py` and `wiki_tag_audit.py` are read-only (`wiki_tag_audit.py` is an on-demand taxonomy statistics CLI; `wiki_health_check.py` enforces unregistered and duplicate tags in `--check` and CI). In a Git repository, `wiki_public_content_check.py` scans Git's publishable surface (tracked and untracked non-ignored files, reporting `tracked-runtime-state` if `.wiki-state` is tracked); in a non-Git snapshot it walks every file outside `.git`, `__pycache__` and root `.wiki-state`. It does not exempt code blocks, `raw/` or `_meta/`. A bare `git diff --check` covers only unstaged changes; `wiki_maintain.py --check` also runs `git diff --cached --check`, and `--staged` checks the index. Untracked files are not covered until added. CI separately checks the event commit range so a clean checkout cannot hide whitespace errors already committed.

`wiki_maintain.py --check` preserves the health check's severity contract: P0/P1 fail, while P2 findings remain visible warnings. Public-content candidates are also reported for review without failing the check by themselves. A passing command establishes only the checks' coverage, not factual accuracy or completion of candidate review.

The alias audit checks non-`_meta/`, non-`raw/` formal pages; aliases are compared after trimming and case folding. P1 blocks local `--check`, the staged gate and CI; P2 is printed but does not block. The standalone alias audit accepts `--format text|markdown|json`.

- P1: `alias_malformed_syntax`, `alias_empty_or_untrimmed`, `alias_non_string` (unquoted boolean/null/number), `alias_repeats_self_stem`, `alias_collides_with_tag`, `alias_ascii_not_kebab`, `alias_collides_with_formal_stem` between non-`closed` pages, and `shared_alias_active` (two or more non-`closed` pages).
- P2: `alias_split_fragment` (likely unquoted comma split such as `Inc.` or a year in a multi-item inline list), `alias_duplicate_in_page`, `alias_collides_with_formal_stem` involving a `closed` page, `alias_collides_with_raw_stem`, `shared_alias_closed`, and `shared_alias_unlinked_closed` (shared with a `closed` page that the current page does not `supersedes`). When an active page declares `supersedes` for a `closed` page, both directions of alias/stem succession overlap between that pair are exempt.
- Entries hit by `alias_split_fragment`, `alias_repeats_self_stem` or `alias_collides_with_tag` skip later collision checks, so one typo yields one finding.

`--freshness` scans both page-level `review_by` and supported local `[!volatile]` deadlines, including claims on pages without a page-level deadline. It accepts optional `--as-of YYYY-MM-DD` (defaulting to the current UTC date); `wiki_maintain.py` rejects options that do not apply to the selected mode. Missing `review_by` is reported only when `volatility: high` and `verified_at` is set, matching `SCHEMA.md` and `wiki_health_check.py`. Local results add `block` (one-based callout number, excluding code examples) and `source` in JSON; text output shows the block number. Page-level result fields remain unchanged. The due date is valid through that UTC day. The scan reports deadlines only; use `--check` for malformed metadata and review sources to establish factual currency.

`--status-view` is separate from `--freshness` and the deterministic gate. It prints conflict pairs, closed-page successors, page/local deadlines, concentrated page deadlines and candidate prose gaps without writing files. Defaults: `--days 30`, `--cliff-days 120`, `--cliff-threshold 10` (minimum number of pages sharing one `review_by` date within `--cliff-days`). A completed report exits `0` even with findings; invalid inputs or read errors exit `2`. Prose matches are triage leads, not verified conflicts or gaps.

The catalog, reverse lookup, status projection and health check use `wiki_markdown.py`. Duplicate frontmatter keys and malformed relation rows (unknown keys, invalid syntax or invalid values) block health at P1. HTML comments and code examples do not declare edges. Repeated valid relation keys merge in order with a P2 cleanup warning.

## Local `[!volatile]` result contract

For each supported local block, `wiki_health_check.py` validates real `YYYY-MM-DD` values, `verified_at <= review_by`, non-future verification, expiry, and exact membership of the local `source` in page frontmatter `sources`. Unless a date is injected by the Python API for testing, date comparisons use the UTC calendar date.

- P1: malformed/unsupported block, malformed date, `verified_at` later than the UTC date, invalid date order, or undeclared local source.
- P2: `review_by` is earlier than the injected/current UTC date. The due date itself remains valid; expiry begins the next day.
- Multiple blocks are independent. Fenced, inline and indented code examples are ignored.
- A passing block validates only that claim scope. It does not set or refresh page-level `verified_at` and does not imply that the whole page is current.
- The block and page-level freshness fields remain optional. Existing pages are not required to add or refresh them.

Unsupported block syntax is reported rather than treated as success. The supported syntax is defined in `SCHEMA.md`.

## Freshness ownership and disposition

The repository maintainer owns the weekly review of the existing CI freshness summary; no new scheduler, notification recipient or per-page owner registry is required. A deployment with multiple maintainers must name its responsible reviewer in its own workflow. Agent authors do not automatically become accountable human reviewers.

Use `python3 _meta/scripts/wiki_maintain.py --root "$WIKI_ROOT" --freshness --days 30 --format markdown` for the same table locally. CI writes this table into the workflow summary. JSON adds `summary` counts for expired scopes, high-volatility expired scopes, expired local claims regardless of page volatility, approaching deadlines and missing high-volatility deadlines; page and local-claim scopes count separately. `volatility` describes the parent page, including on local-claim rows. A local block does not automatically mean `high`; the overlapping `expired_local_claims` count ensures expired local scopes remain visible on low/medium pages. High volatility is a triage signal, not a measure of business impact. The command stays advisory and does not turn every expired page into a blocking error.

Review high-impact operational claims first, then frequently reused methods. Resolve each reported scope in its existing page:

- **Verified:** check the relevant evidence, record who/what verified which scope and source version, then set a justified next deadline. A formatting edit cannot renew a deadline.
- **Pending:** preserve the deadline and explain the unresolved claim next to it. Under the retrieval Freshness Gate it cannot silently regain current-fact eligibility.
- **Retired:** correct the current entry point and explain the replacement or historical scope; `closed` alone does not prove that a replacement exists.

The active in-tree scoped-note example is the [OKF assessment](../queries/okf-for-hermes-wiki-governance-assessment.md#scoped-verification-note) (the second initial pilot, `concepts/flutter-version-evolution-and-platform-boundaries.md`, was retired on 2026-11-27 in favor of live official-documentation lookup). When a note tracks an announced future cutoff date, confirming the published plan retains that local deadline in the approaching-deadline report until the actual transition is verified. No human sign-off or SDK migration is inferred from these AI checks. Record reusable corrections in the normal log, not a separate personal task ledger.

## Bounded retrieval benchmark

`_meta/retrieval-benchmark.json` fixes Q1–Q8 questions and candidate gold sets before running any strategy. `wiki_retrieval_benchmark.py` compares full-text keyword matching, catalog metadata matching and bounded typed-relation candidates with the same page and evidence-byte limits. The relation strategy combines metadata seeds with typed expansion and full-text reranking; comparing it with metadata-only ranking does not isolate the benefit of relations. It does not invoke a model, authorize API spend, or install an Agent runtime. Procedures, baseline interpretation and limitations live in [the benchmark page](../queries/wiki-cross-source-evidence-navigation-benchmark.md).

```bash
# Write evaluation artifacts outside the public Wiki; replace this output directory as needed.
mkdir -p /tmp/wiki-retrieval-eval
python3 _meta/scripts/wiki_retrieval_benchmark.py --root "$WIKI_ROOT" --strategy keyword > /tmp/wiki-retrieval-eval/keyword.json
```

Repeat for `catalog` and `relations`. The default `--packing windows` preserves the historical 12-line protocol. Compare with `--packing paragraphs` (headings with their first paragraph) or `--packing diverse` (same paragraphs, first fitting span per path before repeats). Use `--cases _meta/retrieval-packing-cases.json` for the five additional questions. Run from the repository root when supplying relative case paths.

For each case compare `formal_retrieval` (candidate pages), `formal_evidence_retrieval` (formal paths in the final packet) and `raw_retrieval` (raw paths in the packet). Empty reference sets have undefined recall. A path match says nothing about support for a particular claim. Keep rankings, byte budget, corpus and question set fixed across packing modes.

Each packet’s `input_sha256` identifies its run-level source-content union, not a per-case or full-protocol snapshot. Reordering cases does not change that union; running a subset may. Preserve packets, answers and the runner externally if retaining historical results; a fresh checkout cannot reconstruct a historical source snapshot from hashes alone. Never replace an old answer’s fingerprint with a new retrieval run’s fingerprint. Give an isolated answering session only each case's `id`, `question` and `evidence`, never gold sets, retrieval metrics or another run's answers. Save a JSON array of `{id, answer, citations}`; citations use the exact evidence IDs. Repeat with a fresh answering context, then validate:

```bash
python3 _meta/scripts/wiki_retrieval_benchmark.py --packet /tmp/wiki-retrieval-eval/keyword.json --answers /tmp/wiki-retrieval-eval/keyword-answers.json --repeat-answers /tmp/wiki-retrieval-eval/keyword-repeat-answers.json
```

The public Q5/Q8 subset is retained in `_meta/retrieval-benchmark-q5-q8.json` (runnable via `wiki_retrieval_benchmark.py --cases _meta/retrieval-benchmark-q5-q8.json`); the benchmark page records its source scope, separate score corrections and offline verification command (`python3 _meta/scripts/wiki_navigation_ablation.py --root "$WIKI_ROOT"` recomputes the offline development-set ablation tables from `_meta/retrieval-benchmark.json` and `_meta/navigation-ablation-cases.json`). Q5/Q8 `claim_checks` in the case file are post-run review-only annotations, not retrieval seeds or blind-answer inputs; historical questions and gold sets remain unchanged.

This verifies citation identity and computes two-run fixed-packet citation Jaccard, with both-empty pairs reported as N/A. It does not grade factual support or answer completeness. Read the cited spans separately; record missing answer requirements and unsupported claims even when every ID is valid. The byte count covers the serialized evidence records, not prompt framing, model tokens or network cost. The candidate graph is an experimental retrieval strategy, not an implementation of the full production Freshness Gate.

## Public-content result contract

- **Violation**: deterministic public-boundary failure; the command exits `1`.
- **Candidate**: possible personal instance record; candidates do not fail the command by themselves. `pending_candidates` are new or changed findings that still need review; `reviewed_candidates` match the recorded baseline. `candidates` remains the total (the full list in JSON). Pre-commit warns only about pending candidates.
- **PASS**: no blocking rule matched. It does not mean candidates were adjudicated, attachments were reviewed, or the repository is absolutely safe.
- Reports contain only repository-relative paths and rule names, never matched values.
- Root `.wiki-state/` is local runtime state, not a knowledge source. Git ignores it in every clone; if it is tracked (including a forced add) or present in a staged export, the scanner reports `tracked-runtime-state` without reading or reporting its contents. The health check, catalog, tag audit, alias audit, status projection and reverse lookup skip root `.wiki-state/` (as they skip `.git`), so files there never become formal pages or catalog entries; other hidden directories such as `.github/` stay in scope.
- Files containing NUL bytes and files that do not decode as UTF-8 are candidates marked `unreviewed-binary-or-non-utf8`; they cannot be counted as reviewed until inspected with an appropriate tool.
- Generic product paths, configurable examples and obvious credential placeholders are allowed. A synthetic example does not prove deployment or authorization.
### Baseline candidate adjudication (2026-11-19)

The local scan reported 0 violations and 16 non-blocking candidates across 14 tracked Markdown files. Review of the matched passages and their surrounding context found no personal instance records. All 16 are safe to retain:

| File | Rule | Basis for retaining the content |
| --- | --- | --- |
| [SCHEMA.md](../SCHEMA.md) | `personal-financial-record` | The public-boundary policy excludes private financial details; it gives no account or position values. |
| [agent-experience-consolidation-loops.md](../concepts/agent-experience-consolidation-loops.md) | `session-or-task-ledger` | Both passages tell maintainers to keep private material out of the public Wiki; neither reproduces a transcript or an execution log. |
| [ai-code-review-governance-and-convergence.md](../concepts/ai-code-review-governance-and-convergence.md) | `session-or-task-ledger` | Confirmed against the linked public Claude Code engineering article: this is a compatibility check for loading old transcripts, not an excerpt from one. No session identifier is given. |
| [entropy-and-entropy-increase.md](../concepts/entropy-and-entropy-increase.md) | `non-generic-home-path` | Both occurrences are of the same public Harvard Mathematics URL. Opening it returned Shannon's *A Mathematical Theory of Communication*; the path is part of the URL, not a local directory. |
| [hermes-lifeos-layer-boundary-contract.md](../concepts/hermes-lifeos-layer-boundary-contract.md) | `session-or-task-ledger` | The routing matrix lists publishing temporary transcripts as a prohibited example, without including one. |
| [household-fund-layering-model.md](../concepts/household-fund-layering-model.md) | `personal-financial-record` | The template leaves values to the reader; the surrounding text gives no household amounts, account identifiers, or asset positions. |
| [investment-risk-control-framework.md](../concepts/investment-risk-control-framework.md) | `personal-financial-record` | The matched passage introduces a reusable framework, not an account balance, position, or trade. |
| [leontraveller-trading-and-investment-system.md](../concepts/leontraveller-trading-and-investment-system.md) | `personal-financial-record` | A summary of public investing notes gives a generic example of rationalizing a position, without a specific holding or transaction. |
| [wiki-ingestion-workflow.md](../concepts/wiki-ingestion-workflow.md) | `personal-financial-record` | The intake checklist names private financial details as excluded material, without recording any. |
| [wiki-ingestion-workflow.md](../concepts/wiki-ingestion-workflow.md) | `session-or-task-ledger` | The checklist excludes private task history; it contains no task entries. |
| [agent-shared-wiki-index.md](../operations/agent-shared-wiki-index.md) | `personal-financial-record` | The write-boundary rule prohibits private financial details without giving any. |
| [agent-shared-wiki-index.md](../operations/agent-shared-wiki-index.md) | `session-or-task-ledger` | The write-boundary rule names private task history as out of scope; it contains no task entries. |
| [losing-position-review-method.md](../queries/losing-position-review-method.md) | `personal-financial-record` | The first-person wording is a reusable self-check for making exceptions, not a report of a specific trade. |
| [position-sizing-method.md](../queries/position-sizing-method.md) | `personal-financial-record` | The drawdown question and the sizing red flag are generic decision criteria, not observations about an account. |
| [pre-trade-risk-checklist.md](../queries/pre-trade-risk-checklist.md) | `personal-financial-record` | The checklist asks whether exits and size were defined; it supplies neither a completed answer nor an order. |
| [tactical-trading-execution-decision-map.md](../queries/tactical-trading-execution-decision-map.md) | `personal-financial-record` | The questions route hypothetical trading scenarios to general rules; they do not document a personal position or order. |

[`public-content-reviewed.json`](public-content-reviewed.json) links that manual review to specific repository-relative paths and rules. Each digest covers all matched lines in order, with one original surrounding line on each side, even if that line is marked synthetic and not scanned for candidates. The scanner still reports these candidates. A change to a match or its immediate context, an added match, or a move to another path requires review again. The baseline cannot exempt blocking violations.

After re-reading every hit for a path and rule in context, retain public material and remove or generalize any private material. For a confirmed false positive, record the reason in this runbook and update only the relevant digest (the command prints it, without editing files):

```bash
python3 _meta/scripts/wiki_public_content_check.py --fingerprint concepts/entropy-and-entropy-increase.md non-generic-home-path
```

Do not bulk-approve scan results. Remove obsolete entries when the match disappears. In a Git clone the scanner uses `git ls-files --cached --others --exclude-standard` so ignored local files (such as `.lycheecache`, which triggered a candidate in the 2026-11-06 full-tree scan) are skipped unless force-tracked.

## Reverse lookup

```bash
WIKI_ROOT=/path/to/wiki
python3 _meta/scripts/wiki_reverse_lookup.py --root "$WIKI_ROOT" --source raw/articles/example.md
python3 _meta/scripts/wiki_reverse_lookup.py --root "$WIKI_ROOT" --page concepts/example.md
```

Modes are mutually exclusive. Source mode returns direct formal-page paths under the [source identity rules](../SCHEMA.md#sources). Page mode returns incoming edges as sorted `declared_by`, `relation`, `target` records. Read outgoing edges from the page or catalog. Empty matches return `[]`; unreadable or malformed input exits `2` with an error on stderr and no success result on stdout.

## Raw hash manifest

Both `wiki_maintain.py --fix` and `wiki_raw_hashes.py` use the same manifest writer. Ordinary sync adds new paths only. Missing or malformed baselines require restoration from a trusted revision. Any unreviewed change or removal leaves the manifest unchanged.

For an authorized public-boundary correction only, record the reason without personal details in [log.md](../log.md), repair all dependent references and review the changes. Pass each exact changed or removed path once to the direct writer. Never use a wildcard or derive the approval list from the reported differences.

```bash
# Example only. Substitute the individually reviewed path.
python3 _meta/scripts/wiki_raw_hashes.py --root "$WIKI_ROOT" --accept-change raw/articles/example.md
```

The exception list must match the changed and missing paths exactly. Check additions separately. The writer exits 0 on success, 1 on a mismatched change set, 2 on input or runtime errors. It never edits or removes captures. Verify the diff and keep the content, explanation and manifest together.

## External-link check

`_meta/scripts/wiki_link_check.sh` extracts deduplicated provenance URLs via `_meta/scripts/wiki_raw_source_urls.py` and runs `lychee` with `_meta/lychee.toml`. It needs network access and is separate from deterministic health checks. The weekly scheduled and manually dispatched CI workflow runs the equivalent `external-links` job (`wiki_raw_source_urls.py` plus `lycheeverse/lychee-action` pinned in `.github/workflows/wiki-checks.yml`); inspect failed requests to distinguish dead links from network restrictions, rate limits or temporary service failures. The current configuration accepts HTTP 429 to avoid blocking on rate limits, so a passing run does not establish every URL's liveness. Install a supported `lychee` version through the operator's package or release-verification process; the repository does not claim a machine-local installation.

Both entrypoints cover `entities/`, `concepts/`, `queries/`, `comparisons/`, `operations/` and deduplicated HTTP(S) provenance from `raw/**/*.md`. Prefer the `source_url` field. For older captures with no such field, read `sources`. If both are absent, recognize only a first-line `Source URL` or the corresponding opening `## Provenance` field. Do not crawl incidental body links. Source liveness is not a check of provenance accuracy or redistribution rights.

```bash
_meta/scripts/wiki_link_check.sh --root "$WIKI_ROOT"
```

Extra arguments are passed through to `lychee`.

## Minimal CI

`.github/workflows/wiki-checks.yml` runs on pull requests, pushes to `main`, manual `workflow_dispatch`, and a weekly cron schedule with read-only repository permission. Its `deterministic` job uses only repository scripts and the Python standard library, running in this order:

1. unit tests (`unittest discover`);
2. catalog synchronization check (`wiki_catalog.py --check`);
3. Wiki health check (`wiki_health_check.py`, including tag registration and duplicate-tag checks);
4. advisory freshness scan (`wiki_maintain.py --freshness --days 30 --format markdown` appended to `$GITHUB_STEP_SUMMARY`);
5. formal-page alias audit (`wiki_alias_audit.py`);
6. public-content check (`wiki_public_content_check.py`);
7. `git diff --check` over the pull-request merge base or pushed commit range.

The deterministic job does not use secrets, `pull_request_target`, write permissions, metadata/raw-hash writers, network link checks or AI review. The whitespace step runs only for `push` and `pull_request` events because it needs a commit range. External-link liveness is network-dependent, so it runs in a separate `external-links` job on the weekly schedule or manual dispatch only, and as the operator command above.

## Exit codes

For the Python checks:

- `0`: check completed and no blocking finding exists;
- `1`: check completed and found a blocking violation;
- `2`: CLI or runtime error.

## Health-check scope

The structural health check covers core files, YAML 1.2 frontmatter syntax (`invalid_frontmatter_yaml`, with scalar outer-quote stripping), lowercase-kebab formal filenames (`invalid_formal_filename`), required fields (including non-empty `title` and `YYYY-MM-DD` `created` / `updated` via `malformed_created` / `malformed_updated`), type/status/tag enums (including P2 `duplicate_tag_in_page`) and directory-to-type alignment (`formal_type_directory_mismatch`), wikilinks (including `>= 2` outbound wikilinks via P2 `insufficient_wikilinks` and P2 `backticked_formal_wikilink`), relative Markdown links, index coverage (including `_meta/topic-index.md` `Indexed pages: <N>` verification via P1 `topic_index_count_mismatch`), semantic inbound links, log order, active non-`log.md` references for all `raw/` files including `raw/assets/` (`unreferenced_raw_source`, matched by exact `raw/` path in `sources`/prose or unambiguous link targets rather than bare filename stems), raw hashes, duplicate-page signals, freshness metadata, Relations syntax and `## Related` synchronization (`related_missing_from_relations`). Frontmatter that opens without a closing `---` is P1 `unterminated_frontmatter`. Manifest entries for deleted raw files (`missing_raw_source`) and in-repo `sources` paths under `raw/`, `entities/`, `concepts/`, `queries/`, `comparisons/` or `operations/` that do not exist (`missing_source_target`; an existing directory is accepted) are P1, and `sources` is parsed by the same quote- and block-list-aware parser as `wiki_reverse_lookup.py`, so a list it cannot parse is P1 `invalid_sources`; cite retired evidence as `repository:<commit>...` or a public URL, which are not resolved. A repeated Relations key (`duplicate_relation_key`) or a relation link that exists but does not resolve to exactly one formal page (`invalid_relation_target`, e.g. `[[index]]` or an ambiguous bare name) is P2 like the other Relations findings; `_meta/catalog.json` still merges repeated keys. It checks local Markdown heading slugs and Obsidian heading names from Wiki pages (`broken_heading_anchor`); this does not cover Obsidian block IDs, browser text fragments or links originating inside raw captures. It does not replace content review for public suitability, source quality, contradictions or current product behavior.

Index coverage recognizes both wikilinks and standard relative Markdown links. When `index.md` links `_meta/topic-index.md`, only the topic directory counts as coverage, because it is the full page list and `index.md` holds task entries; otherwise `index.md` alone counts, and an unlinked topic directory does not establish coverage. Closed `queries/` pages may be omitted; a missing draft query is a P2 reminder, and whether listed drafts are marked as drafts is a review item, not a scripted check. Administrative navigation links do not count as semantic inbound links from another formal page. The catalog takes typed relations only from explicit `## Relations`.

The health check, alias audit, status projection, retrieval benchmark and reverse lookup resolve wikilinks through `wiki_health_check.WikilinkResolver`. A bare name matches Markdown filename stems: it is not broken if any page matches, but it counts as an inbound link or relation target only when exactly one page matches. A path (containing `/` or ending in `.md`) is tried from the repository root, then from the linking page's directory (directory only after `./` or `../`), as `<target>.md` then `<target>`. Broken-link checks use all live files. The alias audit, status projection, retrieval benchmark and [reverse lookup](scripts/wiki_reverse_lookup.py) resolve `## Relations` against formal pages only. `--page` accepts a live Markdown path, but only reports incoming declared relations. An unresolved or ambiguous relation target causes that lookup to fail. Use `--source` for direct provenance, including `raw/` snapshots.

## Content-change readback

After changing governance content, read the changed passages and their direct quick paths, templates and examples. A disclaimer at the top does not repair a contradictory instruction below. In particular:

- Keep template dates as placeholders; edit actual page metadata only in its opening frontmatter, without changing fenced examples or historical verification dates.
- Check the log header and format example separately from real dated entries; confirm index descriptions match the revised pages.
- Check evidence scope, public intake and optional capabilities in both full rules and abbreviated routes.
- Report deterministic checks, semantic review and independent-review coverage separately. A focused re-review only clears its named findings.

Before an authorized commit or publish, inspect effective Git hooks and invoked scripts for cross-repository writes, pushes or deployment triggers. Wiki editing permission alone does not authorize those effects; establish the exact authorized scope before running the trigger.

For commit-only tasks, keep the checking hook active but explicitly suppress any publication hook:

```bash
SKIP_WIKI_PUBLISH=1 git commit -m "docs: describe the authorized change"
```

A publication hook must be default-off: exit without invoking another repository or publisher unless `WIKI_PUBLISH_AUTHORIZED=1` is explicitly set for a separately authorized publication. `SKIP_WIKI_PUBLISH` takes precedence even when that opt-in is present; an asynchronous-mode flag alone must not enable publishing. The flag is an execution guard, not a substitute for authorization. This is a local hook requirement, not a claim that cloning the Wiki installs or secures a publication hook. Test any such hook with inert command replacements; a safety check must not perform a real publish. This does not authorize changing another repository or rolling back a previous publication.

## Related

- [[hermes-wiki-lint-and-health-check-standards]]
- [[wiki-ingestion-workflow]]
- [index.md](../index.md)
- [log.md](../log.md)

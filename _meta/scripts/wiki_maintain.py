#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from wiki_alias_audit import WikiAuditError, format_report as format_alias_report, scan_vault_aliases
from wiki_catalog import check_catalog, write_catalog
from wiki_health_check import (
    build_report as build_health_report,
    is_formal_page,
    is_live_file,
    parse_review_by,
    rel,
    volatile_blocks,
)
from wiki_markdown import checked_frontmatter, frontmatter_value, parse_iso_date, sync_chapter_route, sync_topic_header
from wiki_public_content_check import build_report as build_public_content_report
from wiki_raw_hashes import sync_manifest
from wiki_root import resolve_root
from wiki_status_projection import add_horizon_arguments, run_status_projection
from wiki_tag_audit import build_report as build_tag_report

HOOK_SIGNATURE = "# Wiki pre-commit hook: automated enforcement of catalog, health, tags, privacy, and tests"


def run_unit_tests(root: Path) -> bool:
    loader = unittest.defaultTestLoader
    scripts_dir = root / "_meta" / "scripts"
    suite = loader.discover(str(scripts_dir), pattern="test_*.py")
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=1)
    result = runner.run(suite)
    return result.wasSuccessful()


def check_git_diff(root: Path, staged: bool = False) -> bool:
    try:
        cmd = ["git", "diff", "--check"]
        if staged:
            cmd.insert(2, "--cached")
        proc = subprocess.run(
            cmd,
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            print(f"ERROR: {' '.join(cmd)} reported whitespace or conflict errors:\n" + proc.stdout + proc.stderr, file=sys.stderr)
            return False
        return True
    except Exception as exc:
        print(f"WARN: could not run git diff: {exc}", file=sys.stderr)
        return True


def check_all(root: Path, is_staged: bool = False) -> bool:
    print(f"=== Running Wiki Maintenance Checks ({'staged snapshot' if is_staged else 'working tree'}) ===")
    all_ok = True

    # 1. Unit tests
    print("[1/7] Running unit tests...")
    if not run_unit_tests(root):
        print("FAIL: Unit tests failed.", file=sys.stderr)
        all_ok = False
    else:
        print("PASS: All unit tests passed.")

    # 2. Catalog sync check
    print("[2/7] Checking catalog.json synchronization...")
    try:
        synced = check_catalog(root)
    except ValueError as exc:
        print(f"FAIL: Invalid catalog input: {exc}", file=sys.stderr)
        all_ok = False
    else:
        if synced:
            print("PASS: catalog.json is up-to-date.")
        else:
            print("FAIL: _meta/catalog.json is missing or out-of-date. Run 'python3 _meta/scripts/wiki_maintain.py --fix' to sync.", file=sys.stderr)
            all_ok = False

    # 3. Health check
    print("[3/7] Running Wiki health check...")
    health = build_health_report(root)
    p0 = health["issues"]["P0"]
    p1 = health["issues"]["P1"]
    p2 = health["issues"]["P2"]
    if p0 or p1 or p2:
        level = "WARN" if health["pass"] else "FAIL"
        print(f"{level}: Health check found issues: P0={len(p0)}, P1={len(p1)}, P2={len(p2)}", file=sys.stderr)
        for issue in p0 + p1 + p2:
            print(f"  - [{issue.get('code')}] {issue.get('path')}: {issue.get('message')}", file=sys.stderr)
        all_ok = all_ok and health["pass"]
    else:
        print("PASS: Health check passed with 0 issues.")

    # 4. Tag audit
    print("[4/7] Running tag taxonomy audit...")
    try:
        tag_report = build_tag_report(root)
    except ValueError as exc:
        print(f"FAIL: Could not run tag audit: {exc}", file=sys.stderr)
        all_ok = False
    else:
        undeclared = tag_report.get("undeclared_instance_count", 0)
        if undeclared > 0:
            print(f"FAIL: Tag audit found {undeclared} undeclared tag instances.", file=sys.stderr)
            all_ok = False
        else:
            print("PASS: Tag taxonomy audit passed (0 undeclared tags).")

    # 5. Alias audit
    print("[5/7] Running formal-page alias audit...")
    try:
        alias_report = scan_vault_aliases(root)
    except (WikiAuditError, OSError, ValueError) as exc:
        print(f"FAIL: Could not run alias audit: {exc}", file=sys.stderr)
        all_ok = False
    else:
        print(format_alias_report(alias_report, "text"))
        all_ok = all_ok and alias_report.ok

    # 6. Public content check
    print("[6/7] Checking public boundary and privacy...")
    try:
        public_rep = build_public_content_report(root)
    except (OSError, ValueError) as exc:
        print(f"FAIL: Could not run public content check: {exc}", file=sys.stderr)
        all_ok = False
    else:
        violations = public_rep.get("violations", [])
        pending = public_rep["pending_candidates"]
        reviewed = public_rep["reviewed_candidates"]
        if violations:
            print(f"FAIL: Public content check found {len(violations)} blocking violations.", file=sys.stderr)
            all_ok = False
        else:
            print("PASS: Public boundary check passed (0 violations).")
        if pending:
            print(f"WARN: {len(pending)} public-content candidates need review; run wiki_public_content_check.py for details.")
        if reviewed:
            print(f"INFO: {len(reviewed)} public-content candidates match the reviewed baseline.")

    # 7. Git diff check: unstaged and staged tracked changes (untracked files
    # are invisible to git diff until added).
    if not is_staged:
        print("[7/7] Checking git whitespace and format...")
        if not (check_git_diff(root) & check_git_diff(root, staged=True)):
            all_ok = False
        else:
            print("PASS: Git diff format clean.")
    else:
        print("[7/7] Staged diff whitespace verified.")

    print("========================================")
    if all_ok:
        print("ALL REQUIRED CHECKS PASSED: Any warnings above still need review; structural checks do not verify facts.")
    else:
        print("CHECKS FAILED: Please fix reported issues above.", file=sys.stderr)
    return all_ok


def check_staged(root: Path) -> bool:
    print("=== Checking Staged Index (pre-commit gate) ===")
    if not check_git_diff(root, staged=True):
        return False

    proc = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=root, capture_output=True, text=True, check=False)
    staged_files = [f.strip() for f in proc.stdout.splitlines() if f.strip()]
    if not staged_files:
        print("No staged changes to verify; checking working tree.")
        return check_all(root)

    with tempfile.TemporaryDirectory() as tmp_dir:
        staged_root = Path(tmp_dir) / "staged"
        staged_root.mkdir(parents=True)
        prefix = str(staged_root) + "/"
        res = subprocess.run(
            ["git", "checkout-index", f"--prefix={prefix}", "-a"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            print(f"ERROR: Failed to export staged index ({res.stderr.strip()}). Aborting pre-commit gate.", file=sys.stderr)
            return False

        staged_script = staged_root / "_meta" / "scripts" / "wiki_maintain.py"
        if not staged_script.exists():
            print("ERROR: Staged index is missing _meta/scripts/wiki_maintain.py.", file=sys.stderr)
            return False

        sub = subprocess.run(
            [sys.executable, str(staged_script), "--root", str(staged_root), "--check", "--snapshot-mode"],
            cwd=staged_root,
            check=False,
        )
        return sub.returncode == 0


def fix_all(root: Path) -> bool:
    print("=== Auto-syncing Wiki Metadata and Manifests ===")

    try:
        if not sync_manifest(root):
            return False
    except (OSError, ValueError) as exc:
        print(f"ERROR: Cannot synchronize raw manifest: {exc}", file=sys.stderr)
        return False

    report = build_health_report(root)
    for issue in report["issues"]["P1"] + report["issues"]["P2"]:
        code = issue["code"]
        if code not in {"stale_chapter_route", "topic_index_count_mismatch", "stale_topic_date"}:
            continue
        path = root / issue["path"]
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError(f"Refusing to update a linked file: {path}")
        text = path.read_text(encoding="utf-8")
        if code == "stale_chapter_route":
            updated = sync_chapter_route(text)
        else:
            updated = sync_topic_header(text, report["counts"]["indexed_formal_pages"])
        if text != updated:
            path.write_text(updated, encoding="utf-8")
            print(f"Updated navigation in {issue['path']}")

    written_cat = write_catalog(root)
    try:
        cat_display = rel(root, written_cat)
    except ValueError:
        cat_display = str(written_cat)
    print(f"Updated {cat_display}")

    print("Auto-sync complete. Run '--check' to verify health.")
    return True


def report_freshness(
    root: Path,
    days: int = 30,
    fmt: str = "text",
    *,
    as_of: date | None = None,
) -> list[dict[str, Any]]:
    if days < 0:
        raise ValueError("days must be >= 0")
    today = as_of if as_of is not None else datetime.now(timezone.utc).date()
    horizon = today + timedelta(days=days)

    formal_files = [p for p in sorted(root.rglob("*.md")) if is_live_file(root, p) and is_formal_page(root, p)]
    items: list[dict[str, Any]] = []

    for path in formal_files:
        text = path.read_text(encoding="utf-8")
        fm = checked_frontmatter(text, rel(root, path))
        rev_val = frontmatter_value(fm, "review_by")
        vol_val = frontmatter_value(fm, "volatility")
        verified_val = frontmatter_value(fm, "verified_at")
        p_rel = rel(root, path)
        review_points = [(rev_val, {})]
        for block in volatile_blocks(text):
            if not block["error"]:
                review_points.append((block["fields"]["review_by"], {
                    "block": block["block"], "source": block["fields"]["source"],
                }))
        for due, scope in review_points:
            rev_date = parse_review_by(due) if due else None
            if rev_date is None and vol_val == "high" and verified_val is not None and not scope:
                items.append({
                    "path": p_rel,
                    "status": "missing_review_by",
                    "volatility": vol_val,
                    "review_by": None,
                    "days_left": None,
                })
            elif rev_date is not None and rev_date <= horizon:
                days_left = (rev_date - today).days
                items.append({
                    "path": p_rel,
                    "status": "expired" if days_left < 0 else "expiring_soon",
                    "volatility": vol_val,
                    "review_by": rev_date.isoformat(),
                    "days_left": days_left,
                    **scope,
                })

    summary = {
        "expired": sum(it["status"] == "expired" for it in items),
        "high_volatility_expired": sum(it["status"] == "expired" and it["volatility"] == "high" for it in items),
        "expired_local_claims": sum(it["status"] == "expired" and "block" in it for it in items),
        "expiring_soon": sum(it["status"] == "expiring_soon" for it in items),
        "missing_review_by": sum(it["status"] == "missing_review_by" for it in items),
    }
    if fmt == "markdown":
        print("## Wiki freshness review\n")
        print(f"UTC date: {today}; horizon: {days} days. Owner: repository maintainer.\n")
        print("Scope counts (a page and its local claims count separately): " + ", ".join(f"{k}={v}" for k, v in summary.items()) + ".\n")
        print("| Page / local block | Status | Due | Page volatility |\n|---|---|---|---|")
        for it in items:
            location = it["path"] + (f" (block {it['block']})" if "block" in it else "")
            print(f"| {location} | {it['status']} | {it['review_by'] or 'missing'} | {it['volatility'] or 'unknown'} |")
        print("\nReview each scope against its source: verify, mark pending, or retire with a replacement. "
              "A green workflow does not close these items. High volatility is a triage signal, not an impact rating. "
              "See _meta/wiki-health-check-runbook.md, Freshness ownership and disposition.")
        return items
    if fmt == "json":
        # Machine-readable for the Wiki MCP server's wiki_check tool.
        print(json.dumps({"today": today.isoformat(), "days": days, "items": items, "summary": summary}, ensure_ascii=False))
        return items

    print(f"=== Wiki Freshness Report (Horizon: {days} days, Today: {today.isoformat()}) ===")
    if not items:
        print("No page or supported local claim deadlines within the scan window. Run --check for metadata validity; this scan does not verify facts.")
    else:
        for it in items:
            stat = it["status"]
            location = it["path"] + (f" (block {it['block']})" if "block" in it else "")
            if stat == "expired":
                print(f"[EXPIRED] {location}: expired {abs(it['days_left'])} days ago (due {it['review_by']})")
            elif stat == "expiring_soon":
                print(f"[EXPIRING SOON] {location}: {it['days_left']} days left (due {it['review_by']})")
            elif stat == "missing_review_by":
                print(f"[MISSING REVIEW_BY] {location}: high volatility without review_by")
    return items


def get_git_hooks_dir(root: Path) -> Path:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-path", "hooks"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        )
        p = Path(proc.stdout.strip())
        return p if p.is_absolute() else (root / p).resolve()
    except Exception:
        return (root / ".git" / "hooks").resolve()


def install_git_hook(root: Path, force: bool = False) -> Path:
    hooks_dir = get_git_hooks_dir(root)
    hooks_dir.mkdir(parents=True, exist_ok=True)

    pre_commit_path = hooks_dir / "pre-commit"
    if pre_commit_path.exists() and not force:
        existing = pre_commit_path.read_text(encoding="utf-8")
        if HOOK_SIGNATURE not in existing:
            raise RuntimeError(
                f"Existing pre-commit hook found at {pre_commit_path} not generated by wiki_maintain. "
                "Use --force to overwrite, or manually integrate the wiki check."
            )

    hook_content = f"""#!/usr/bin/env bash
{HOOK_SIGNATURE}
set -e

if [ -n "$SKIP_WIKI_CHECKS" ]; then
  exit 0
fi

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

python3 "$REPO_ROOT/_meta/scripts/wiki_maintain.py" --root "$REPO_ROOT" --staged
"""
    pre_commit_path.write_text(hook_content, encoding="utf-8")
    pre_commit_path.chmod(0o755)
    try:
        display = rel(root, pre_commit_path)
    except ValueError:
        display = str(pre_commit_path)
    print(f"Installed pre-commit hook at {display}")
    return pre_commit_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wiki automated maintenance and quality gate CLI")
    parser.add_argument("--root", help="Wiki root directory")
    parser.add_argument("--check", action="store_true", help="Run all deterministic validation gates (default mode)")
    parser.add_argument("--snapshot-mode", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--staged", action="store_true", help="Run validation on git staged index snapshot")
    parser.add_argument("--fix", action="store_true", help="Sync generated navigation, catalog and new raw hashes")
    parser.add_argument("--freshness", action="store_true", help="Scan and report pages expiring soon or overdue")
    parser.add_argument("--status-view", action="store_true", help="Report read-only status and concentrated review deadlines")
    add_horizon_arguments(parser, use_defaults=False)
    parser.add_argument("--install-hooks", action="store_true", help="Install Git pre-commit hook")
    parser.add_argument("--force", action="store_true", help="Force overwrite existing hooks when installing")
    args = parser.parse_args(argv)

    def reject_flags(mode: str, disallowed: tuple[tuple[str, Any], ...]) -> None:
        used = [flag for flag, val in disallowed if val is not None and val is not False]
        if used:
            parser.error(f"{', '.join(used)} cannot be used with {mode}")

    if args.status_view:
        if any((args.check, args.snapshot_mode, args.staged, args.fix, args.freshness, args.install_hooks, args.force)):
            parser.error("--status-view cannot be combined with another maintenance mode or --force")
        return run_status_projection(args)
    # One mode per run: `--check --fix` used to write and skip the check.
    # `--check --snapshot-mode` is the internal staged-snapshot call.
    if sum(map(bool, (args.check, args.staged, args.fix, args.freshness, args.install_hooks))) > 1:
        parser.error("--check, --staged, --fix, --freshness and --install-hooks are mutually exclusive")
    if args.snapshot_mode and any((args.staged, args.fix, args.freshness, args.install_hooks)):
        parser.error("--snapshot-mode is only valid with --check")

    horizon_flags = (
        ("--as-of", args.as_of),
        ("--days", args.days),
        ("--cliff-days", args.cliff_days),
        ("--cliff-threshold", args.cliff_threshold),
        ("--format", args.format),
    )
    if args.freshness:
        reject_flags("--freshness", (("--cliff-days", args.cliff_days), ("--cliff-threshold", args.cliff_threshold), ("--force", args.force)))
    elif args.install_hooks:
        reject_flags("--install-hooks", horizon_flags)
    elif args.fix:
        reject_flags("--fix", (*horizon_flags, ("--force", args.force)))
    elif args.staged:
        reject_flags("--staged", (*horizon_flags, ("--force", args.force)))
    else:
        reject_flags("--check", (*horizon_flags, ("--force", args.force)))

    try:
        root = resolve_root(args.root)
        if not root.is_dir():
            raise FileNotFoundError(f"wiki root is not a directory: {root}")

        if args.install_hooks:
            install_git_hook(root, force=args.force)
            return 0

        if args.fix:
            success = fix_all(root)
            return 0 if success else 1

        if args.freshness:
            as_of_date: date | None = None
            if args.as_of is not None:
                as_of_date = parse_iso_date(args.as_of)
                if as_of_date is None:
                    raise ValueError(f"invalid --as-of date (expected YYYY-MM-DD): {args.as_of!r}")
            days = 30 if args.days is None else args.days
            fmt = "text" if args.format is None else args.format
            report_freshness(root, days, fmt, as_of=as_of_date)
            return 0

        if args.staged:
            success = check_staged(root)
            return 0 if success else 1

        success = check_all(root, is_staged=args.snapshot_mode)
        return 0 if success else 1
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

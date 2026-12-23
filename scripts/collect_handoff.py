#!/usr/bin/env python3
"""Deterministic, token-budgeted Git snapshot collector for session handoffs and PR briefs."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SENSITIVE_PATTERNS = (
    re.compile(r"(^|/)\.env($|\.)", re.IGNORECASE),
    re.compile(r"\.(pem|key|p12|pfx|jks)$", re.IGNORECASE),
    re.compile(r"(^|/)(id_rsa|id_ed25519|credentials\.json|secrets?\.(ya?ml|json))$", re.IGNORECASE),
)

LOCKFILE_NAMES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "Cargo.lock",
    "go.sum",
    "Gemfile.lock",
    "composer.lock",
}


def run_git(repo: Path, args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def parse_numstat(output: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not output:
        return entries
    for line in output.splitlines():
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue
        added_raw, deleted_raw, path = parts
        is_binary = added_raw == "-" or deleted_raw == "-"
        added = 0 if is_binary else int(added_raw)
        deleted = 0 if is_binary else int(deleted_raw)
        entries.append(
            {
                "path": path,
                "added": added,
                "deleted": deleted,
                "binary": is_binary,
            }
        )
    return entries


def parse_status_porcelain(output: str) -> dict[str, list[str]]:
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    if not output:
        return {"staged": staged, "unstaged": unstaged, "untracked": untracked}
    for line in output.splitlines():
        if len(line) < 4:
            continue
        x, y = line[0], line[1]
        path = line[3:].strip()
        if x == "?" and y == "?":
            untracked.append(path)
            continue
        if x != " ":
            staged.append(path)
        if y != " ":
            unstaged.append(path)
    return {"staged": staged, "unstaged": unstaged, "untracked": untracked}


def detect_risks(
    all_paths: list[str],
    diff_entries: list[dict[str, Any]],
    large_file_threshold: int = 300,
) -> list[dict[str, str]]:
    risks: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add_risk(kind: str, path: str, message: str) -> None:
        key = (kind, path)
        if key not in seen:
            seen.add(key)
            risks.append({"kind": kind, "path": path, "message": message})

    for path in all_paths:
        norm = path.replace("\\", "/")
        name = Path(norm).name
        if any(p.search(norm) for p in SENSITIVE_PATTERNS):
            add_risk("sensitive_file", path, "Potential secret or environment file detected.")
        if name in LOCKFILE_NAMES:
            add_risk("lockfile", path, "Dependency lockfile changed; review dependency diff separately.")

    for entry in diff_entries:
        churn = entry["added"] + entry["deleted"]
        if entry["binary"]:
            add_risk("binary_change", entry["path"], "Binary file added or modified.")
        elif churn >= large_file_threshold:
            add_risk(
                "large_diff",
                entry["path"],
                f"High line churn ({entry['added']}+ / {entry['deleted']}-).",
            )

    return risks


def collect_snapshot(repo: Path, base: str | None, max_files: int, max_commits: int) -> dict[str, Any]:
    rc, top_level, err = run_git(repo, ["rev-parse", "--show-toplevel"])
    if rc != 0:
        raise RuntimeError(f"Not a git repository: {err or repo}")

    repo_root = Path(top_level)
    _, branch, _ = run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    _, head_sha, _ = run_git(repo_root, ["rev-parse", "--short", "HEAD"])
    _, status_raw, _ = run_git(repo_root, ["status", "--porcelain=v1"])
    status = parse_status_porcelain(status_raw)

    _, staged_numstat, _ = run_git(repo_root, ["diff", "--cached", "--numstat"])
    _, unstaged_numstat, _ = run_git(repo_root, ["diff", "--numstat"])
    staged_stats = parse_numstat(staged_numstat)
    unstaged_stats = parse_numstat(unstaged_numstat)

    base_stats: list[dict[str, Any]] = []
    base_commits: list[str] = []
    if base:
        rc_base, base_numstat, _ = run_git(repo_root, ["diff", "--numstat", f"{base}...HEAD"])
        if rc_base == 0:
            base_stats = parse_numstat(base_numstat)
        rc_log, log_out, _ = run_git(
            repo_root,
            ["log", f"{base}..HEAD", f"-n{max_commits}", "--oneline"],
        )
        if rc_log == 0 and log_out:
            base_commits = log_out.splitlines()

    _, recent_log, _ = run_git(repo_root, ["log", f"-n{max_commits}", "--oneline"])
    recent_commits = recent_log.splitlines() if recent_log else []

    all_paths = sorted(
        set(
            status["staged"]
            + status["unstaged"]
            + status["untracked"]
            + [e["path"] for e in base_stats]
        )
    )
    risks = detect_risks(all_paths, staged_stats + unstaged_stats + base_stats)

    def trim(items: list[Any]) -> dict[str, Any]:
        return {
            "items": items[:max_files],
            "total": len(items),
            "truncated": max(0, len(items) - max_files),
        }

    return {
        "repo_name": repo_root.name,
        "branch": branch or "HEAD",
        "head": head_sha or "(no commits)",
        "base": base,
        "working_tree": {
            "staged": trim(staged_stats),
            "unstaged": trim(unstaged_stats),
            "untracked": trim(status["untracked"]),
        },
        "branch_diff": trim(base_stats) if base else None,
        "commits_since_base": base_commits if base else None,
        "recent_commits": recent_commits,
        "risks": risks,
    }


def render_markdown(data: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# Git Handoff Snapshot: `{data['repo_name']}`")
    lines.append("")
    lines.append(f"- **Branch**: `{data['branch']}` (`{data['head']}`)")
    if data["base"]:
        lines.append(f"- **Compared Against**: `{data['base']}`")
    lines.append("")

    def render_diff_section(title: str, section: dict[str, Any]) -> None:
        lines.append(f"## {title} ({section['total']})")
        if not section["items"]:
            lines.append("- None")
        else:
            for item in section["items"]:
                if isinstance(item, str):
                    lines.append(f"- `{item}`")
                elif item["binary"]:
                    lines.append(f"- `{item['path']}` (binary)")
                else:
                    lines.append(f"- `{item['path']}` (`+{item['added']}` / `-{item['deleted']}`)")
            if section["truncated"] > 0:
                lines.append(f"- ... and {section['truncated']} more file(s) truncated")
        lines.append("")

    wt = data["working_tree"]
    render_diff_section("Staged Changes", wt["staged"])
    render_diff_section("Unstaged Changes", wt["unstaged"])
    render_diff_section("Untracked Files", wt["untracked"])

    if data["branch_diff"] is not None:
        render_diff_section(f"Branch Diff vs `{data['base']}`", data["branch_diff"])

    lines.append("## Risk Flags")
    if not data["risks"]:
        lines.append("- None detected")
    else:
        for risk in data["risks"]:
            lines.append(f"- **[{risk['kind']}]** `{risk['path']}`: {risk['message']}")
    lines.append("")

    commits = data["commits_since_base"] if data["base"] else data["recent_commits"]
    commit_title = f"Commits Since `{data['base']}`" if data["base"] else "Recent Commits"
    lines.append(f"## {commit_title}")
    if not commits:
        lines.append("- None")
    else:
        for commit in commits:
            lines.append(f"- `{commit}`")

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Collect a token-budgeted Git snapshot for session handoffs and PR briefs."
    )
    parser.add_argument("--repo", default=".", help="Path to the Git repository (default: .)")
    parser.add_argument("--base", default=None, help="Base ref to diff HEAD against (e.g., main)")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--max-files", type=int, default=30, help="Max files per section (default: 30)")
    parser.add_argument("--max-commits", type=int, default=10, help="Max commits to list (default: 10)")
    args = parser.parse_args(argv)

    try:
        snapshot = collect_snapshot(
            repo=Path(args.repo).resolve(),
            base=args.base,
            max_files=max(1, args.max_files),
            max_commits=max(1, args.max_commits),
        )
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.format == "json":
        print(json.dumps(snapshot, indent=2))
    else:
        print(render_markdown(snapshot), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

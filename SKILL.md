---
name: diff-handoff-skill
description: Generate accurate session handoff notes or PR briefs from live Git state using a deterministic, token-budgeted collector script. Use when pausing a multi-session task, handing work to another engineer or agent, or summarizing staged/unstaged/branch changes before opening a PR.
compatibility: Requires Python 3.9+ and Git
metadata:
  author: veron-spec
  version: "1.0.0"
---

# Diff Handoff Skill

Turn live Git repository state into a concise, accurate **Session Handoff** or **PR Brief** without hallucinating file paths or blowing up the context window.

## Workflow

### 1. Collect Deterministic Git Context
Run the bundled zero-dependency collector script against the target repository before writing any summary:

```bash
python scripts/collect_handoff.py --repo . --format markdown
```

Useful flags:
- `--base <ref>`: Compare `HEAD` against a base branch (e.g., `--base main`) for PR briefs.
- `--format json`: Emit machine-readable JSON when you want to inspect fields programmatically.
- `--max-files <N>`: Cap listed files per section (default: `30`) to keep output within a tight token budget.

### 2. Inspect Risk Flags First
Check the **Risk Flags** section returned by the script before drafting prose:
- **Sensitive files** (`.env`, private keys, credentials): Warn immediately and verify they are not staged or tracked.
- **Large diffs or lockfiles**: Note generated files separately so reviewers focus on hand-written logic.
- **Uncommitted / untracked work**: Clearly distinguish committed branch progress from local work-in-progress.

### 3. Draft the Handoff or PR Brief
Follow the structure in `references/handoff-template.md`:
1. **Goal & Current State**: One-paragraph summary of what changed and whether work is complete or in progress.
2. **Verified Changes**: Group modified files by area using only paths reported by `collect_handoff.py`.
3. **Risks & Open Questions**: Surface every risk flag and any unverified edge cases.
4. **Next Concrete Steps**: List exact commands or files the next session/reviewer should touch first.

## Guardrails
- Never invent file names, commit hashes, or test results not observed in tool output.
- Never print contents of `.env` or secret files into handoff notes.
- Keep the final handoff concise enough to be read in under 60 seconds.

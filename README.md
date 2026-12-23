# diff-handoff-skill

An Agent Skill (`SKILL.md`) paired with a zero-dependency Python collector that turns live Git state into accurate, token-budgeted **Session Handoff Notes** and **PR Briefs**.

## Why This Exists
Pure-prose handoff skills often miss untracked files, skip risky changes (like `.env` files or lockfile churn), or hallucinate file paths when context gets long. `diff-handoff-skill` pairs a concise `SKILL.md` workflow with a deterministic Python script (`scripts/collect_handoff.py`) so every summary is grounded in real Git output.

## Features
- **Zero dependencies**: Uses only Python 3.9+ standard library and `git`.
- **Token-budgeted**: Caps file lists (`--max-files`) and commits (`--max-commits`) with explicit truncation counts.
- **Built-in risk flags**: Automatically highlights sensitive files (`.env`, keys), lockfiles, binary changes, and large diffs.
- **Dual output**: Supports both `--format markdown` (human/LLM ready) and `--format json` (automation ready).

## Quick Start

Install into your agent's skills directory (for example `.agents/skills/diff-handoff-skill/`), or run the collector directly:

```bash
python scripts/collect_handoff.py --repo . --format markdown
python scripts/collect_handoff.py --repo . --base main --format json
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Project Layout

```text
diff-handoff-skill/
├── SKILL.md                      # Agent Skill definition and workflow
├── scripts/
│   └── collect_handoff.py        # Deterministic Git snapshot collector
├── references/
│   └── handoff-template.md       # Structured handoff / PR brief template
└── tests/
    └── test_collect_handoff.py   # End-to-end tests on temporary Git repos
```

## License
MIT

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "collect_handoff.py"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )


class CollectHandoffTests(unittest.TestCase):
    def test_collects_status_risks_and_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init")
            git(repo, "config", "user.name", "Test User")
            git(repo, "config", "user.email", "test@example.com")

            (repo / "app.py").write_text("print('hello')\n", encoding="utf-8")
            git(repo, "add", "app.py")
            git(repo, "commit", "-m", "feat: initial commit")

            # Staged change
            (repo / "app.py").write_text("print('hello world')\n", encoding="utf-8")
            git(repo, "add", "app.py")

            # Unstaged change + sensitive untracked file + extra untracked files
            (repo / "app.py").write_text("print('hello world!')\n", encoding="utf-8")
            (repo / ".env.local").write_text("SECRET=placeholder\n", encoding="utf-8")
            (repo / "notes.md").write_text("draft\n", encoding="utf-8")
            (repo / "extra.txt").write_text("extra\n", encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--repo",
                    str(repo),
                    "--format",
                    "json",
                    "--max-files",
                    "2",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            payload = json.loads(proc.stdout)

            self.assertEqual(payload["working_tree"]["staged"]["total"], 1)
            self.assertEqual(payload["working_tree"]["unstaged"]["total"], 1)
            self.assertEqual(payload["working_tree"]["untracked"]["total"], 3)
            self.assertEqual(payload["working_tree"]["untracked"]["truncated"], 1)

            risk_kinds = {r["kind"] for r in payload["risks"]}
            self.assertIn("sensitive_file", risk_kinds)

    def test_markdown_output_renders_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init")
            git(repo, "config", "user.name", "Test User")
            git(repo, "config", "user.email", "test@example.com")
            (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
            git(repo, "add", "README.md")
            git(repo, "commit", "-m", "docs: add readme")

            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--repo", str(repo), "--format", "markdown"],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("# Git Handoff Snapshot:", proc.stdout)
            self.assertIn("## Risk Flags", proc.stdout)
            self.assertIn("## Recent Commits", proc.stdout)


if __name__ == "__main__":
    unittest.main()

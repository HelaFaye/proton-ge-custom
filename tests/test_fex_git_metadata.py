#!/usr/bin/env python3
"""Regression test for FEX source version metadata in tagless submodule checkouts."""

from pathlib import Path
import subprocess
import tempfile
import unittest


class FexGitMetadataTests(unittest.TestCase):
    def test_both_fex_source_rules_use_tagless_safe_describe(self):
        makefile = Path(__file__).resolve().parents[1] / "Makefile.in"
        source = makefile.read_text(encoding="utf-8")
        commands = [
            line.strip()
            for line in source.splitlines()
            if "git -C $(SRCDIR)/FEX describe" in line
        ]
        self.assertEqual(len(commands), 2)
        for command in commands:
            self.assertIn("describe --tags --abbrev=7 --always", command)

    def test_git_describe_falls_back_to_commit_id_without_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory)
            subprocess.run(
                ["git", "init", "--quiet", str(repository)],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "-C", str(repository), "config", "user.name", "CI Test"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(repository), "config", "user.email", "ci@example.invalid"],
                check=True,
            )
            (repository / "source.txt").write_text("FEX source fixture\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repository), "add", "source.txt"], check=True)
            subprocess.run(
                ["git", "-C", str(repository), "commit", "--quiet", "-m", "tagless source"],
                check=True,
                capture_output=True,
                text=True,
            )

            described = subprocess.run(
                ["git", "-C", str(repository), "describe", "--tags", "--abbrev=7", "--always"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            commit = subprocess.run(
                ["git", "-C", str(repository), "rev-parse", "--short=7", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()

            self.assertEqual(described, commit)
            self.assertRegex(described, r"^[0-9a-f]{7,}$")


if __name__ == "__main__":
    unittest.main(verbosity=2)

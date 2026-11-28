#!/usr/bin/env python3
"""Tests for updating an existing generated recipe branch."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_recipe_branch import prepare_recipe_branch


class RecipeBranchUpdateTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.remote = self.root / "origin.git"
        self.source = self.root / "source"
        self.branch = self.root / "recipe-branch"
        self.run_git("init", "--bare", "--initial-branch=main", str(self.remote))
        self.run_git("clone", str(self.remote), str(self.source))
        self.configure(self.source)
        self.write(self.source, "mkdocs.yml", "nav:\n  - Old Sauce\n")
        self.write(self.source, "docs/authors.md", "- By Old Author\n")
        self.commit(self.source, "base")
        self.run_git("push", "origin", "main", cwd=self.source)
        self.run_git("clone", str(self.remote), str(self.branch))
        self.configure(self.branch)
        self.run_git("switch", "-c", "website-recipe-501", cwd=self.branch)
        self.write(self.branch, "mkdocs.yml", "nav:\n  - Old Sauce\n  - Previous Sauce\n")
        self.write(self.branch, "docs/authors.md", "- By Old Author\n- By Previous Author\n")
        self.write(self.branch, "docs/recipes/sauces/previous_sauce.md", "# Previous Sauce\n")
        self.commit(self.branch, "previous draft")
        self.run_git("push", "-u", "origin", "website-recipe-501", cwd=self.branch)
        self.write(self.source, "mkdocs.yml", "nav:\n  - New Sauce\n")
        self.write(self.source, "docs/authors.md", "- By New Author\n")
        self.write(self.source, "docs/recipes/sauces/new_sauce.md", "# New Sauce\n")

    def run_git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)

    def configure(self, repo):
        self.run_git("config", "user.name", "Recipe Test", cwd=repo)
        self.run_git("config", "user.email", "recipe-test@example.test", cwd=repo)

    def write(self, repo, relative, content):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def commit(self, repo, message):
        self.run_git("add", "--all", cwd=repo)
        self.run_git("commit", "-m", message, cwd=repo)

    def test_reprocessing_replaces_old_recipe_files_on_the_existing_branch(self):
        prepare_recipe_branch(
            branch_dir=self.branch,
            source_dir=self.source,
            base_ref="origin/main",
            recipe_path="docs/recipes/sauces/new_sauce.md",
        )
        self.assertFalse((self.branch / "docs/recipes/sauces/previous_sauce.md").exists())
        self.assertEqual((self.branch / "docs/recipes/sauces/new_sauce.md").read_text(), "# New Sauce\n")
        self.assertEqual((self.branch / "mkdocs.yml").read_text(), "nav:\n  - New Sauce\n")
        self.assertEqual((self.branch / "docs/authors.md").read_text(), "- By New Author\n")
        staged = self.run_git("diff", "--cached", "--name-status", cwd=self.branch).stdout.splitlines()
        self.assertEqual(staged, [
            "M\tdocs/authors.md",
            "A\tdocs/recipes/sauces/new_sauce.md",
            "D\tdocs/recipes/sauces/previous_sauce.md",
            "M\tmkdocs.yml",
        ])

    def test_reprocessing_refuses_to_replace_unrelated_branch_changes(self):
        self.write(self.branch, "README.md", "Unrelated work\n")
        self.commit(self.branch, "unrelated branch change")
        with self.assertRaisesRegex(RuntimeError, "outside generated recipe files"):
            prepare_recipe_branch(
                branch_dir=self.branch,
                source_dir=self.source,
                base_ref="origin/main",
                recipe_path="docs/recipes/sauces/new_sauce.md",
            )
        self.assertEqual((self.branch / "README.md").read_text(), "Unrelated work\n")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests the command order for publishing a generated recipe."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "auto_publish_recipe.sh"


class AutoPublishTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "commands.log"
        self.log.touch()
        gh = self.bin / "gh"
        gh.write_text("""#!/usr/bin/env bash
set -eu
printf 'gh %s\\n' "$*" >> "$GH_LOG"
if [[ "${FAKE_GH_FAIL:-}" == merge && "$*" == *"pr merge"* ]]; then exit 17; fi
case "$*" in
  *"api /repos/"*) printf '%s\\n' "$TEST_HEAD_SHA" ;;
  *"run list --workflow tests.yml"*) printf '41\\n' ;;
  *"run list --workflow build.yml"*) printf '42\\n' ;;
esac
""", encoding="utf-8")
        gh.chmod(0o755)

    def run_publish(self, **extra):
        env = os.environ.copy()
        env.update({
            "PATH": f"{self.bin}{os.pathsep}{env['PATH']}",
            "GH_LOG": str(self.log),
            "GH_TOKEN": "synthetic-token",
            "GITHUB_REPOSITORY": "masonrecipes/masonrecipes.github.io",
            "PR_URL": "https://github.com/masonrecipes/masonrecipes.github.io/pull/501",
            "ISSUE_NUMBER": "501",
            "RECIPE_BRANCH": "website-recipe-501",
            "PUBLISH_ID": "501-9001",
            "TEST_HEAD_SHA": "a" * 40,
            "POLL_SECONDS": "0",
            "POLL_ATTEMPTS": "1",
        })
        env.update(extra)
        return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)

    def test_tests_and_merge_precede_pages_publish_and_issue_close(self):
        result = self.run_publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = self.log.read_text(encoding="utf-8").splitlines()
        self.assertLess(next(i for i, c in enumerate(commands) if "workflow run tests.yml" in c),
                        next(i for i, c in enumerate(commands) if "pr merge" in c))
        self.assertLess(next(i for i, c in enumerate(commands) if "pr merge" in c),
                        next(i for i, c in enumerate(commands) if "workflow run build.yml" in c))
        self.assertLess(next(i for i, c in enumerate(commands) if "run watch 42" in c),
                        next(i for i, c in enumerate(commands) if "issue close" in c))
        self.assertFalse(any("--admin" in c for c in commands))

    def test_failed_protected_merge_does_not_dispatch_pages_or_close_issue(self):
        result = self.run_publish(FAKE_GH_FAIL="merge")
        self.assertNotEqual(result.returncode, 0)
        commands = self.log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(any("pr merge" in c for c in commands))
        self.assertFalse(any("workflow run build.yml" in c for c in commands))
        self.assertFalse(any("issue close" in c for c in commands))

    def test_retry_after_merge_only_restarts_pages_publish(self):
        result = self.run_publish(ALREADY_MERGED="true")
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = self.log.read_text(encoding="utf-8").splitlines()
        self.assertFalse(any("workflow run tests.yml" in c for c in commands))
        self.assertFalse(any("pr merge" in c for c in commands))
        self.assertTrue(any("workflow run build.yml" in c for c in commands))
        self.assertTrue(any("issue close" in c for c in commands))


if __name__ == "__main__":
    unittest.main()

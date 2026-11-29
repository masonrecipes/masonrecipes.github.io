#!/usr/bin/env python3
"""Exercise workflow commands against synthetic Git repositories and GitHub IO."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def workflow(name):
    return yaml.load((ROOT / "workflows" / name).read_text(), Loader=yaml.BaseLoader)


class SubmissionPublishingTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GH_TOKEN="synthetic-token", ISSUE_NUMBER="501", BRANCH="website-recipe-501",
                        BASE_BRANCH="main", AUTO_PUBLISH="true",
                        GITHUB_REPOSITORY="example/recipes")
        self.remote = self.root / "origin.git"
        self.repo = self.root / "recipe"
        self.git("init", "--bare", "--initial-branch=main", str(self.remote), cwd=self.root)
        self.git("clone", str(self.remote), str(self.repo), cwd=self.root)
        self.git("config", "user.name", "Recipe Test")
        self.git("config", "user.email", "recipe@example.test")
        (self.repo / "docs/recipes/sauces").mkdir(parents=True)
        (self.repo / "docs/authors.md").write_text("Original Author\n")
        (self.repo / "mkdocs.yml").write_text("Original Recipe\n")
        self.git("add", ".")
        self.git("commit", "-m", "Original recipe")
        self.git("push", "origin", "main")
        self.intake = self.root / "intake"
        self.intake.mkdir()
        (self.intake / "pr-title").write_text("Add recipe: New Sauce")
        self.output = self.root / "outputs"
        self.env.update(INTAKE_OUT_DIR=str(self.intake), GITHUB_OUTPUT=str(self.output))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        (self.bin / "python").symlink_to(sys.executable)
        gh = self.bin / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json
import os
import sys
args = sys.argv[1:]
with open(os.environ['GH_LOG'], 'a') as log:
    log.write(json.dumps(args) + '\\n')
if args == ['auth', 'setup-git']:
    sys.exit(0)
if args[:2] == ['pr', 'list']:
    sys.exit(0)
if args[:2] == ['pr', 'create']:
    print('https://github.com/example/recipes/pull/1')
    sys.exit(0)
if args[:2] == ['issue', 'comment']:
    sys.exit(0)
sys.exit('Unexpected GitHub operation: ' + repr(args))
""")
        gh.chmod(0o755)
        self.log = self.root / "gh.jsonl"
        self.env.update(PATH=f"{self.bin}{os.pathsep}{self.env['PATH']}", GH_LOG=str(self.log))
        self.steps = workflow("process_website_submission.yml")["jobs"]["draft-recipe"]["steps"]

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env,
                              check=True, capture_output=True, text=True).stdout.strip()

    def step(self, name, steps=None):
        return next(step for step in (steps or self.steps) if step.get("name") == name)

    def run_step(self, name, steps=None):
        return subprocess.run(["bash", "-e", "-o", "pipefail", "-c", self.step(name, steps)["run"]],
                              cwd=self.repo, env=self.env, capture_output=True, text=True)

    def generate(self):
        (self.repo / "docs/recipes/sauces/new_sauce.md").write_text("# New Sauce\n")
        (self.repo / "docs/authors.md").write_text("Original Author\nNew Author\n")
        (self.repo / "mkdocs.yml").write_text("Original Recipe\nNew Sauce\n")

    def test_trusted_recipe_commits_one_snapshot_without_a_branch_or_pr(self):
        self.generate()
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "main"), head)
        self.assertEqual(self.git("log", "--format=%H", "--max-count=1",
                                  "--grep=^Recipe-Submission: #501$", "HEAD"), head)
        self.assertEqual(self.git("--git-dir", str(self.remote), "branch", "--format=%(refname:short)"), "main")
        for path, expected in (("mkdocs.yml", "Original Recipe\nNew Sauce"),
                               ("docs/authors.md", "Original Author\nNew Author"),
                               ("docs/recipes/sauces/new_sauce.md", "# New Sauce")):
            self.assertEqual(self.git("--git-dir", str(self.remote), "show", f"main:{path}"), expected)
        self.assertEqual(self.output.read_text().strip(), f"recipe_commit={head}")
        self.assertEqual([json.loads(line) for line in self.log.read_text().splitlines()],
                         [["auth", "setup-git"]])

    def test_concurrent_submission_cannot_overwrite_newer_navigation_or_authors(self):
        self.generate()
        other = self.root / "other"
        self.git("clone", str(self.remote), str(other), cwd=self.root)
        self.git("config", "user.name", "Other Test", cwd=other)
        self.git("config", "user.email", "other@example.test", cwd=other)
        (other / "mkdocs.yml").write_text("Original Recipe\nOther Recipe\n")
        (other / "docs/authors.md").write_text("Original Author\nOther Author\n")
        self.git("add", ".", cwd=other)
        self.git("commit", "-m", "Another submission", cwd=other)
        self.git("push", "origin", "main", cwd=other)
        result = self.run_step("Commit generated recipe")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:mkdocs.yml"),
                         "Original Recipe\nOther Recipe")
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:docs/authors.md"),
                         "Original Author\nOther Author")
        self.assertFalse(self.output.exists())

    def test_retry_finds_prior_commit_and_retains_author_policy(self):
        self.generate()
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        head = self.git("rev-parse", "HEAD")
        policy_dir = self.repo / ".github/scripts"
        policy_dir.mkdir(parents=True)
        shutil.copyfile(ROOT / "scripts/recipe_publishing.py", policy_dir / "recipe_publishing.py")
        shutil.copyfile(ROOT / "recipe-auto-publish-users.txt", self.repo / ".github/recipe-auto-publish-users.txt")
        issue_path = self.root / "issue.json"
        self.env["ISSUE_EVENT_PATH"] = str(issue_path)
        for login, expected in (("masonrecipes", "true"), ("mpbeihl", "true"), ("another-user", "false")):
            with self.subTest(login=login):
                issue_path.write_text(json.dumps({"issue": {"user": {"login": login}}}))
                result = subprocess.run(["python3", str(policy_dir / "recipe_publishing.py"), str(issue_path)],
                                        env=self.env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)
        issue_path.write_text(json.dumps({"issue": {"user": {"login": "masonrecipes"}}}))
        self.output.write_text("")
        result = self.run_step("Find prior submission output")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(dict(line.split("=", 1) for line in self.output.read_text().splitlines()),
                         {"auto_publish": "true", "recipe_commit": head, "skip": "true"})

    def test_review_only_submission_retains_a_separate_branch(self):
        self.env["AUTO_PUBLISH"] = "false"
        original = self.git("rev-parse", "HEAD")
        self.generate()
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "main"), original)
        self.assertEqual(self.git("--git-dir", str(self.remote), "show",
                                  "website-recipe-501:docs/recipes/sauces/new_sauce.md"), "# New Sauce")

    def test_orphan_review_branch_can_open_its_missing_pull_request(self):
        result = self.run_step("Open review-only pull request")
        self.assertEqual(result.returncode, 0, result.stderr)
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual([args[:2] for args in operations],
                         [["pr", "list"], ["pr", "create"], ["issue", "comment"]])
        self.assertIn("website-recipe-501", operations[1])

    def test_push_and_dispatch_share_deployment_lock_and_freshness_check(self):
        build = workflow("build.yml")
        self.assertEqual(set(build["on"]), {"push", "workflow_dispatch"})
        self.assertEqual(build["concurrency"], {"group": "pages-deployment", "cancel-in-progress": "false"})
        job = build["jobs"]["build"]
        self.assertEqual(job["if"], "github.ref == 'refs/heads/main'")
        steps = job["steps"]
        self.assertEqual(steps[0]["with"]["ref"], "main")
        guard = self.step("Reject stale site snapshot", steps)
        deploy = self.step("Deploy to GitHub Pages", steps)
        self.assertNotIn("if", guard)
        self.assertNotIn("if", deploy)
        self.assertLess(steps.index(guard), steps.index(deploy))
        self.assertEqual(self.run_step("Reject stale site snapshot", steps).returncode, 0)
        self.git("commit", "--allow-empty", "-m", "Newer main")
        self.git("push", "origin", "main")
        self.git("checkout", "HEAD~1")
        result = self.run_step("Reject stale site snapshot", steps)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Main changed during the build", result.stderr)


if __name__ == "__main__":
    unittest.main()

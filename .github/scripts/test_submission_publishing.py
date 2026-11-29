#!/usr/bin/env python3
"""Exercise workflow commands against synthetic Git repositories and GitHub IO."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import shlex
from types import SimpleNamespace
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
if args[:2] == ['api', 'repos/example/recipes/issues/501']:
    print(os.environ['ISSUE_RESPONSE'])
    sys.exit(0)
if args[:2] == ['api', 'repos/example/recipes/branches/website-recipe-501']:
    print(os.environ['BRANCH_RESPONSE'])
    sys.exit(0)
if args == ['auth', 'setup-git']:
    sys.exit(0)
if args[:3] == ['workflow', 'run', 'process_website_submission.yml']:
    sys.exit(0)
if args[:2] == ['pr', 'list']:
    sys.exit(0)
if args[:2] == ['pr', 'create']:
    print('https://github.com/example/recipes/pull/1')
    sys.exit(0)
if args[:2] == ['pr', 'view']:
    print('1')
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

    def condition_enabled(self, step, skip="", reuse_branch="", failed=False):
        steps = SimpleNamespace(
            submission=SimpleNamespace(outputs=SimpleNamespace(skip=skip)),
            existing=SimpleNamespace(outputs=SimpleNamespace(skip="", auto_publish="true",
                                                             reuse_branch=reuse_branch)))
        expression = step.get("if", "True").replace("&&", " and ").replace("||", " or ")
        return eval(expression, {"__builtins__": {}}, {"steps": steps, "failure": lambda: failed})

    def test_closed_submission_events_finish_without_downstream_work(self):
        issue = {"number": 501, "state": "closed", "labels": [{"name": "recipe-submission"}]}
        self.env.update(RUNNER_TEMP=str(self.root), ISSUE_EVENT_PATH=str(self.root / "event.json"),
                        ISSUE_RESPONSE=json.dumps(issue))
        for event in ("opened", "labeled", "workflow_dispatch"):
            with self.subTest(event=event):
                self.output.write_text("")
                self.env["GITHUB_EVENT_NAME"] = "workflow_dispatch" if event == "workflow_dispatch" else "issues"
                self.env["GITHUB_EVENT_ACTION"] = event
                result = self.run_step("Load submission issue")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.output.read_text().strip(), "skip=true")
                self.assertFalse(Path(self.env["ISSUE_EVENT_PATH"]).exists())
                load_index = self.steps.index(self.step("Load submission issue"))
                for step in self.steps[load_index + 1:]:
                    self.assertFalse(self.condition_enabled(step, skip="true"), step["name"])
                self.assertFalse(self.condition_enabled(self.step("Comment on failure"),
                                                       skip="true", failed=True))
        operations = [json.loads(line)[:2] for line in self.log.read_text().splitlines()]
        self.assertEqual(operations, [["api", "repos/example/recipes/issues/501"]] * 3)

    def test_open_labeled_submission_still_enters_the_drafting_path(self):
        issue = {"number": 501, "state": "open", "labels": [{"name": "recipe-submission"}]}
        self.env.update(RUNNER_TEMP=str(self.root), ISSUE_EVENT_PATH=str(self.root / "event.json"),
                        ISSUE_RESPONSE=json.dumps(issue))
        result = self.run_step("Load submission issue")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(Path(self.env["ISSUE_EVENT_PATH"]).read_text()), {"issue": issue})
        for name in ("Set up Python", "Find prior submission output", "Draft recipe with the model",
                     "Commit generated recipe", "Build recipe branch", "Run trusted publisher tests",
                     "Open recipe pull request", "Publish trusted recipe"):
            self.assertTrue(self.condition_enabled(self.step(name)), name)
        self.assertTrue(self.condition_enabled(self.step("Comment on failure"), failed=True))

    def test_trusted_retry_reuses_an_existing_submission_branch(self):
        self.generate()
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        head = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        scripts = self.repo / ".github/scripts"
        scripts.mkdir(parents=True)
        shutil.copyfile(ROOT / "scripts/recipe_publishing.py", scripts / "recipe_publishing.py")
        event = self.root / "event.json"
        event.write_text(json.dumps({"issue": {"user": {"login": "masonrecipes"}}}))
        self.env.update(RUNNER_TEMP=str(self.root), ISSUE_EVENT_PATH=str(event),
                        ISSUE_RESPONSE=json.dumps({"number": 501, "state": "open",
                                                  "labels": [{"name": "recipe-submission"}]}),
                        BRANCH_RESPONSE=json.dumps({"commit": {"sha": head}}))
        self.output.write_text("")
        result = self.run_step("Find prior submission output")
        self.assertEqual(result.returncode, 0, result.stderr)
        outputs = dict(line.split("=", 1) for line in self.output.read_text().splitlines())
        self.assertEqual(outputs, {"auto_publish": "true", "recipe_commit": head, "reuse_branch": "true"})
        self.assertFalse(self.condition_enabled(self.step("Draft recipe with the model"), reuse_branch="true"))
        self.assertTrue(self.condition_enabled(self.step("Check out existing recipe branch"), reuse_branch="true"))
        self.assertFalse(self.condition_enabled(self.step("Commit generated recipe"), reuse_branch="true"))
        self.assertTrue(self.condition_enabled(self.step("Publish trusted recipe"), reuse_branch="true"))

    def test_unlabeled_open_issue_remains_an_error(self):
        self.env.update(RUNNER_TEMP=str(self.root), ISSUE_EVENT_PATH=str(self.root / "event.json"),
                        ISSUE_RESPONSE=json.dumps({"number": 501, "state": "open", "labels": []}))
        result = self.run_step("Load submission issue")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())
        self.assertTrue(self.condition_enabled(self.step("Comment on failure"), failed=True))

    def generate(self):
        (self.repo / "docs/recipes/sauces/new_sauce.md").write_text("# New Sauce\n")
        (self.repo / "docs/authors.md").write_text("Original Author\nNew Author\n")
        (self.repo / "mkdocs.yml").write_text("Original Recipe\nNew Sauce\n")

    def test_trusted_recipe_commits_to_its_own_branch_without_writing_main(self):
        self.generate()
        original = self.git("rev-parse", "HEAD")
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "main"), original)
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "website-recipe-501"), head)
        self.assertEqual(self.git("log", "--format=%H", "--max-count=1",
                                  "--grep=^Recipe-Submission: #501$", "HEAD"), head)
        self.assertEqual(self.git("--git-dir", str(self.remote), "branch", "--format=%(refname:short)"),
                         "main\nwebsite-recipe-501")
        for path, expected in (("mkdocs.yml", "Original Recipe\nNew Sauce"),
                               ("docs/authors.md", "Original Author\nNew Author"),
                               ("docs/recipes/sauces/new_sauce.md", "# New Sauce")):
            self.assertEqual(self.git("--git-dir", str(self.remote), "show", f"website-recipe-501:{path}"), expected)
        self.assertEqual(self.output.read_text().strip(), f"recipe_commit={head}")
        self.assertEqual([json.loads(line) for line in self.log.read_text().splitlines()],
                         [["auth", "setup-git"]])

    def test_concurrent_main_change_keeps_generated_recipe_on_branch(self):
        self.generate()
        other = self.root / "other"
        self.git("clone", str(self.remote), str(other), cwd=self.root)
        self.git("config", "user.name", "Other Test", cwd=other)
        self.git("config", "user.email", "other@example.test", cwd=other)
        (other / "docs/other.md").write_text("Other change\n")
        self.git("add", ".", cwd=other)
        self.git("commit", "-m", "Another submission", cwd=other)
        self.git("push", "origin", "main", cwd=other)
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_step("Refresh recipe branch")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:mkdocs.yml"),
                         "Original Recipe")
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:docs/other.md"),
                         "Other change")
        self.assertIn("New Sauce", self.git("--git-dir", str(self.remote),
                                           "show", "website-recipe-501:mkdocs.yml"))
        self.assertEqual(self.git("--git-dir", str(self.remote), "show",
                                  "website-recipe-501:docs/other.md"), "Other change")
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(operations, [["auth", "setup-git"], ["auth", "setup-git"]])
        submission = workflow("process_website_submission.yml")
        self.assertEqual(submission["concurrency"],
                         {"group": "recipe-submissions", "queue": "max", "cancel-in-progress": "false"})
        self.assertEqual(self.steps[0]["with"]["ref"], "main")
        self.assertTrue(self.condition_enabled(self.step("Publish trusted recipe")))

    def test_push_refusal_without_main_change_is_a_real_failure(self):
        self.generate()
        hook = self.remote / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        result = self.run_step("Commit generated recipe")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(operations, [["auth", "setup-git"]])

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

    def test_orphan_recipe_branch_can_open_its_missing_pull_request(self):
        result = self.run_step("Open recipe pull request")
        self.assertEqual(result.returncode, 0, result.stderr)
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual([args[:2] for args in operations],
                         [["pr", "list"], ["pr", "create"], ["pr", "view"]])
        self.assertIn("website-recipe-501", operations[1])

    def prepare_build(self):
        project = ROOT.parent
        for relative in ("scripts/format-recipes.sh", ".github/scripts/format_recipes.py",
                         ".github/scripts/recipe_style.py", "submit-worker/recipe-style.json"):
            target = self.repo / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(project / relative, target)
        self.git("add", ".")
        self.git("commit", "-m", "Build tooling")
        self.git("push", "origin", "main")
        pip = self.bin / "pip"
        pip.write_text("#!/bin/sh\nexit 0\n")
        pip.chmod(0o755)
        zensical = self.bin / "zensical"
        zensical.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
import subprocess
source = Path('mkdocs.yml').read_text()
with open(os.environ['BUILD_LOG'], 'a') as log:
    log.write(source)
site = Path('site')
site.mkdir(exist_ok=True)
(site / 'index.html').write_text(source)
other = os.environ.get('OTHER_CHECKOUT')
marker = Path(os.environ['BUILD_LOG'] + '.advanced')
if other and not marker.exists():
    marker.touch()
    subprocess.run(['git', 'push', 'origin', 'main'], cwd=other, check=True)
""")
        zensical.chmod(0o755)
        self.env["BUILD_LOG"] = str(self.root / "build.log")

    def test_push_and_dispatch_share_a_retained_queue_and_build_latest_main(self):
        self.prepare_build()
        build = workflow("build.yml")
        self.assertEqual(set(build["on"]), {"push", "workflow_dispatch"})
        self.assertEqual(build["concurrency"],
                         {"group": "pages-deployment", "queue": "max", "cancel-in-progress": "false"})
        job = build["jobs"]["build"]
        self.assertEqual(job["if"], "github.ref == 'refs/heads/main'")
        steps = job["steps"]
        self.assertEqual(steps[0]["with"]["ref"], "main")
        guard = self.step("Build current site snapshot", steps)
        deploy = self.step("Deploy to GitHub Pages", steps)
        self.assertNotIn("if", guard)
        self.assertNotIn("if", deploy)
        self.assertLess(steps.index(guard), steps.index(deploy))
        (self.repo / "mkdocs.yml").write_text("Latest Recipe\n")
        self.git("add", ".")
        self.git("commit", "-m", "Newer main")
        self.git("push", "origin", "main")
        self.git("checkout", "HEAD~1")
        result = self.run_step("Build current site snapshot", steps)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.repo / "site/index.html").read_text(), "Latest Recipe\n")
        self.assertTrue((self.repo / "site/.nojekyll").exists())

    def test_build_success_requires_the_actual_pages_deployment(self):
        build = workflow("build.yml")
        self.assertEqual(build["permissions"]["deployments"], "read")
        self.assertEqual(build["permissions"]["pages"], "write")
        steps = build["jobs"]["build"]["steps"]
        deploy = self.step("Deploy to GitHub Pages", steps)
        wait = self.step("Wait for Pages deployment", steps)
        self.assertGreater(steps.index(wait), steps.index(deploy))
        self.assertEqual(shlex.split(wait["run"]), ["bash", ".github/scripts/wait_for_pages_deployment.sh"])
        self.assertNotIn("if", wait)
        self.assertNotIn("continue-on-error", wait)

    def test_main_advancing_during_build_is_rebuilt_without_manual_recovery(self):
        self.prepare_build()
        other = self.root / "other"
        self.git("clone", str(self.remote), str(other), cwd=self.root)
        self.git("config", "user.name", "Other Test", cwd=other)
        self.git("config", "user.email", "other@example.test", cwd=other)
        (other / "mkdocs.yml").write_text("Latest Recipe\n")
        self.git("add", ".", cwd=other)
        self.git("commit", "-m", "Newer main", cwd=other)
        self.env["OTHER_CHECKOUT"] = str(other)
        steps = workflow("build.yml")["jobs"]["build"]["steps"]
        result = self.run_step("Build current site snapshot", steps)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.repo / "site/index.html").read_text(), "Latest Recipe\n")
        self.assertEqual(Path(self.env["BUILD_LOG"]).read_text(), "Original Recipe\nLatest Recipe\n")
        self.assertEqual(self.git("rev-parse", "HEAD"),
                         self.git("--git-dir", str(self.remote), "rev-parse", "main"))


if __name__ == "__main__":
    unittest.main()

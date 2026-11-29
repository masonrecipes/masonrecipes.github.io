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
                        PYTHONDONTWRITEBYTECODE="1",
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
        self.env.update(INTAKE_OUT_DIR=str(self.intake), GITHUB_OUTPUT=str(self.output),
                        RUNNER_TEMP=str(self.root), PR_BODY_PATH=str(self.root / "published-pr-body.md"))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        (self.bin / "python").symlink_to(sys.executable)
        gh = self.bin / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path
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
    print(os.environ.get('EXISTING_PR_URL', ''))
    sys.exit(0)
if args[:2] in (['pr', 'create'], ['pr', 'edit']):
    body = Path(args[args.index('--body-file') + 1]).read_text()
    Path(os.environ['PR_BODY_PATH']).write_text(body)
    print('https://github.com/example/recipes/pull/1')
    sys.exit(0)
if args[:2] == ['pr', 'view']:
    print(os.environ['EXISTING_PR_BODY'] if args[args.index('--json') + 1] == 'body' else '1')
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

    def condition_enabled(self, step, skip="", reuse_branch="", failed=False,
                          existing_skip="", auto_publish="true"):
        steps = SimpleNamespace(
            submission=SimpleNamespace(outputs=SimpleNamespace(skip=skip)),
            existing=SimpleNamespace(outputs=SimpleNamespace(skip=existing_skip, auto_publish=auto_publish,
                                                             reuse_branch=reuse_branch)))
        expression = step.get("if", "True").replace("&&", " and ").replace("||", " or ")
        if "failure()" not in expression:
            expression = f"success() and ({expression})"
        return eval(expression, {"__builtins__": {}},
                    {"steps": steps, "failure": lambda: failed, "success": lambda: not failed})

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

    def prepare_refresh(self, include_refresh=True):
        scripts = self.repo / ".github/scripts"
        scripts.mkdir(parents=True)
        for name in ("refresh_recipe_branch.py", "website_recipe.py", "update_mkdocs.py",
                     "create_recipe.py", "link_import.py", "recipe_style.py"):
            if name == "refresh_recipe_branch.py" and not include_refresh:
                continue
            shutil.copyfile(ROOT / "scripts" / name, scripts / name)
        style = self.repo / "submit-worker"
        style.mkdir()
        shutil.copyfile(ROOT.parent / "submit-worker/recipe-style.json", style / "recipe-style.json")
        (self.repo / "docs/recipes/breakfast").mkdir()
        (self.repo / "docs/recipes/breakfast/apple_pancakes.md").write_text("# Apple Pancakes\n")
        (self.repo / "docs/recipes/breakfast/waffles.md").write_text("# Waffles\n")
        (self.repo / "mkdocs.yml").write_text(
            "site_name: Recipes\nnav:\n  - Recipes:\n    - Breakfast:\n"
            "      - Apple Pancakes: recipes/breakfast/apple_pancakes.md\n"
            "      - Waffles: recipes/breakfast/waffles.md\n")
        (self.repo / "docs/authors.md").write_text(
            '# Authors\n\n<!-- material/tags {\n  include: [\n    "By Original Author",\n  ]\n} -->\n')
        self.git("add", ".")
        self.git("commit", "-m", "Recipe indexes and refresh tooling")
        self.git("push", "origin", "main")

    def test_trusted_retry_publishes_both_recipes_after_shared_index_contention(self):
        self.prepare_refresh(include_refresh=False)
        banana = self.repo / "docs/recipes/breakfast/banana_pancakes.md"
        banana.write_text('---\nauthor: "Banana Cook"\n---\n\n# Banana Pancakes\n')
        nav = self.repo / "mkdocs.yml"
        nav.write_text(nav.read_text().replace(
            "      - Waffles:", "      - Banana Pancakes: recipes/breakfast/banana_pancakes.md\n      - Waffles:"))
        authors = self.repo / "docs/authors.md"
        authors.write_text(authors.read_text().replace('    "By Original Author",',
                                                     '    "By Banana Cook",\n    "By Original Author",'))
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        recipe_head = self.git("rev-parse", "HEAD")
        other = self.root / "other"
        self.git("clone", str(self.remote), str(other), cwd=self.root)
        self.git("config", "user.name", "Other Test", cwd=other)
        self.git("config", "user.email", "other@example.test", cwd=other)
        shutil.copyfile(ROOT / "scripts/refresh_recipe_branch.py", other / ".github/scripts/refresh_recipe_branch.py")
        (other / "docs/recipes/breakfast/blueberry_pancakes.md").write_text(
            '---\nauthor: "Blueberry Cook"\n---\n\n# Blueberry Pancakes\n')
        other_nav = other / "mkdocs.yml"
        other_nav.write_text(other_nav.read_text().replace("site_name: Recipes", "site_name: Current Recipes").replace(
            "      - Waffles:", "      - Blueberry Pancakes: recipes/breakfast/blueberry_pancakes.md\n      - Waffles:"))
        other_authors = other / "docs/authors.md"
        other_authors.write_text(other_authors.read_text().replace('    "By Original Author",',
                                                                 '    "By Blueberry Cook",\n    "By Original Author",'))
        (other / "docs/other.md").write_text("Other change\n")
        self.git("add", ".", cwd=other)
        self.git("commit", "-m", "Another submission", cwd=other)
        self.git("push", "origin", "main", cwd=other)
        current_main = self.git("rev-parse", "HEAD", cwd=other)
        self.git("switch", "main")
        self.git("branch", "--move", "website-recipe-501", "previous-attempt")
        result = self.run_step("Check out existing recipe branch")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_step("Refresh recipe branch")
        self.assertEqual(result.returncode, 0, result.stderr)
        refreshed = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("rev-parse", "HEAD^1"), recipe_head)
        self.assertEqual(self.git("rev-parse", "HEAD^2"), current_main)
        result = self.run_step("Refresh recipe branch")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), refreshed)
        self.env.update(EXISTING_PR_URL="https://github.com/example/recipes/pull/1",
                        EXISTING_PR_BODY="Recipe submission #501")
        result = self.run_step("Open recipe pull request")
        self.assertEqual(result.returncode, 0, result.stderr)
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertFalse(any(args[:2] == ["pr", "create"] for args in operations))
        self.git("fetch", "origin", "website-recipe-501", cwd=other)
        self.git("merge", "--ff-only", "origin/website-recipe-501", cwd=other)
        self.git("push", "origin", "main", cwd=other)
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:mkdocs.yml"),
                         "site_name: Current Recipes\nnav:\n  - Recipes:\n    - Breakfast:\n"
                         "      - Apple Pancakes: recipes/breakfast/apple_pancakes.md\n"
                         "      - Banana Pancakes: recipes/breakfast/banana_pancakes.md\n"
                         "      - Blueberry Pancakes: recipes/breakfast/blueberry_pancakes.md\n"
                         "      - Waffles: recipes/breakfast/waffles.md")
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:docs/authors.md"),
                         '# Authors\n\n<!-- material/tags {\n  include: [\n    "By Banana Cook",\n'
                         '    "By Blueberry Cook",\n    "By Original Author",\n  ]\n} -->')
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:docs/other.md"), "Other change")
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:" + str(banana.relative_to(self.repo))),
                         '---\nauthor: "Banana Cook"\n---\n\n# Banana Pancakes')
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:docs/recipes/breakfast/blueberry_pancakes.md"),
                         '---\nauthor: "Blueberry Cook"\n---\n\n# Blueberry Pancakes')

    def test_refresh_without_new_main_keeps_recipe_commit(self):
        self.prepare_refresh()
        (self.repo / "docs/recipes/breakfast/banana_pancakes.md").write_text(
            '---\nauthor: "Original Author"\n---\n\n# Banana Pancakes\n')
        nav = self.repo / "mkdocs.yml"
        nav.write_text(nav.read_text().replace(
            "      - Waffles:", "      - Banana Pancakes: recipes/breakfast/banana_pancakes.md\n      - Waffles:"))
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        head = self.git("rev-parse", "HEAD")
        result = self.run_step("Refresh recipe branch")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_refresh_preserves_main_updates_without_adding_an_author(self):
        self.prepare_refresh()
        original_authors = (self.repo / "docs/authors.md").read_text()
        page = self.repo / "docs/recipes/breakfast/crêpes.md"
        page.write_text('---\nauthor:\n---\n\n# Crêpes\n')
        nav = self.repo / "mkdocs.yml"
        nav.write_text(nav.read_text().replace(
            "      - Waffles:", "      - Crêpes: recipes/breakfast/crêpes.md\n      - Waffles:"))
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.git("switch", "main")
        (self.repo / "docs/other.md").write_text("Current main content\n")
        self.git("add", ".")
        self.git("commit", "-m", "Unrelated main update")
        self.git("push", "origin", "main")
        self.git("switch", "website-recipe-501")
        result = self.run_step("Refresh recipe branch")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.repo / "docs/other.md").read_text(), "Current main content\n")
        self.assertEqual((self.repo / "docs/authors.md").read_text(), original_authors)
        navigation = yaml.safe_load(nav.read_text())["nav"][0]["Recipes"][0]["Breakfast"]
        self.assertEqual(navigation, [{"Apple Pancakes": "recipes/breakfast/apple_pancakes.md"},
                                      {"Crêpes": "recipes/breakfast/crêpes.md"},
                                      {"Waffles": "recipes/breakfast/waffles.md"}])

    def test_refresh_does_not_resolve_conflicts_outside_generated_indexes(self):
        self.prepare_refresh()
        shared = self.repo / "docs/shared.md"
        shared.write_text("Original content\n")
        self.git("add", ".")
        self.git("commit", "-m", "Original shared page")
        self.git("push", "origin", "main")
        page = self.repo / "docs/recipes/breakfast/banana_pancakes.md"
        page.write_text('---\nauthor: "Original Author"\n---\n\n# Banana Pancakes\n')
        nav = self.repo / "mkdocs.yml"
        nav.write_text(nav.read_text().replace(
            "      - Waffles:", "      - Banana Pancakes: recipes/breakfast/banana_pancakes.md\n      - Waffles:"))
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        shared.write_text("Submission branch content\n")
        self.git("add", ".")
        self.git("commit", "-m", "Edit shared page on recipe branch")
        self.git("push", "origin", "website-recipe-501")
        head = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        shared.write_text("Different main content\n")
        self.git("add", ".")
        self.git("commit", "-m", "Conflicting shared page")
        self.git("push", "origin", "main")
        self.git("switch", "website-recipe-501")
        self.output.write_text("")
        result = self.run_step("Refresh recipe branch")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("docs/shared.md",
                      self.git("diff", "--name-only", "--diff-filter=U").splitlines())
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "website-recipe-501"), head)
        self.assertEqual(self.output.read_text(), "")

    def assert_duplicate_retry_rejected(self, folder, category, published_recipe=None):
        self.prepare_refresh()
        page = self.repo / "docs/recipes/breakfast/banana_pancakes.md"
        recipe = '---\nauthor: "Original Author"\n---\n\n# Banana Pancakes\n'
        page.write_text(recipe)
        nav = self.repo / "mkdocs.yml"
        nav.write_text(nav.read_text().replace(
            "      - Waffles:", "      - Banana Pancakes: recipes/breakfast/banana_pancakes.md\n      - Waffles:"))
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        branch_head = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        published = self.repo / "docs/recipes" / folder / page.name
        published.parent.mkdir(parents=True, exist_ok=True)
        published.write_text(recipe if published_recipe is None else published_recipe)
        if category == "Breakfast":
            nav.write_text(nav.read_text().replace(
                "      - Waffles:", "      - Banana Pancakes: recipes/breakfast/banana_pancakes.md\n      - Waffles:"))
        else:
            nav.write_text(nav.read_text() + f"    - {category}:\n      - Banana Pancakes: recipes/{folder}/{page.name}\n")
        self.git("add", ".")
        self.git("commit", "-m", "Publish the same recipe from another submission", "--trailer", "Recipe-Submission: #502")
        self.git("push", "origin", "main")
        published_head = self.git("rev-parse", "HEAD")
        published_nav = nav.read_text()
        published_authors = (self.repo / "docs/authors.md").read_text()
        self.git("switch", "website-recipe-501")
        branch_nav = nav.read_text()
        self.output.write_text("")
        result = self.run_step("Refresh recipe branch")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate-recipe", result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), branch_head)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(nav.read_text(), branch_nav)
        self.assertEqual(self.output.read_text(), "")
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "website-recipe-501"), branch_head)
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "main"), published_head)
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:mkdocs.yml"), published_nav.rstrip())
        self.assertEqual(self.git("--git-dir", str(self.remote), "show", "main:docs/authors.md"), published_authors.rstrip())

    def test_refresh_rejects_an_identical_recipe_published_from_another_issue(self):
        self.assert_duplicate_retry_rejected("breakfast", "Breakfast")

    def test_refresh_rejects_the_same_filename_published_in_another_category(self):
        self.assert_duplicate_retry_rejected("main_courses", "Main Courses", "# Another banana recipe\n")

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

    def test_trusted_pr_bodies_leave_issue_closure_to_deployment(self):
        generated = ("## Recipe submission\n\nPage: docs/recipes/sauces/new_sauce.md\n\n"
                     "Merging closes the issue. Closing this PR without merging leaves the issue open.\n\n"
                     "Closes #501\n")
        expected = ("## Recipe submission\n\nPage: docs/recipes/sauces/new_sauce.md\n\n"
                    "The issue closes after the Pages deployment succeeds.\n\n"
                    "Recipe submission #501\n")
        for mode in ("generated", "fallback", "reused"):
            with self.subTest(mode=mode):
                self.log.write_text("")
                body = self.intake / "pr-body.md"
                if mode == "generated":
                    body.write_text(generated)
                else:
                    body.unlink(missing_ok=True)
                self.env.update(EXISTING_PR_URL=("https://github.com/example/recipes/pull/1"
                                                 if mode == "reused" else ""),
                                EXISTING_PR_BODY=generated)
                result = self.run_step("Open recipe pull request")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(self.env["PR_BODY_PATH"]).read_text().rstrip(),
                                 expected.rstrip() if mode != "fallback" else
                                 "Recipe draft for review. Recipe submission #501.")
                operations = [json.loads(line) for line in self.log.read_text().splitlines()]
                writes = [args[:2] for args in operations if args[:2] in
                          (["pr", "create"], ["pr", "edit"])]
                self.assertEqual(writes, [["pr", "edit" if mode == "reused" else "create"]])

    def prepare_review_retry(self):
        self.prepare_refresh()
        self.prepare_build()
        scripts = self.repo / ".github/scripts"
        shutil.copyfile(ROOT / "scripts/recipe_publishing.py", scripts / "recipe_publishing.py")
        shutil.copyfile(ROOT / "recipe-auto-publish-users.txt", self.repo / ".github/recipe-auto-publish-users.txt")
        self.env["AUTO_PUBLISH"] = "false"
        (self.repo / "docs/recipes/breakfast/banana_pancakes.md").write_text("# Banana Pancakes\n")
        nav = self.repo / "mkdocs.yml"
        nav.write_text(nav.read_text().replace(
            "      - Waffles:", "      - Banana Pancakes: recipes/breakfast/banana_pancakes.md\n      - Waffles:"))
        result = self.run_step("Commit generated recipe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.git("switch", "main")
        self.git("branch", "--move", "website-recipe-501", "previous-attempt")
        event = self.root / "event.json"
        event.write_text(json.dumps({"issue": {"user": {"login": "another-user"}}}))
        self.env.update(ISSUE_EVENT_PATH=str(event), BRANCH_RESPONSE="{}", AUTO_PUBLISH="false")
        self.output.write_text("")
        result = self.run_step("Find prior submission output")
        self.assertEqual(result.returncode, 0, result.stderr)
        outputs = dict(line.split("=", 1) for line in self.output.read_text().splitlines())
        self.assertEqual(outputs, {"auto_publish": "false", "reuse_branch": "true"})
        return {"reuse_branch": outputs["reuse_branch"], "auto_publish": outputs["auto_publish"]}

    def assert_review_retry_ready(self, existing_pr=False):
        conditions = self.prepare_review_retry()
        if existing_pr:
            self.env["EXISTING_PR_URL"] = "https://github.com/example/recipes/pull/1"
        for name in ("Draft recipe with the model", "Commit generated recipe", "Run trusted publisher tests",
                     "Publish trusted recipe"):
            self.assertFalse(self.condition_enabled(self.step(name), **conditions), name)
        for name in ("Check out existing recipe branch", "Refresh recipe branch", "Build recipe branch"):
            self.assertTrue(self.condition_enabled(self.step(name), **conditions), name)
            result = self.run_step(name)
            self.assertEqual(result.returncode, 0, result.stderr)
        built = (self.repo / "site/index.html").read_text()
        navigation = yaml.safe_load(built)["nav"][0]["Recipes"][0]["Breakfast"]
        self.assertIn({"Banana Pancakes": "recipes/breakfast/banana_pancakes.md"}, navigation)
        self.assertFalse(self.condition_enabled(self.step("Open recipe pull request"), existing_skip="true"))
        self.assertTrue(self.condition_enabled(self.step("Open recipe pull request"), **conditions))
        self.output.write_text("")
        result = self.run_step("Open recipe pull request")
        self.assertEqual(result.returncode, 0, result.stderr)
        outputs = dict(line.split("=", 1) for line in self.output.read_text().splitlines())
        self.assertEqual(outputs["url"], "https://github.com/example/recipes/pull/1")
        if existing_pr:
            self.assertFalse(Path(self.env["PR_BODY_PATH"]).exists())
        else:
            self.assertEqual(Path(self.env["PR_BODY_PATH"]).read_text(),
                             "Recipe draft for review. Closes #501.\n")
        self.env["PR_URL"] = outputs["url"]
        self.assertTrue(self.condition_enabled(self.step("Comment on review-only submission"), **conditions))
        result = self.run_step("Comment on review-only submission")
        self.assertEqual(result.returncode, 0, result.stderr)
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(sum(args[:2] == ["pr", "create"] for args in operations), 0 if existing_pr else 1)
        self.assertEqual(operations[-1], ["issue", "comment", "501", "--body",
                         "A draft recipe page is ready for review: https://github.com/example/recipes/pull/1"])

    def test_review_only_retry_recovers_pr_before_posting_review_link(self):
        self.assert_review_retry_ready()

    def test_review_only_retry_validates_before_linking_existing_pr(self):
        self.assert_review_retry_ready(existing_pr=True)

    def assert_review_retry_validation_failure(self, bad_style=False):
        conditions = self.prepare_review_retry()
        for name in ("Check out existing recipe branch", "Refresh recipe branch"):
            result = self.run_step(name)
            self.assertEqual(result.returncode, 0, result.stderr)
        if bad_style:
            (self.repo / "docs/recipes/breakfast/banana_pancakes.md").write_text("# banana pancakes\n")
        else:
            self.env["FAIL_SITE_BUILD"] = "true"
        self.log.write_text("")
        failed = False
        attempted = []
        start = self.steps.index(self.step("Build recipe branch"))
        end = self.steps.index(self.step("Comment on review-only submission")) + 1
        for step in self.steps[start:end]:
            if self.condition_enabled(step, failed=failed, **conditions):
                attempted.append(step["name"])
                result = self.run_step(step["name"])
                failed = failed or result.returncode != 0
        self.assertTrue(failed)
        self.assertEqual(attempted, ["Build recipe branch"])
        self.assertFalse(Path(self.env["PR_BODY_PATH"]).exists())
        self.assertEqual(self.log.read_text(), "")
        self.assertEqual(Path(self.env["BUILD_LOG"]).exists(), not bad_style)

    def test_review_only_retry_does_not_open_pr_when_site_build_fails(self):
        self.assert_review_retry_validation_failure()

    def test_review_only_retry_does_not_open_pr_when_recipe_style_fails(self):
        self.assert_review_retry_validation_failure(bad_style=True)

    def test_review_only_pr_keeps_generated_body_and_reuses_existing_pr(self):
        body = "## Recipe submission\n\nPage: docs/recipes/sauces/new_sauce.md\n\nCloses #501\n"
        (self.intake / "pr-body.md").write_text(body)
        self.env["AUTO_PUBLISH"] = "false"
        result = self.run_step("Open recipe pull request")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(self.env["PR_BODY_PATH"]).read_text(), body)
        self.log.write_text("")
        self.env["EXISTING_PR_URL"] = "https://github.com/example/recipes/pull/1"
        result = self.run_step("Open recipe pull request")
        self.assertEqual(result.returncode, 0, result.stderr)
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual([args[:2] for args in operations], [["pr", "list"], ["pr", "view"]])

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
import sys
source = Path('mkdocs.yml').read_text()
with open(os.environ['BUILD_LOG'], 'a') as log:
    log.write(source)
if os.environ.get('FAIL_SITE_BUILD') == 'true':
    sys.exit(17)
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

#!/usr/bin/env python3
"""Exercise trusted recipe checks, merging, Pages deployment, and issue completion."""

import json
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
        self.log = self.root / "commands.jsonl"
        self.log.touch()
        gh = self.bin / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json
import os
import sys
import subprocess
args = sys.argv[1:]
with open(os.environ['GH_LOG'], 'a') as log:
    log.write(json.dumps(args) + '\\n')
if args[:3] == ['api', '--method', 'POST']:
    sys.exit(17 if os.environ.get('FAKE_GH_FAIL') == 'check' else 0)
if args[:2] == ['pr', 'merge']:
    sys.exit(17 if os.environ.get('FAKE_GH_FAIL') == 'merge' else 0)
if args[:2] == ['pr', 'view']:
    print(os.environ['MERGE_COMMIT'])
    sys.exit(0)
if args[:3] == ['workflow', 'run', 'build.yml']:
    sys.exit(17 if os.environ.get('FAKE_GH_FAIL') == 'dispatch' else 0)
if args[:2] == ['run', 'list']:
    if os.environ.get('FAKE_GH_FAIL') != 'missing-run':
        records = json.loads(os.environ['FAKE_GH_RUNS'])
        subprocess.run(['jq', '-r', args[args.index('--jq') + 1]], input=json.dumps(records), text=True, check=True)
    sys.exit(0)
if args[:2] == ['run', 'watch']:
    sys.exit(17 if os.environ.get('FAKE_GH_FAIL') == 'build' else 0)
if args[:2] == ['issue', 'close']:
    sys.exit(0)
sys.exit('Unexpected GitHub operation: ' + repr(args))
""", encoding="utf-8")
        gh.chmod(0o755)

    def run_publish(self, **extra):
        env = os.environ.copy()
        env.update({
            "PATH": f"{self.bin}{os.pathsep}{env['PATH']}",
            "GH_LOG": str(self.log),
            "GH_TOKEN": "synthetic-token",
            "GITHUB_REPOSITORY": "masonrecipes/masonrecipes.github.io",
            "GITHUB_SERVER_URL": "https://github.com",
            "RECIPE_COMMIT": "a" * 40,
            "PULL_REQUEST_NUMBER": "77",
            "ISSUE_NUMBER": "501",
            "PUBLISH_ID": "501-9001",
            "MERGE_COMMIT": "b" * 40,
            "POLL_SECONDS": "0",
            "POLL_ATTEMPTS": "1",
            "FAKE_GH_RUNS": json.dumps([
                {"databaseId": 41, "displayTitle": "Publish site 501-8999"},
                {"databaseId": 42, "displayTitle": "Publish site 501-9001"},
                {"databaseId": 43, "displayTitle": "Publish site 501-9002"},
            ]),
        })
        env.update(extra)
        return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)

    def commands(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_reports_checks_merges_pr_deploys_pages_and_closes_only_after_success(self):
        result = self.run_publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = self.commands()
        check_calls = [args for args in commands if args[:3] == ["api", "--method", "POST"]]
        fields = [[args[index + 1] for index, value in enumerate(args) if value in ("-f", "--field")]
                  for args in check_calls]
        self.assertEqual([next(field for field in group if field.startswith("name=")) for group in fields],
                         ["name=tests", "name=Zensical build"])
        self.assertTrue(all("head_sha=" + "a" * 40 in group for group in fields))
        self.assertTrue(all("status=completed" in group and "conclusion=success" in group for group in fields))
        merge_index = commands.index(["pr", "merge", "77", "--merge", "--match-head-commit", "a" * 40])
        self.assertLess(commands.index(check_calls[-1]), merge_index)
        self.assertEqual(commands[merge_index + 1], ["pr", "view", "77", "--json", "mergeCommit", "--jq",
                                                      ".mergeCommit.oid"])
        self.assertEqual(commands[merge_index + 2], ["workflow", "run", "build.yml", "--ref", "main",
                                                     "--field", "publish_id=501-9001"])
        self.assertEqual(commands[-2], ["run", "watch", "42", "--exit-status", "--compact"])
        self.assertEqual(commands[-1], ["issue", "close", "501", "--comment",
                         "Recipe published to the site from https://github.com/"
                         "masonrecipes/masonrecipes.github.io/commit/" + "b" * 40 + "."])

    def test_failed_check_merge_or_deployment_keeps_issue_open(self):
        for failure in ("check", "merge", "dispatch", "build", "missing-run"):
            with self.subTest(failure=failure):
                self.log.write_text("")
                result = self.run_publish(FAKE_GH_FAIL=failure)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(args[:2] == ["issue", "close"] for args in self.commands()))

    def test_retry_dispatches_a_new_identified_build_for_the_same_commit(self):
        self.assertEqual(self.run_publish(FAKE_GH_FAIL="build").returncode, 17)
        self.log.write_text("")
        result = self.run_publish(PUBLISH_ID="501-9002")
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = self.commands()
        dispatch = next(args for args in commands if args[:3] == ["workflow", "run", "build.yml"])
        self.assertEqual(dispatch[-1], "publish_id=501-9002")
        watched = [args[2] for args in commands if args[:2] == ["run", "watch"]]
        self.assertEqual(watched, ["43"])

    def test_already_merged_retry_resumes_pages_without_a_pr(self):
        result = self.run_publish(ALREADY_MERGED="true", PULL_REQUEST_NUMBER="")
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = self.commands()
        self.assertFalse(any(args[:2] == ["pr", "merge"] for args in commands))
        self.assertFalse(any(args[:2] == ["api", "--method"] for args in commands))
        self.assertEqual(commands[-1], ["issue", "close", "501", "--comment",
                         "Recipe published to the site from https://github.com/"
                         "masonrecipes/masonrecipes.github.io/commit/" + "a" * 40 + "."])


if __name__ == "__main__":
    unittest.main()

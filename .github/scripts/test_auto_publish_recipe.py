#!/usr/bin/env python3
"""Exercise the Pages dispatch and issue-completion command contract."""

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
            "ISSUE_NUMBER": "501",
            "PUBLISH_ID": "501-9001",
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

    def test_dispatches_pages_without_pr_and_closes_only_after_success(self):
        result = self.run_publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = self.commands()
        self.assertEqual(commands[0], ["workflow", "run", "build.yml", "--ref", "main",
                                       "--field", "publish_id=501-9001"])
        self.assertEqual(commands[-2], ["run", "watch", "42", "--exit-status", "--compact"])
        self.assertEqual(commands[-1], ["issue", "close", "501", "--comment",
                         "Recipe published to the site from https://github.com/"
                         "masonrecipes/masonrecipes.github.io/commit/" + "a" * 40 + "."])

    def test_failed_or_missing_deployment_keeps_issue_open(self):
        for failure in ("dispatch", "build", "missing-run"):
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
        self.assertEqual(self.commands()[0][-1], "publish_id=501-9002")
        watched = [args[2] for args in self.commands() if args[:2] == ["run", "watch"]]
        self.assertEqual(watched, ["43"])


if __name__ == "__main__":
    unittest.main()

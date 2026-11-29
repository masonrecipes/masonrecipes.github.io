#!/usr/bin/env python3
"""Verify completion against GitHub's deployment-status API contract."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "wait_for_pages_deployment.sh"


class PagesDeploymentTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls.jsonl"
        gh = self.bin / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit
args = sys.argv[1:]
with open(os.environ['GH_LOG'], 'a') as log:
    log.write(json.dumps(args) + '\\n')
if args[:3] == ['api', '--method', 'POST']:
    if args[3] != 'repos/example/recipes/pages/builds':
        sys.exit('Unexpected build request')
    sys.exit(17 if os.environ.get('FAKE_REQUEST_FAIL') == 'true' else 0)
if args[0] != 'api':
    sys.exit('Unexpected operation')
url = urlsplit(args[1])
if url.path.endswith('/git/ref/heads/gh-pages'):
    data = {'object': {'sha': 'b' * 40}}
elif url.path.endswith('/deployments'):
    query = parse_qs(url.query)
    records = [
        {'id': 201, 'sha': 'a' * 40, 'environment': 'github-pages'},
        {'id': 203, 'sha': 'b' * 40, 'environment': 'staging'},
        {'id': 202, 'sha': 'b' * 40, 'environment': 'github-pages'},
    ]
    data = [record for record in records if
            record['sha'] == query.get('sha', [''])[0] and
            record['environment'] == query.get('environment', [''])[0]]
    if os.environ.get('FAKE_MISSING') == 'true':
        data = []
elif url.path.endswith('/statuses'):
    if '/deployments/202/' in url.path:
        counter = Path(os.environ['STATE_COUNTER'])
        index = int(counter.read_text()) if counter.exists() else 0
        states = json.loads(os.environ['FAKE_STATES'])
        counter.write_text(str(index + 1))
        data = [{'state': states[min(index, len(states) - 1)]}]
    else:
        data = [{'state': 'success'}]
else:
    sys.exit('Unexpected endpoint: ' + args[1])
subprocess.run(['jq', '-r', args[args.index('--jq') + 1]], input=json.dumps(data), text=True, check=True)
""")
        gh.chmod(0o755)

    def wait(self, states, **extra):
        env = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                   GH_TOKEN="synthetic-token", GITHUB_REPOSITORY="example/recipes",
                   GH_LOG=str(self.log), STATE_COUNTER=str(self.root / "counter"),
                   FAKE_STATES=json.dumps(states), PAGES_POLL_SECONDS="0", PAGES_POLL_ATTEMPTS="3")
        env.update(extra)
        return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)

    def test_waits_for_exact_commit_and_pages_environment_to_finish(self):
        result = self.wait(["pending", "in_progress", "success"])
        self.assertEqual(result.returncode, 0, result.stderr)
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(operations[1], ["api", "--method", "POST", "repos/example/recipes/pages/builds", "--silent"])
        requests = [operation[1] for operation in operations]
        statuses = [endpoint for endpoint in requests if endpoint.endswith('/statuses')]
        self.assertEqual(statuses, ["repos/example/recipes/deployments/202/statuses"] * 3)

    def test_failed_build_request_stops_publication(self):
        result = self.wait(["success"], FAKE_REQUEST_FAIL="true")
        self.assertEqual(result.returncode, 17)
        operations = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(len(operations), 2)

    def test_failed_deployment_cannot_complete_publication(self):
        for state in ("failure", "error", "inactive"):
            with self.subTest(state=state):
                result = self.wait([state])
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"ended with {state}", result.stderr)

    def test_missing_or_still_pending_deployment_times_out(self):
        for extra in ({"FAKE_MISSING": "true"}, {}):
            with self.subTest(extra=extra):
                result = self.wait(["pending"], **extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("did not succeed", result.stderr)


if __name__ == "__main__":
    unittest.main()

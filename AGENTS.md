# Project agent memory

This file is the project's committed home for project-intrinsic agent knowledge: build, test, release, architecture, and sharp-edge notes that should travel with the code.

- Add durable project-specific notes here as they are discovered through real work.

## Recipe submissions

- The browser form is supplied through the `extra_javascript` and `extra_css` hooks in `mkdocs.yml`; its public endpoint and Turnstile site key live in `docs/javascripts/recipe-submission-config.js`, and the button stays hidden if either is blank.
- `submit-worker/README.md` is the authoritative deployment and secret-configuration runbook. `.github/workflows/process_website_submission.yml` handles recipe submissions from both the website and GitHub issue form, and supports manual retries from `main` by issue number.
- The workflow POSTs recipe text to the Worker's `/draft` with a GitHub OIDC token; the Worker (`submit-worker/src/index.js`) verifies it, holds the model instructions and schema, and calls Workers AI (`openai/gpt-6-luna`). Cloudflare Workers Builds deploys Worker changes from `main`; see `submit-worker/README.md` for its setup. The model returns strict JSON with ingredient nutrition estimates and a serving count. `.github/scripts/website_recipe.py` validates the draft, calculates and stores nutrition totals, renders the shared table, and owns parsing, paths, tags, escaping, and fail-closed checks. `submit-worker/test/form.test.js` runs the real form script in jsdom. Website issue formatting is defined by `issueBody()` in `submit-worker/src/index.js`; GitHub issue-form fields are defined by `.github/ISSUE_TEMPLATE/new_recipe.yml`. Link-only submissions are fetched and parsed by `.github/scripts/link_import.py` (SSRF-guarded; tests fake DNS and sockets, HTML fixtures live in `.github/scripts/fixtures/`). The form's "Fill from link" button calls the Worker's `/fill`, a JavaScript port of the same fetch and JSON-LD rules that reuses those fixtures.

## Running tests

- `python3 evals/run.py` runs the Worker `node --test` and Python unittest suites; it installs `requirements-test.txt` into gitignored `.pydeps` and prints `{"pass_rate": ...}` last. `software-success.yaml` points the agent loop at it.
- The Playwright browser suite lives in `tests/e2e`; `.github/workflows/tests.yml` runs it on pull requests against `zensical serve`. For a local run, install `requirements.txt` into `.pydeps`, run `npm ci --prefix tests/e2e`, install Chromium, then run `npm test --prefix tests/e2e`.

## Recipe style

- `submit-worker/recipe-style.json` owns units, spelling, title case and first-person rules for both the formatter and the Worker prompt; see `.agents/skills/recipe-style/SKILL.md`. CI runs `scripts/format-recipes.sh --check`; `recipe-number-baseline.json` pins each cleaned recipe's numbers.

## Maintaining this file

Keep this file for knowledge useful to almost every future agent session in this project.
Do not repeat what the codebase already shows; point to the authoritative file or command instead.
Prefer rewriting or pruning existing entries over appending new ones.
When updating this file, preserve this bar for all agents and keep entries concise.

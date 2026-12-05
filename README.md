# Mason Recipes

A collection of delicious family recipes, beautifully organized and accessible at [masonrecipes.github.io](https://masonrecipes.github.io).

## About

This repository contains the source files for the Mason Recipes website, built with [Zensical](https://zensical.org/), reading the Material-style `mkdocs.yml` configuration. All recipes are stored as markdown files and automatically deployed to GitHub Pages.

## Features

- Clean, modern recipe presentation
- Organized by category for easy navigation
- Search functionality to quickly find recipes
- Responsive design for mobile and desktop
- Automated deployment via GitHub Actions

## Structure

```text
├── docs/
│   ├── index.md           # Site home page
│   ├── recipes/           # Recipe markdown files (organized by category)
│   └── contact.md         # Contact information
├── mkdocs.yml             # MkDocs configuration
└── .github/workflows/     # GitHub Actions automation
```

## Contributing

We welcome contributions! To add a recipe:

1. Fork the repository
2. Create a new branch for your recipe
3. Add your recipe as a markdown file in the `docs/recipes/` folder
4. Update the `mkdocs.yml` file to include your recipe in the appropriate category under the `nav` section
5. Submit a pull request

### Recipe Format

1. Create a `.md` file with a simple structure:

    ```markdown
    # Recipe Name

    ## Ingredients

    - Ingredient 1
    - Ingredient 2

    ## Instructions

    1. Step 1
    2. Step 2
    ```

1. When the file is created, save it.
1. Navigate to the [mkdocs.yml](mkdocs.yml).
1. Add the name of your file under the appropriate section, as if it were a pathway to it (see the structure in the file already)
1. Run `scripts/format-recipes.sh docs/recipes/<category>/<file>.md` to apply the house style; CI fails on unformatted recipes (`scripts/format-recipes.sh --check`).
1. Include the nutrition metadata and section described in [AI drafting for recipe submissions](#ai-drafting-for-recipe-submissions), using an existing recipe as the format reference.

## Development

To build and preview the site locally, it's recommended to use a virtual environment:

### Quick Setup (macOS/Linux)

```bash
scripts/setup.sh
```

This creates `venv/` and installs `requirements.txt` into it. It is safe to rerun. Then activate the environment and preview the site:

```bash
source venv/bin/activate
zensical serve
```

### Using a Virtual Environment (Manual)

```bash
# Create a virtual environment
python -m venv venv

# Activate the virtual environment
# On Windows:
.\venv\Scripts\activate
# On macOS/Linux:
source venv/bin/activate

# Install dependencies from requirements.txt
pip install -r requirements.txt

# Preview the site
zensical serve

# Build the site
zensical build
```

### Manual Installation (Alternative)

If you prefer not to use a virtual environment:

```bash
# Install dependencies
pip install zensical==0.0.63

# Preview the site
zensical serve

# Build the site
zensical build
```

The site will be available at `http://localhost:8000`.

## AI drafting for recipe submissions

When the website form or the GitHub New Recipe Submission form creates a `recipe-submission` issue, `.github/workflows/process_website_submission.yml` drafts a recipe page. Issues opened by the website account `masonrecipes` or by a login in `.github/recipe-auto-publish-users.txt` are committed to a submission branch, built and tested, then opened as a pull request that the workflow merges after the build passes. Other issue authors get a review-only pull request. The model (OpenAI `gpt-6-luna` on Cloudflare Workers AI) rewrites the recipe into the site's family cookbook style, estimates nutrition for each ingredient, and picks a category for website submissions. It keeps every submitted quantity, ingredient, temperature, and time. Issue-form submissions keep their selected category. The model gets no tools, no repository token, and never sees the submitter's name or source link.

Code in `.github/scripts/website_recipe.py` then applies the house style from `submit-worker/recipe-style.json` (canonical units, spelling and title case), validates per-ingredient nutrition estimates, calculates whole-dish and per-serving values, renders the page, and updates navigation. Nutrition values are stored in recipe front matter. All current recipes include a **Nutrition (estimated, N servings)** section with Calories, Protein, Fat, and Carbs columns. The bold **Per serving** row comes first, followed by the Whole dish row, a folded **Ingredient breakdown** with one row per ingredient, and an assumptions line. For new submissions, the model estimates the serving count using available yield and notes as context. Code sums ingredient values and divides by that count for the totals; values and portions are estimates based on typical ingredients. The issue form's Recipe Author supplies the `author` metadata, `By Name` tag, and Authors page entry when the name passes validation; otherwise a validated submitter name supplies all three. The page also keeps a separate "Submitted by" line when a validated submitter name was given. Optional prep and cook times stay in page metadata. Explicit issue-form notes supply nutrition and yield context to the model. Code publishes those notes once under **Notes**, with house style applied.

The intake checks quantities in the combined instructions and notes before rendering. It links an `https` source. For review-only submissions, it flags an `http` or non-URL source in the PR for review. Trusted submissions keep the `main` pull-request requirement enabled. Since pull requests opened with `GITHUB_TOKEN` do not start pull-request workflows, the publisher runs the Worker and Python test suites and Zensical build itself, then reports successful `tests` and `Zensical build` checks on the submission PR before attempting a normal merge. That publisher check does not include the Playwright browser suite. After merging, it starts the Pages build explicitly and closes the issue only after the actual GitHub Pages deployment succeeds. The build workflow waits for the `github-pages` deployment of its exact generated `gh-pages` commit; pushing that branch alone does not complete publication. The explicit dispatch is needed because merges made with `GITHUB_TOKEN` do not start the Pages workflow. Submissions run through one queue. Pages builds also share a queue and rebuild automatically when `main` advances during a build. Both queues retain up to 100 pending runs. Duplicate events for a closed submission finish successfully without generating another draft or posting a failure comment. If anything looks wrong, such as changed quantities, raw HTML, or a duplicate title, the workflow comments on the issue and leaves it open for manual formatting.

Through the website form, a submitter can also send just a recipe name and a link. The workflow then fetches that page from `.github/scripts/link_import.py`, which only allows `http`/`https` on the default ports. It resolves every host (including each redirect hop) and refuses private, loopback, link-local and metadata addresses. It connects to the address it checked, gives up after 5 redirects, 2 MB or 20 seconds, and never runs the page's scripts. If the page has a schema.org `Recipe` block (JSON-LD), its ingredients and steps are used as the submission text, which the model then rewrites in house style. Its yield is passed separately as nutrition context. If not, the page's visible text goes to the model as untrusted data. The model copies complete instruction sentences and preserves the selected recipe's existing nutrition text under **Notes**. Code then applies house style. Numeric facts in the draft must come from that page, except for the separate nutrition estimates. When neither works, no recipe page is created and the issue gets a comment asking for the ingredients and steps as text. A site that answers with a bot challenge (such as Cloudflare's "Just a moment..." page) gets a comment naming the site and saying it blocks automatic reading.

Before sending, the form's **Fill from link** button can fill the Ingredients and Recipe boxes from the link so the submitter can review them; see `submit-worker/README.md` for how `/fill` reads the page and its limits.

### How the workflow reaches the model

The workflow does not call the model itself. It asks the recipe submission Worker (`submit-worker/`) to draft the recipe by POSTing the recipe text to the Worker's `/draft` endpoint. It proves who it is with a short-lived GitHub Actions OIDC token minted for the audience `mason-recipe-submissions`. The Worker checks that token's signature against GitHub's published keys and accepts it only from `masonrecipes/masonrecipes.github.io` on `refs/heads/main`. It then calls `openai/gpt-6-luna` through its Workers AI binding with the fixed instructions and strict schema, and returns only schema-valid JSON. Drafting needs no model API key or cloud credential. The Worker's submission secrets are documented in [One-time setup](submit-worker/README.md#one-time-setup).

The workflow always calls the fixed endpoint `https://mason-recipe-submissions.david-beihl.workers.dev/draft`, so the token can only go to the recipe helper.

The existing `mason-recipe-submissions` Worker deploys automatically through Cloudflare Workers Builds when `submit-worker/` changes reach `main`. Follow the one-time setup and dashboard connection steps in `submit-worker/README.md`. A GitHub Actions workflow smoke-tests the live Worker after those pushes. The `AI` binding in `wrangler.jsonc` uses Workers AI on the same Cloudflare account, so there is nothing else to configure.

Before validation, the workflow refreshes the submission branch from current `main` and rebuilds its generated navigation and author indexes to resolve competing recipe additions. A recipe filename already published by another submission is rejected, including across categories. If `main` advances again and blocks the merge, retry the submission. Remove and re-add the `recipe-submission` label, or run **Draft Recipe Submission** from the Actions tab on `main` with the issue number. The issue must be open and labeled `recipe-submission`. A trusted submission already merged to `main` is recognized by its `Recipe-Submission` commit trailer, so a failed Pages deployment can restart without generating a duplicate recipe. Before merge, trusted retries reuse their existing submission branch and pull request and repeat validation. Review-only retries refresh and build the existing branch before reusing or creating its pull request.

### Tests

```bash
python3 evals/run.py
```

It runs the Worker `node --test` suite and the Python unittest discovery, installing `requirements-test.txt` into gitignored `.pydeps` first, and exits nonzero on any failure.

Pull-request CI also runs Playwright checks for a recipe page's title and ingredients, plus nutrition tables and expandable ingredient breakdowns. Nutrition checks use published recipes and a temporary generated recipe that is removed after the run. To run locally from the repository root, use Node.js 20 or later and run:

```bash
python3 -m pip install --target .pydeps -r requirements.txt
npm ci --prefix tests/e2e
tests/e2e/node_modules/.bin/playwright install chromium
npm test --prefix tests/e2e
```

Playwright starts and stops the local site server. Port 8000 must be available.

## Deployment

`.github/workflows/build.yml` builds and deploys the site on pushes to `main` or manual dispatch. See [AI drafting for recipe submissions](#ai-drafting-for-recipe-submissions) for publication checks and automatic submission recovery.

## License

This project is licensed under a custom license - see the [LICENSE](LICENSE) file for details. The recipes are available for personal, non-commercial use only.

## Issues or Requests

For any issues or requests, please navigate to [our issues](https://github.com/masonrecipes/masonrecipes.github.io/issues/new/choose) and fill out the appropriate template.

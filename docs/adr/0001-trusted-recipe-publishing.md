# Trusted recipe submissions publish through pull requests

Trusted submissions from `masonrecipes` and the configured publisher list use an issue-specific pull request that the workflow merges after running the test suite and Zensical build and reporting their checks. This keeps the `main` pull-request requirement in force while allowing publication without a captain at the keyboard; the workflow uses scoped `GITHUB_TOKEN` permissions and adds no secret or administrator bypass.

# Trusted recipe submissions publish through pull requests

Trusted publication uses GitHub's normal pull-request merge path to preserve the `main` pull-request requirement while allowing unattended publication. The workflow uses scoped `GITHUB_TOKEN` permissions without adding a secret or administrator bypass. See [AI drafting for recipe submissions](../../README.md#ai-drafting-for-recipe-submissions) for publisher eligibility, validation, deployment, and retry behavior.

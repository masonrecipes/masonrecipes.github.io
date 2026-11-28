#!/usr/bin/env bash
set -euo pipefail

: "${GH_TOKEN:?}"
: "${GITHUB_REPOSITORY:?}"
: "${PR_URL:?}"
: "${ISSUE_NUMBER:?}"
: "${RECIPE_BRANCH:?}"
: "${PUBLISH_ID:?}"

wait_for_run() {
  local workflow="$1" branch="$2" filter="$3" run_id=""
  for _ in $(seq 1 "${POLL_ATTEMPTS:-90}"); do
    run_id="$(gh run list --workflow "$workflow" --event workflow_dispatch --branch "$branch" \
      --limit 20 --json databaseId,headSha,displayTitle --jq "$filter")"
    if [[ -n "$run_id" ]]; then
      gh run watch "$run_id" --exit-status --compact
      return
    fi
    sleep "${POLL_SECONDS:-5}"
  done
  printf 'No workflow run appeared for %s on %s.\n' "$workflow" "$branch" >&2
  return 1
}

if [[ "${ALREADY_MERGED:-false}" != true ]]; then
  head_sha="$(gh api "/repos/${GITHUB_REPOSITORY}/branches/${RECIPE_BRANCH}" --jq '.commit.sha')"
  gh workflow run tests.yml --ref "$RECIPE_BRANCH"
  wait_for_run tests.yml "$RECIPE_BRANCH" \
    "[.[] | select(.headSha == \"${head_sha}\")][0].databaseId // empty"
  gh pr merge "$PR_URL" --squash
fi

gh workflow run build.yml --ref main --field "publish_id=${PUBLISH_ID}"
wait_for_run build.yml main \
  "[.[] | select(.displayTitle == \"Publish site ${PUBLISH_ID}\")][0].databaseId // empty"
gh issue close "$ISSUE_NUMBER" --comment "Recipe published to the site in ${PR_URL}."

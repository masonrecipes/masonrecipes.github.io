#!/usr/bin/env bash
set -euo pipefail

: "${GH_TOKEN:?}"
: "${GITHUB_REPOSITORY:?}"
: "${RECIPE_COMMIT:?}"
: "${ISSUE_NUMBER:?}"
: "${PUBLISH_ID:?}"

wait_for_run() {
  local workflow="$1" branch="$2" filter="$3" run_id=""
  for _ in $(seq 1 "${POLL_ATTEMPTS:-90}"); do
    run_id="$(gh run list --workflow "$workflow" --event workflow_dispatch --branch "$branch" \
      --limit 20 --json databaseId,displayTitle --jq "$filter")"
    if [[ -n "$run_id" ]]; then
      gh run watch "$run_id" --exit-status --compact
      return
    fi
    sleep "${POLL_SECONDS:-5}"
  done
  printf 'No workflow run appeared for %s on %s.\n' "$workflow" "$branch" >&2
  return 1
}

gh workflow run build.yml --ref main --field "publish_id=${PUBLISH_ID}"
wait_for_run build.yml main \
  "[.[] | select(.displayTitle == \"Publish site ${PUBLISH_ID}\")][0].databaseId // empty"
gh issue close "$ISSUE_NUMBER" --comment "Recipe published to the site from ${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY}/commit/${RECIPE_COMMIT}."

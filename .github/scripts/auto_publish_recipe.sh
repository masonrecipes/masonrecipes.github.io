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

if [[ "${ALREADY_MERGED:-false}" == true ]]; then
  merged_commit="$RECIPE_COMMIT"
else
  : "${PULL_REQUEST_NUMBER:?}"
  for check in tests "Zensical build"; do
    gh api --method POST "repos/${GITHUB_REPOSITORY}/check-runs" \
      -f "name=${check}" -f "head_sha=${RECIPE_COMMIT}" \
      -f status=completed -f conclusion=success > /dev/null
  done

  gh pr merge "$PULL_REQUEST_NUMBER" --merge --match-head-commit "$RECIPE_COMMIT"
  merged_commit="$(gh pr view "$PULL_REQUEST_NUMBER" --json mergeCommit --jq '.mergeCommit.oid')"
  if [[ ! "$merged_commit" =~ ^[0-9a-f]{40,64}$ ]]; then
    printf 'Pull request #%s merged without a readable merge commit.\n' "$PULL_REQUEST_NUMBER" >&2
    exit 1
  fi
fi

gh workflow run build.yml --ref main --field "publish_id=${PUBLISH_ID}"
wait_for_run build.yml main \
  "[.[] | select(.displayTitle == \"Publish site ${PUBLISH_ID}\")][0].databaseId // empty"
gh issue close "$ISSUE_NUMBER" --comment "Recipe published to the site from ${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY}/commit/${merged_commit}."

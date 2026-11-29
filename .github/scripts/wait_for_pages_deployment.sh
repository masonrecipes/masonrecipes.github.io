#!/usr/bin/env bash
set -euo pipefail

: "${GH_TOKEN:?}"
: "${GITHUB_REPOSITORY:?}"

pages_sha="$(gh api "repos/${GITHUB_REPOSITORY}/git/ref/heads/gh-pages" --jq '.object.sha')"
gh api --method POST "repos/${GITHUB_REPOSITORY}/pages/builds" --silent
for _ in $(seq 1 "${PAGES_POLL_ATTEMPTS:-120}"); do
  deployment_id="$(gh api "repos/${GITHUB_REPOSITORY}/deployments?sha=${pages_sha}&environment=github-pages&per_page=100" \
    --jq '.[0].id // empty')"
  if [[ -n "$deployment_id" ]]; then
    state="$(gh api "repos/${GITHUB_REPOSITORY}/deployments/${deployment_id}/statuses" \
      --jq '.[0].state // empty')"
    case "$state" in
      success) exit 0 ;;
      error|failure|inactive)
        printf 'Pages deployment %s ended with %s.\n' "$deployment_id" "$state" >&2
        exit 1
        ;;
    esac
  fi
  sleep "${PAGES_POLL_SECONDS:-5}"
done
printf 'Pages deployment did not succeed for gh-pages commit %s.\n' "$pages_sha" >&2
exit 1

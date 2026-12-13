#!/usr/bin/env bash
# CI only. Retain upstream derived files until the publisher rebuilds and
# verifies them. Never choose a side on source or unrecognized conflicts.
set -euo pipefail
git rev-parse --verify REBASE_HEAD >/dev/null
test "$(git rev-parse HEAD)" = "$(git rev-parse FETCH_HEAD)"
test -d "$(git rev-parse --git-path rebase-merge)"
paths=()
while IFS= read -r -d '' path; do
  case "$1:$path" in
    cash:docs/v3-dart-fcf-research-preview.json|cash:docs/v3-dart-cashflow-gap-summary.json|cash:docs/v3-dart-cashflow-issuer-evidence.json|coverage:docs/v3-real-source-six-area-coverage.json|coverage:docs/v3-real-source-six-area-progress.json) ;;
    *) echo "Source conflict: automatic publication stopped" >&2; exit 1 ;;
  esac
  # Only normal content conflicts, not additions or deletions.
  for stage in 1 2 3; do git cat-file -e ":$stage:$path"; done
  paths+=("$path")
done < <(git diff --name-only --diff-filter=U -z)
(( ${#paths[@]} > 0 ))
git restore --source=HEAD --staged --worktree -- "${paths[@]}"
GIT_EDITOR=true git rebase --continue
# The caller may amend only its own unpublished commit.
test "$(git rev-parse HEAD^)" = "$(git rev-parse FETCH_HEAD)"

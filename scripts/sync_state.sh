#!/usr/bin/env bash
# Invoked from a serialized public-brief run. Never resolve archive conflicts by discarding a side.
set -euo pipefail
cd "${STATE_DIR:-/tmp/pulse-data}"
message="$1"
shift
git add -- "$@"
if git diff --cached --quiet; then exit 0; fi
git commit -m "$message"
for delay in 1 3 10 20; do
  if git push origin HEAD:pulse-data; then exit 0; fi
  sleep "$delay"
  if git fetch origin pulse-data; then
    if ! git rebase FETCH_HEAD; then
      # Only the market producer may have replaced the optional snapshot.
      if [ "$(git diff --name-only --diff-filter=U)" = "market.json" ]; then
        git checkout --ours market.json
        git add market.json
        GIT_EDITOR=true git rebase --continue
      else
        git rebase --abort || true
        exit 1
      fi
    fi
  fi
done
git push origin HEAD:pulse-data

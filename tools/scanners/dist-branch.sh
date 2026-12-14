#!/usr/bin/env bash
# The `dist` branch as a git worktree next to the `main` checkout.
#
#   dist-branch.sh checkout <main checkout> <dist dir>   fetch dist (or start it as an orphan)
#   dist-branch.sh push <main checkout> <dist dir>       commit whatever changed and push
#
# The checkout has persist-credentials: false, so the token (GH_TOKEN) is passed per command
# as a header and never written to a git config file. Pushes are fast-forward only.
set -euo pipefail

cmd="$1"
src="$2"
dist="$(pwd)/$3"
header="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)"
git_auth() { git -C "$src" -c "http.https://github.com/.extraheader=$header" "$@"; }

case "$cmd" in
  checkout)
    if git_auth fetch --quiet --depth=1 origin "+refs/heads/dist:refs/remotes/origin/dist"; then
      git -C "$src" worktree add --quiet --detach "$dist" origin/dist
    else
      echo "No dist branch yet: starting one."
      git -C "$src" worktree add --quiet --orphan -b dist "$dist"
    fi
    ;;
  push)
    if [ ! -d "$dist" ]; then
      echo "Nothing to push (no dist worktree)."
      exit 0
    fi
    git -C "$dist" add -A
    if git -C "$dist" diff --cached --quiet; then
      echo "dist is unchanged."
      exit 0
    fi
    git -C "$dist" -c user.name="github-actions[bot]" \
      -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
      commit --quiet -m "Publish index ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
    git_auth -C "$dist" push origin HEAD:refs/heads/dist
    ;;
  *)
    echo "usage: $0 checkout|push <main checkout> <dist dir>" >&2
    exit 2
    ;;
esac

#!/usr/bin/env bash
# Install scanners that have no pinned GitHub Action available to this repository, built from
# source at a pinned version with `go install`. The Go toolchain checks every module it
# downloads (and any newer Go toolchain it fetches for the build) against the public Go
# checksum database, sum.golang.org, so the result is pinned and verified without trusting a
# release binary or a checksum file served next to it.
#
# Usage: install-go-tools.sh gitleaks|osv-scanner|actionlint|scorecard ...
# Puts the binaries in $GOBIN (default $RUNNER_TEMP/go-tools) and adds it to $GITHUB_PATH.
set -euo pipefail

GITLEAKS_VERSION="v8.30.1"      # same release core's Secret Scan uses
OSV_SCANNER_VERSION="v2.7.1"
SCORECARD_VERSION="v5.7.0"
ACTIONLINT_VERSION="v1.7.12"

export GOTOOLCHAIN=auto
export GOPROXY=https://proxy.golang.org
export GOSUMDB=sum.golang.org
export GOFLAGS=""
unset GONOSUMDB GONOSUMCHECK GOPRIVATE GOINSECURE GONOPROXY
export GOBIN="${GOBIN:-${RUNNER_TEMP:-/tmp}/go-tools}"
mkdir -p "$GOBIN"
# Build outside any checkout, so no go.mod / go.work of a pull request is consulted.
cd "$(mktemp -d)"

if ! command -v go >/dev/null 2>&1; then
  echo "Go is not on PATH; installing Ubuntu's golang-go (GOTOOLCHAIN=auto fetches the needed release)"
  sudo apt-get update -q && sudo apt-get install -y -q golang-go
fi

for tool in "$@"; do
  case "$tool" in
    gitleaks) go install "github.com/zricethezav/gitleaks/v8@${GITLEAKS_VERSION}" ;;
    osv-scanner) go install "github.com/google/osv-scanner/v2/cmd/osv-scanner@${OSV_SCANNER_VERSION}" ;;
    actionlint) go install "github.com/rhysd/actionlint/cmd/actionlint@${ACTIONLINT_VERSION}" ;;
    scorecard) go install "github.com/ossf/scorecard/v5@${SCORECARD_VERSION}" ;;
    *) echo "unknown tool: $tool" >&2; exit 2 ;;
  esac
done

if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$GOBIN" >> "$GITHUB_PATH"
fi
ls -l "$GOBIN"

#!/usr/bin/env bash
# Publish this repo to GitHub once a credential is available.
#
#   ./scripts/push.sh                 # uses git's stored credential helper
#   GITHUB_TOKEN=... ./scripts/push.sh
#
# The remote is created by hand on github.com first (public, empty, no README),
# then this pushes the local history to it.
set -euo pipefail

REPO="${1:-hospital-frontdesk-agents}"
OWNER="${GITHUB_OWNER:-thogarishivakumar}"

if [ -n "${GITHUB_TOKEN:-}" ]; then
  git push "https://${GITHUB_TOKEN}@github.com/${OWNER}/${REPO}.git" HEAD:main
else
  git remote get-url origin >/dev/null 2>&1 || \
    git remote add origin "https://github.com/${OWNER}/${REPO}.git"
  git push -u origin HEAD:main
fi

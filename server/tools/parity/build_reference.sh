#!/bin/bash
# Build the old Gatsby site from the current Gatsby code in this repo, against
# the current data, into a scratch directory. The result (<dir>/public) is the
# reference that the Django pages are compared with: the live app.tanachstudy.com
# is a stale build (its deploy workflow has been disabled since early 2024).
#
# Usage: server/tools/parity/build_reference.sh <work-dir> [api-url]
#
# - <work-dir> is created and filled; it should be outside the repo.
# - api-url defaults to https://lachish.tanachstudy.com/all
#
# Requirements: node (20 or newer) with network access. Yarn 4 is installed from
# npm into <work-dir> so Corepack is not needed. If your network needs an HTTP
# proxy, Node 22.21+ honors it with NODE_USE_ENV_PROXY=1 (set below).
set -euo pipefail

WORK="${1:?usage: build_reference.sh <work-dir> [api-url]}"
API_URL="${2:-https://lachish.tanachstudy.com/all}"
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"

export NODE_USE_ENV_PROXY=1
export YARN_ENABLE_TELEMETRY=0 YARN_NODE_LINKER=node-modules YARN_ENABLE_IMMUTABLE_INSTALLS=false
export GATSBY_TELEMETRY_DISABLED=1

mkdir -p "$WORK/yarn4" "$WORK/site"

# Yarn 4 from npm (the repo pins yarn@4.0.1)
if [ ! -f "$WORK/yarn4/node_modules/@yarnpkg/cli-dist/bin/yarn.js" ]; then
  (cd "$WORK/yarn4" && npm init -y >/dev/null && npm install @yarnpkg/cli-dist@4.0.1)
fi
YARN="node $WORK/yarn4/node_modules/@yarnpkg/cli-dist/bin/yarn.js"

# Copy only the Gatsby site's files (not server/), without the PnP files so the
# install uses a regular node_modules directory
(cd "$REPO" && git ls-files -z -- package.json yarn.lock gatsby-browser.js \
  gatsby-config.js gatsby-node.js lib src static .eslintrc.json \
  | xargs -0 tar -c) | tar -x -C "$WORK/site"

cd "$WORK/site"
$YARN install
NODE_ENV=production CI=true API_URL="$API_URL" node node_modules/gatsby/cli.js build

echo
echo "Reference site built: $WORK/site/public"
echo "Serve it with:  python3 -m http.server 9000 --directory $WORK/site/public"

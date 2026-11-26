#!/usr/bin/env bash
# Install the system packages `uv sync` needs to build psycopg2 (the libpq
# headers). Safe to run repeatedly; does nothing if they are already there.
#
# Used by hand on a new Linux machine and by the cloud environment's setup
# script. The Dockerfile installs the same package itself, and GitHub's
# ubuntu-latest runners already have it.
set -euo pipefail

if pg_config --includedir >/dev/null 2>&1 \
  && [ -f "$(pg_config --includedir)/libpq-fe.h" ]; then
  echo "libpq headers already installed"
  exit 0
fi

case "$(uname -s)" in
  Linux)
    command -v apt-get >/dev/null || {
      echo "Install your distribution's libpq development package (libpq-dev, postgresql-devel...)" >&2
      exit 1
    }
    sudo=""
    [ "$(id -u)" -eq 0 ] || sudo="sudo"
    $sudo apt-get update
    $sudo apt-get install -y --no-install-recommends build-essential libpq-dev
    ;;
  Darwin)
    echo "Run: brew install libpq   (then put \$(brew --prefix libpq)/bin on PATH)" >&2
    exit 1
    ;;
  *)
    echo "Unsupported system: install the libpq headers yourself" >&2
    exit 1
    ;;
esac

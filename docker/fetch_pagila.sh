#!/usr/bin/env bash
# Downloads the Pagila sample database (schema + data) into docker/initdb/.
# The files are large, so they are gitignored and fetched instead of committed.
set -euo pipefail

# Pinned to a release tag: newer versions need Postgres 18 (uuidv7) and pgvector.
PAGILA_VERSION="pagila-v3.1.0"
BASE_URL="https://raw.githubusercontent.com/devrimgunduz/pagila/$PAGILA_VERSION"
DEST="$(cd "$(dirname "$0")" && pwd)/initdb"

fetch() {
  local remote="$1" local_name="$2"
  if [[ -s "$DEST/$local_name" ]]; then
    echo "✓ $local_name already present"
  else
    echo "↓ downloading $remote"
    curl -fsSL "$BASE_URL/$remote" -o "$DEST/$local_name"
  fi
}

# Numeric prefixes control the order Postgres runs them in.
fetch pagila-schema.sql 01-pagila-schema.sql
fetch pagila-data.sql 02-pagila-data.sql

echo "Pagila ready in $DEST"

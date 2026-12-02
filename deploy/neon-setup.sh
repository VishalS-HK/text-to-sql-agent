#!/usr/bin/env bash
# Loads Pagila into a Neon database and creates the agent's read-only login.
#
#   NEON_OWNER_URL='postgresql://neondb_owner:...@ep-xxx.region.aws.neon.tech/neondb?sslmode=require' \
#     ./deploy/neon-setup.sh
#
# NEON_OWNER_URL is the owner's connection string from the Neon console (Connect →
# the *direct* one, not "pooled"). It is only used here, never by the app. At the end
# the script prints the DATABASE_URL for the app: the read-only login, new password.
# Needs psql and openssl. Running it again skips the load and rotates the password.
set -euo pipefail

: "${NEON_OWNER_URL:?Set NEON_OWNER_URL to the Neon owner connection string}"
cd "$(dirname "$0")/.."
psql_owner() { psql "$NEON_OWNER_URL" --quiet -v ON_ERROR_STOP=1 "$@"; }

./docker/fetch_pagila.sh

if [[ -n "$(psql_owner -tAc "SELECT to_regclass('public.film')")" ]]; then
  echo "✓ Pagila already loaded, skipping"
else
  echo "↓ loading Pagila (a minute or two)"
  # The dump assigns everything to a role named postgres, which Neon doesn't have:
  # drop those lines, and the tables belong to the owner who loads them.
  sed '/OWNER TO postgres;/d' docker/initdb/01-pagila-schema.sql | psql_owner >/dev/null
  psql_owner -f docker/initdb/02-pagila-data.sql >/dev/null
fi

password="$(openssl rand -hex 24)"
psql_owner -v ro_password="$password" -f deploy/neon-readonly-role.sql
echo "✓ read-only role agent_ro ready"

# Same host, database and options (Neon's sslmode=require) as the owner URL, with the
# agent's login and psycopg's driver name.
re='^postgres(ql)?://[^@]+@([^/?]+)/([^?]+)(\?.*)?$'
[[ "$NEON_OWNER_URL" =~ $re ]] || { echo "Couldn't parse NEON_OWNER_URL" >&2; exit 1; }
host="${BASH_REMATCH[2]}" db="${BASH_REMATCH[3]}" options="${BASH_REMATCH[4]:-}"
url="postgresql+psycopg://agent_ro:${password}@${host}/${db}${options}"

# Prove the login works, and that it really can't write.
psql "${url/+psycopg/}" -tAc "SELECT count(*) || ' films' FROM film"
if psql "${url/+psycopg/}" -tAc "CREATE TABLE t_should_fail (x int)" 2>/dev/null; then
  echo "✗ agent_ro could create a table: check the grants" >&2; exit 1
fi
echo "✓ agent_ro can read and cannot write"

echo
echo "Set this as the app's DATABASE_URL (keep it secret), e.g.:"
echo "  fly secrets set DATABASE_URL='$url'"

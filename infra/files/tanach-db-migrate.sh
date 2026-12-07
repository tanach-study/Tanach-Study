#!/bin/bash
# Usage: sudo tanach-db-migrate check|copy|cutover yes
#
# Moves the production data from the old database instance (studydata) to its
# encrypted replacement (studydata-new). Run by hand on the app server (Session
# Manager); every Deploy installs the current copy in /usr/local/bin. The server
# is the only machine that can reach the databases, and it already holds their
# credentials. A cutover takes minutes, so start it detached so a dropped
# session cannot interrupt it:
#   sudo systemd-run --unit=tanach-db-migrate --collect /usr/local/bin/tanach-db-migrate cutover yes
#   sudo journalctl -fu tanach-db-migrate
#
#   check    Read only. Describes the instances and, if the copy has been made,
#            compares row counts and sequences between old and new.
#   copy     Rehearsal. Prepares the new instance (master password, app and
#            Datadog roles, ownership), dumps the old database and restores it
#            into the new one, then compares row counts and sequences and runs
#            the app image's migration check against it. The app keeps serving
#            from the old database and nothing it uses changes, so this can be
#            repeated; every run replaces the new instance's data.
#   cutover  The same copy with the app stopped (so nothing is written during
#            it), then swaps the names: studydata becomes studydata-old and
#            studydata-new becomes studydata, so DB_HOST does not change.
#            Restarts the app and checks it answers. If anything fails after
#            the app is stopped, the names are put back and the app restarted
#            against the old database. Needs the word "yes" after "cutover".
#
# Secrets are passed to the Postgres client containers through the environment
# (never on a command line), and the dump is deleted when the script exits.
set -euo pipefail

. /etc/tanach-study/deploy.conf

MODE="${1:?usage: tanach-db-migrate check|copy|cutover yes}"
ENV_FILE=/etc/tanach-study/env
APP=tanach-study
PG_IMAGE="${PG_IMAGE:-postgres:18}"
OLD_ID=studydata
NEW_ID=studydata-new
RETIRED_ID=studydata-old
WORK=/var/lib/tanach-db-migrate
DD_SSM_PATH="${DD_SSM_PATH:-$(dirname "$SSM_PATH")/datadog}"

env_value() {
  grep "^$1=" "$ENV_FILE" | head -n1 | cut -d= -f2-
}

DB_NAME=$(env_value DB_NAME)
DB_USER=$(env_value DB_USER)
DB_PASSWORD=$(env_value DB_PASSWORD)
DB_HOST=$(env_value DB_HOST)
DB_PORT=$(env_value DB_PORT)
DB_PORT="${DB_PORT:-5432}"
for v in DB_NAME DB_USER DB_PASSWORD DB_HOST; do
  [ -n "${!v}" ] || { echo "$v is empty in $ENV_FILE" >&2; exit 1; }
done

log() { echo "== $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

# ---- RDS ------------------------------------------------------------------

rds() { aws rds --region "$REGION" "$@"; }

# rds_get <instance> <JMESPath under DBInstances[0]>; fails if there is no such instance
rds_get() {
  rds describe-db-instances --db-instance-identifier "$1" \
    --query "DBInstances[0].$2" --output text 2>/dev/null
}

rds_exists() { rds_get "$1" DBInstanceIdentifier >/dev/null; }

wait_until() { # wait_until <description> <seconds> <command...>
  local what=$1 limit=$2 waited=0
  shift 2
  until "$@"; do
    [ "$waited" -lt "$limit" ] || die "timed out waiting for $what"
    sleep 10
    waited=$((waited + 10))
  done
}

is_available() { [ "$(rds_get "$1" DBInstanceStatus || true)" = available ]; }
is_gone() { ! rds_exists "$1"; }

rename_instance() { # rename_instance <from> <to>
  log "Renaming $1 to $2"
  rds modify-db-instance --db-instance-identifier "$1" \
    --new-db-instance-identifier "$2" --apply-immediately >/dev/null
  wait_until "$1 to disappear" 900 is_gone "$1"
  wait_until "$2 to be available" 1200 is_available "$2"
}

# ---- Postgres clients (containers, so the server needs no Postgres install) --

# run_pg <host> <user> <password> <tool> <args...>; stdin passes through
run_pg() {
  local host=$1 user=$2 pw=$3 tool=$4
  shift 4
  PGPASSWORD="$pw" PGSSLMODE="${PGSSLMODE:-require}" APP_USER="$DB_USER" APP_PW="$DB_PASSWORD" DD_PW="${DD_PW:-}" \
    docker run --rm -i -e PGPASSWORD -e APP_USER -e APP_PW -e DD_PW -e PGSSLMODE \
    -v "$WORK:/work" "$PG_IMAGE" "$tool" -h "$host" -p "$DB_PORT" -U "$user" "$@"
}

# sql <host> <user> <password> <query>: one value per line, no headers
sql() {
  local host=$1 user=$2 pw=$3
  shift 3
  run_pg "$host" "$user" "$pw" psql -d "$DB_NAME" -X -v ON_ERROR_STOP=1 -Atq -c "$1"
}

# The same listing on both sides makes a plain text comparison enough.
ROW_COUNTS_SQL="select format('select %L, count(*) from %I.%I', schemaname||'.'||tablename, schemaname, tablename) from pg_tables where schemaname = 'public' order by 1 \\gexec"
SEQUENCES_SQL="select sequencename, last_value from pg_sequences where schemaname = 'public' order by 1"

row_counts() { # row_counts <host> <user> <password>
  run_pg "$1" "$2" "$3" psql -d "$DB_NAME" -X -v ON_ERROR_STOP=1 -Atq -f - <<< "$ROW_COUNTS_SQL"
}

# compare_data <old host> <new host>: row counts and sequences must be identical
compare_data() {
  local old=$1 new=$2
  diff <(row_counts "$old" "$DB_USER" "$DB_PASSWORD") <(row_counts "$new" "$DB_USER" "$DB_PASSWORD") \
    || die "row counts differ between old and new"
  diff <(sql "$old" "$DB_USER" "$DB_PASSWORD" "$SEQUENCES_SQL") \
    <(sql "$new" "$DB_USER" "$DB_PASSWORD" "$SEQUENCES_SQL") \
    || die "sequences differ between old and new"
  echo "Row counts and sequences match: $(row_counts "$old" "$DB_USER" "$DB_PASSWORD" | wc -l) tables," \
    "$(row_counts "$old" "$DB_USER" "$DB_PASSWORD" | awk -F'|' '{s+=$2} END {print s}') rows"
}

# ---- Preparing the new instance ---------------------------------------------

NEW_MASTER=""
NEW_MASTER_PASSWORD=""

# Sets the new instance's master password (nobody knows the one Terraform
# created) and waits until it works. The master user is the app's own user when
# they are the same, otherwise the password is random and thrown away: the app
# connects as DB_USER from here on.
set_master_password() {
  local host=$1
  NEW_MASTER=$(rds_get "$NEW_ID" MasterUsername)
  if [ "$NEW_MASTER" = "$DB_USER" ]; then
    NEW_MASTER_PASSWORD=$DB_PASSWORD
  else
    NEW_MASTER_PASSWORD=$(openssl rand -hex 24)
  fi

  if [ "$NEW_MASTER" = "$DB_USER" ] \
    && sql "$host" "$NEW_MASTER" "$NEW_MASTER_PASSWORD" "select 1" >/dev/null 2>&1; then
    return 0
  fi

  log "Setting the master password on $NEW_ID"
  (
    umask 077
    jq -n --arg id "$NEW_ID" --arg pw "$NEW_MASTER_PASSWORD" \
      '{DBInstanceIdentifier: $id, MasterUserPassword: $pw, ApplyImmediately: true}' > "$WORK/modify.json"
  )
  rds modify-db-instance --cli-input-json "file://$WORK/modify.json" >/dev/null
  rm -f "$WORK/modify.json"
  # RDS moves through "resetting-master-credentials"; the password working is
  # the signal that matters, so poll it rather than the status.
  sleep 20
  master_works() { sql "$host" "$NEW_MASTER" "$NEW_MASTER_PASSWORD" "select 1" >/dev/null 2>&1; }
  wait_until "the new master password to work" 600 master_works
}

ROLES_SQL=$(cat <<'SQL'
\getenv app_user APP_USER
\getenv app_pw APP_PW
\getenv dd_pw DD_PW
select format('create role %I login', :'app_user')
  where not exists (select 1 from pg_roles where rolname = :'app_user') \gexec
select format('alter role %I login password %L', :'app_user', :'app_pw') \gexec
select format('grant %I to %I with set true', :'app_user', current_user)
  where :'app_user' <> current_user \gexec
select format('alter database %I owner to %I', current_database(), :'app_user') \gexec
select format('alter schema public owner to %I', :'app_user') \gexec
select 'create role datadog login'
  where :'dd_pw' <> '' and not exists (select 1 from pg_roles where rolname = 'datadog') \gexec
select format('alter role datadog login password %L', :'dd_pw') where :'dd_pw' <> '' \gexec
select 'grant pg_monitor to datadog'
  where exists (select 1 from pg_roles where rolname = 'datadog') \gexec
SQL
)

prepare_new() {
  local host=$1
  set_master_password "$host"
  DD_PW=$(aws ssm get-parameter --region "$REGION" --name "$DD_SSM_PATH/DD_POSTGRES_PASSWORD" \
    --with-decryption --query Parameter.Value --output text 2>/dev/null || true)
  export DD_PW
  log "Creating roles on $NEW_ID ($DB_USER owns $DB_NAME; datadog role: $([ -n "$DD_PW" ] && echo yes || echo "no password found, skipped"))"
  run_pg "$host" "$NEW_MASTER" "$NEW_MASTER_PASSWORD" psql -d "$DB_NAME" -X -v ON_ERROR_STOP=1 -q -f - \
    <<< "$ROLES_SQL"
}

# ---- Checks and the copy ----------------------------------------------------

describe() {
  local id
  for id in "$OLD_ID" "$NEW_ID" "$RETIRED_ID"; do
    if rds_exists "$id"; then
      printf '%-14s %s\n' "$id" "$(rds_get "$id" '[DBInstanceStatus, EngineVersion, DBInstanceClass, AllocatedStorage, StorageType, StorageEncrypted, Endpoint.Address]')"
    else
      printf '%-14s (does not exist)\n' "$id"
    fi
  done
}

collation() { sql "$1" "$2" "$3" "select datcollate||' '||datctype||' '||pg_encoding_to_char(encoding) from pg_database where datname = current_database()"; }

preflight() {
  [ "$(rds_get "$OLD_ID" Endpoint.Address)" = "$DB_HOST" ] \
    || die "DB_HOST ($DB_HOST) is not $OLD_ID's endpoint; has the swap already happened?"
  [ "$(rds_get "$OLD_ID" StorageEncrypted)" = False ] || die "$OLD_ID is already encrypted; has the swap already happened?"
  [ "$(rds_get "$NEW_ID" StorageEncrypted)" = True ] || die "$NEW_ID is missing or not encrypted"
  is_available "$OLD_ID" || die "$OLD_ID is not available"
  is_available "$NEW_ID" || die "$NEW_ID is not available"
  ! rds_exists "$RETIRED_ID" || die "$RETIRED_ID exists; a swap already happened or one was interrupted"
  mkdir -p "$WORK"
  chmod 0700 "$WORK"
  trap finish EXIT
}

# Runs however the script ends. The dump holds all the data, so it never stays.
# If the app was stopped for a cutover that did not finish, put things back.
CUTOVER_ACTIVE=0
finish() {
  local status=$?
  trap - EXIT
  rm -rf "${WORK:?}"/*
  if [ "$CUTOVER_ACTIVE" = 1 ] && [ "$status" != 0 ]; then
    recover
  fi
  exit "$status"
}

# Dump the old database, restore it over whatever the new one holds, compare.
sync_data() {
  local new_host=$1
  log "Dumping $OLD_ID"
  run_pg "$DB_HOST" "$DB_USER" "$DB_PASSWORD" pg_dump -d "$DB_NAME" -Fc --no-owner --no-privileges \
    -f /work/db.dump
  # Extensions cannot be restored without a superuser. plpgsql is already there;
  # any other would need a decision, so stop rather than lose it.
  docker run --rm -v "$WORK:/work" "$PG_IMAGE" pg_restore -l /work/db.dump > "$WORK/all.list"
  if grep -E ' EXTENSION ' "$WORK/all.list" | grep -v plpgsql; then
    die "the dump contains extensions other than plpgsql"
  fi
  grep -v -E ' (COMMENT - )?EXTENSION - plpgsql|EXTENSION plpgsql' "$WORK/all.list" > "$WORK/restore.list" || true
  log "Restoring into $NEW_ID ($(du -h "$WORK/db.dump" | cut -f1) dump)"
  run_pg "$new_host" "$DB_USER" "$DB_PASSWORD" pg_restore -d "$DB_NAME" --clean --if-exists \
    --no-owner --no-privileges --single-transaction --exit-on-error -L /work/restore.list /work/db.dump
  log "Comparing old and new"
  compare_data "$DB_HOST" "$new_host"
}

app_image() { docker inspect --format '{{.Config.Image}}' "$APP"; }

healthy() {
  local host
  host=$(env_value HOST | cut -d, -f1)
  for _ in $(seq 1 30); do
    if curl -sf -H "Host: $host" http://127.0.0.1:8080/mishna-study/parts/ -o /dev/null; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# ---- Modes ------------------------------------------------------------------

mode_check() {
  describe
  mkdir -p "$WORK"
  local new_host
  new_host=$(rds_get "$NEW_ID" Endpoint.Address) || die "$NEW_ID does not exist"
  log "Old database"
  echo "collation/encoding: $(collation "$DB_HOST" "$DB_USER" "$DB_PASSWORD")"
  echo "roles: $(sql "$DB_HOST" "$DB_USER" "$DB_PASSWORD" "select string_agg(rolname, ', ' order by rolname) from pg_roles where rolname !~ '^(pg_|rds)'")"
  row_counts "$DB_HOST" "$DB_USER" "$DB_PASSWORD" | tr '\n' ' '
  echo
  log "New database"
  if collation "$new_host" "$DB_USER" "$DB_PASSWORD" >/dev/null 2>&1; then
    echo "collation/encoding: $(collation "$new_host" "$DB_USER" "$DB_PASSWORD")"
    compare_data "$DB_HOST" "$new_host"
  else
    echo "Cannot connect as $DB_USER; the new instance has not been prepared. Run copy."
  fi
}

mode_copy() {
  preflight
  describe
  local new_host
  new_host=$(rds_get "$NEW_ID" Endpoint.Address)
  prepare_new "$new_host"
  local old_coll new_coll
  old_coll=$(collation "$DB_HOST" "$DB_USER" "$DB_PASSWORD")
  new_coll=$(collation "$new_host" "$DB_USER" "$DB_PASSWORD")
  [ "$old_coll" = "$new_coll" ] || die "collation/encoding differ: old '$old_coll', new '$new_coll'"
  echo "collation/encoding: $old_coll"
  echo "roles on the old database: $(sql "$DB_HOST" "$DB_USER" "$DB_PASSWORD" "select string_agg(rolname, ', ' order by rolname) from pg_roles where rolname !~ '^(pg_|rds)'")"
  sync_data "$new_host"
  log "Running the app's migration check against $NEW_ID"
  docker run --rm --env-file "$ENV_FILE" -e "DB_HOST=$new_host" "$(app_image)" \
    python manage.py migrate --check
  log "Copy done. $OLD_ID is untouched and still serving."
}

recover() {
  set +e
  echo "FAILED: putting the database names back and restarting the app" >&2
  if rds_exists "$RETIRED_ID"; then
    if rds_exists "$OLD_ID"; then
      rename_instance "$OLD_ID" "$NEW_ID"
    fi
    rename_instance "$RETIRED_ID" "$OLD_ID"
  fi
  docker start "$APP" >/dev/null || true
  if healthy; then
    echo "The app is back on $OLD_ID" >&2
  else
    echo "The app did not answer after the rollback; check the server" >&2
  fi
}

mode_cutover() {
  preflight
  describe
  local new_host old_coll new_coll
  new_host=$(rds_get "$NEW_ID" Endpoint.Address)
  prepare_new "$new_host"
  old_coll=$(collation "$DB_HOST" "$DB_USER" "$DB_PASSWORD")
  new_coll=$(collation "$new_host" "$DB_USER" "$DB_PASSWORD")
  [ "$old_coll" = "$new_coll" ] || die "collation/encoding differ: old '$old_coll', new '$new_coll'"

  local image
  image=$(app_image)
  log "Stopping the app (outage starts)"
  docker stop "$APP" >/dev/null
  CUTOVER_ACTIVE=1

  sync_data "$new_host"
  rename_instance "$OLD_ID" "$RETIRED_ID"
  rename_instance "$NEW_ID" "$OLD_ID"

  log "Waiting for $DB_HOST to answer from the new instance"
  new_version() { sql "$DB_HOST" "$DB_USER" "$DB_PASSWORD" "select version()" 2>/dev/null | grep -q 'PostgreSQL 18'; }
  wait_until "$DB_HOST to resolve to the new instance" 600 new_version
  compare_data "$(rds_get "$RETIRED_ID" Endpoint.Address)" "$DB_HOST"

  docker run --rm --env-file "$ENV_FILE" "$image" python manage.py migrate --check
  docker start "$APP" >/dev/null
  healthy || die "the app did not answer on the new database"
  CUTOVER_ACTIVE=0
  log "Cut over. $OLD_ID is the new encrypted instance; the old one is $RETIRED_ID (kept, deletion protected)."
  describe
}

case "$MODE" in
  check) mode_check ;;
  copy) mode_copy ;;
  cutover)
    [ "${2:-}" = yes ] || die "a cutover stops the app; run: tanach-db-migrate cutover yes"
    mode_cutover
    ;;
  *) die "unknown mode '$MODE'; use check, copy or cutover" ;;
esac

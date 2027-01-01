#!/bin/bash
# Used by the image in this folder.
#   create   dumps, restores the dump into a throwaway database, encrypts it, sends it and reads it back
#   check    fails unless a recent backup is there
# DATABASE_OWNER_URL, BACKUP_PLACE (an rclone folder), BACKUP_PUBLIC_KEY (age) and KEEP_DAYS are set from outside.
set -euo pipefail
umask 077

create() {
  work=$(mktemp -d)
  trap 'pg_ctl -D "$work/data" -m immediate stop > /dev/null 2>&1 || true; rm -rf "$work"' EXIT
  local name file=$work/copy.dump sum source
  name="toolnest-$(date -u +%Y%m%dT%H%M%SZ).dump.age"
  # The application's scheme names its Python driver, which pg_dump does not know.
  source=${DATABASE_OWNER_URL/postgresql+psycopg:/postgresql:}
  # In the environment, so that no process list shows the password.
  PGDATABASE=$source bash -c 'exec pg_dump --format=custom --schema=public -d "$PGDATABASE"' > "$file"

  # A copy that was never restored is only a hope. This server listens nowhere but in its folder.
  initdb -D "$work/data" -A trust > /dev/null
  pg_ctl -D "$work/data" -w -o "-c listen_addresses='' -k $work" start > /dev/null
  export PGHOST=$work
  createdb restored
  psql -q -d restored -c 'DROP SCHEMA public CASCADE'
  pg_restore -d restored --no-owner --no-privileges --exit-on-error --single-transaction "$file"
  psql -d restored -v ON_ERROR_STOP=1 -At \
    -c "SELECT 'jobs: ' || count(*) FROM jobs" -c "SELECT 'files: ' || count(*) FROM files" \
    -c "SELECT 'schema version: ' || version_num FROM alembic_version"

  age --encrypt --recipient "$BACKUP_PUBLIC_KEY" --output "$work/copy.age" "$file"
  rclone copyto "$work/copy.age" "$BACKUP_PLACE/$name"
  # Read back, because only what arrived counts.
  sum=$(sha256sum < "$work/copy.age")
  [ "$(rclone cat "$BACKUP_PLACE/$name" | sha256sum)" = "$sum" ] || { echo "The copy that arrived is different" >&2; exit 1; }
  # Only now, so that a failing backup never costs an old one.
  rclone delete --min-age "${KEEP_DAYS:-30}d" --include "toolnest-*Z.dump.age" "$BACKUP_PLACE"
  echo "Restored without errors, encrypted and sent: $name"
}

check() {
  local recent
  recent=$(rclone lsf --max-age 26h --min-size 1 --include "toolnest-*Z.dump.age" "$BACKUP_PLACE" | sort | tail -n 1)
  [ -n "$recent" ] || { echo "No backup within 26 hours" >&2; exit 1; }
  [ "$(rclone cat --head 21 "$BACKUP_PLACE/$recent")" = "age-encryption.org/v1" ] || { echo "$recent is not encrypted" >&2; exit 1; }
  echo "Newest backup: $recent, of $(rclone lsf --include "toolnest-*Z.dump.age" "$BACKUP_PLACE" | wc -l)"
}

case "${1:-}" in
  create | check) "$1" ;;
  *) sed -n '3,5p' "$0" >&2; exit 2 ;;
esac

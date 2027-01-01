#!/bin/bash
# Copies the database, and proves that a copy can be restored. Run it from deploy/. See README.md.
#   bash backup.sh create /var/backups/toolnest       a new copy; deletes its own after KEEP_DAYS (7)
#   bash backup.sh check /var/backups/toolnest/X.dump restores X into a throwaway database
#   bash backup.sh send /var/backups/toolnest REMOTE:BUCKET    encrypts the newest copy and sends it elsewhere
#   bash backup.sh open X.dump.age PRIVATE_KEY FOLDER          decrypts X. Never on the server: see README.md
# None changes the running database. User files are never part of a copy.
set -euo pipefail
umask 077

create() {
  local folder=$1 name
  # "part" and "box" are not local, because the traps need them after the function has ended.
  mkdir -p "$folder"
  name="toolnest-$(date -u +%Y%m%dT%H%M%SZ).dump"
  part="$folder/.$name.part"
  if [ -e "$folder/$name" ] || [ -e "$part" ]; then echo "$name already exists" >&2; exit 1; fi
  trap 'rm -f "$part"' EXIT
  docker compose exec -T postgres pg_dump -U postgres -d toolnest --format=custom > "$part"
  # An incomplete file has no readable list of contents.
  docker compose exec -T postgres pg_restore --list < "$part" | grep -q "TABLE DATA public jobs"
  (cd "$folder" && mv -n ".$name.part" "$name" && sha256sum "$name" > "$name.sha256")
  # Only now, so that a failing backup never costs an old one.
  find "$folder" -maxdepth 1 -type f \( -name "toolnest-*Z.dump" -o -name "toolnest-*Z.dump.sha256" \) \
    -mmin "+$((${KEEP_DAYS:-7} * 1440))" -delete
  echo "Saved $folder/$name"
}

send() {
  local folder=$1 place=$2 key=${BACKUP_PUBLIC_KEY:-/etc/toolnest/backup-public-key} newest sum
  newest=$(find "$folder" -maxdepth 1 -type f -name "toolnest-*Z.dump" | sort | tail -n 1)
  if [ -z "$newest" ]; then echo "No backup in $folder" >&2; exit 1; fi
  (cd "$folder" && sha256sum --check --quiet "$(basename "$newest").sha256")
  part=$(mktemp -d "$folder/.send.XXXXXX")
  trap 'rm -rf "$part"' EXIT
  # For a public key only, so nothing on this server can open the copy again.
  age --encrypt --recipients-file "$key" --output "$part/copy.age" "$newest"
  rclone copyto "$part/copy.age" "$place/$(basename "$newest").age"
  # Read back, because only what arrived counts.
  sum=$(sha256sum < "$part/copy.age")
  if [ "$(rclone cat "$place/$(basename "$newest").age" | sha256sum)" != "$sum" ]; then
    echo "The copy that arrived is different" >&2; exit 1
  fi
  touch -r "$newest" "$folder/last-sent"
  echo "Sent $(basename "$newest").age"
}

open() {
  local file=$1 key=$2 folder=$3 name
  name=$(basename "$file" .age)
  mkdir -p "$folder"
  if [ -e "$folder/$name" ]; then echo "$folder/$name already exists" >&2; exit 1; fi
  # age refuses a copy that was changed or cut off.
  part="$folder/.$name.part"
  trap 'rm -f "$part"' EXIT
  age --decrypt --identity "$key" --output "$part" "$file"
  (cd "$folder" && mv -n ".$name.part" "$name" && sha256sum "$name" > "$name.sha256")
  echo "Saved $folder/$name"
}

check() {
  local file=$1 image
  (cd "$(dirname "$file")" && sha256sum --check --quiet "$(basename "$file").sha256")
  image=$(docker compose config --images postgres | grep postgres)
  # In memory and without a network. The start script and accounts are the real ones, with passwords
  # that are used nowhere else.
  box=$(docker run -d --rm --network none --tmpfs /var/lib/postgresql/data --memory 1g \
    -e POSTGRES_DB=toolnest -e POSTGRES_PASSWORD=throwaway \
    -v "$PWD/postgres-init.sh:/init.sh:ro" "$image")
  trap 'docker rm -f "$box" > /dev/null' EXIT
  # Over TCP, because the temporary server that sets up the database does not listen there.
  for _ in $(seq 60); do
    docker exec "$box" pg_isready -q -h 127.0.0.1 -U postgres -d toolnest && break
    sleep 1
  done
  docker exec "$box" sh -c 'mkdir -p /run/secrets && for name in owner app; do echo throwaway > "/run/secrets/postgres_${name}_password"; done
    POSTGRES_USER=postgres sh /init.sh' > /dev/null
  docker exec -i "$box" pg_restore -U postgres -d toolnest --exit-on-error --single-transaction < "$file"
  # Read by the application's own account, which shows that its rights were restored too.
  docker exec "$box" psql -U toolnest_app -d toolnest -v ON_ERROR_STOP=1 -At \
    -c "SELECT 'jobs: ' || count(*) FROM jobs" -c "SELECT 'files: ' || count(*) FROM files"
  docker exec "$box" psql -U postgres -d toolnest -v ON_ERROR_STOP=1 -At \
    -c "SELECT 'schema version: ' || version_num FROM alembic_version"
  echo "Restored without errors: $file"
}

case "${1:-} $#" in
  "create 2" | "check 2" | "send 3" | "open 4") "$@" ;;
  *) sed -n '2,7p' "$0" >&2; exit 2 ;;
esac

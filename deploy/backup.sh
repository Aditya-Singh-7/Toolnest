#!/bin/bash
# Copies the database, and proves that a copy can be restored. Run it from deploy/. See README.md.
#   bash backup.sh create /var/backups/toolnest       a new copy; deletes its own after KEEP_DAYS (7)
#   bash backup.sh check /var/backups/toolnest/X.dump restores X into a throwaway database
# Neither changes the running database. User files are never part of a copy.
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
  "create 2" | "check 2") "$1" "$2" ;;
  *) sed -n '2,5p' "$0" >&2; exit 2 ;;
esac

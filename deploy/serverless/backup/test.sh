#!/bin/bash
# Tests the accounts, the migrations and the backup job together, on the PostgreSQL version that Neon runs.
#   bash test.sh BACKEND_IMAGE BACKUP_IMAGE
# Everything is its own, holds no real data, and is removed afterwards.
set -euo pipefail
export MSYS_NO_PATHCONV=1
backend=$1 backup=$2 db=toolnest-backup-test out=toolnest-backup-test
here=$(cd "$(dirname "$0")" && pwd)
clean() { docker rm -f "$db" > /dev/null 2>&1 || true; docker volume rm "$out" > /dev/null 2>&1 || true; }
trap clean EXIT
clean
ok() { echo "ok    $1"; }
fail() { echo "WRONG $1" >&2; exit 1; }

docker volume create "$out" > /dev/null
# The same image as the job, so the server has the version of pg_dump.
docker run -d --name "$db" --tmpfs /var/lib/postgresql -e POSTGRES_PASSWORD=test -u root --entrypoint docker-entrypoint.sh "$backup" postgres > /dev/null
for _ in $(seq 60); do docker exec "$db" pg_isready -h 127.0.0.1 -U postgres -q && break; sleep 0.5; done
# Neon's first account is no superuser either.
docker exec "$db" psql -q -U postgres -v ON_ERROR_STOP=1 -c "CREATE ROLE neon LOGIN CREATEDB CREATEROLE"
docker exec "$db" psql -q -U neon -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE app"
docker exec -i "$db" psql -q -U neon -d app -v prefix=t -v owner_password=owner -v app_password=app < "$here/../neon-roles.sql"
url=postgresql+psycopg://t_owner:owner@127.0.0.1/app
docker run --rm --network "container:$db" -e ENVIRONMENT=test -e "DATABASE_URL=$url" -e REDIS_URL=redis://unused \
  -e HEALTH_TOKEN=local-only-placeholder-not-a-real-token "$backend" python -m alembic upgrade head > /dev/null 2>&1
ok "accounts and migrations"
app() { docker exec "$db" psql -At -U t_app -d app -v ON_ERROR_STOP=1 -c "$1" 2> /dev/null; }
app "INSERT INTO counters VALUES ('marker', 42, now())" > /dev/null || fail "the application can write rows"
for sql in "CREATE TABLE x (a int)" "DROP TABLE counters" "ALTER TABLE jobs ADD x int"; do
  app "$sql" > /dev/null && fail "the application may not: $sql"
done
ok "the application's account writes rows and changes no tables"

shell() { docker run --rm -i -u root --entrypoint bash -v "$out:/out" "$backup" -euc "$1"; }
public=$(shell 'chown postgres /out; age-keygen -o /out/private 2> /dev/null; age-keygen -y /out/private' | tr -d '\r')
job() {
  docker run --rm --network "container:$db" -v "$out:/out" -e BACKUP_PLACE=/out/place -e KEEP_DAYS=30 \
    -e "BACKUP_PUBLIC_KEY=$public" -e "DATABASE_OWNER_URL=$url" "$backup" "$1" 2>&1
}
job check > /dev/null && fail "a missing backup is noticed"
job create || fail "a backup is made"
# An old backup of ours goes; a file of somebody else stays.
shell 'cd /out/place; cp toolnest-*.age toolnest-20200101T000000Z.dump.age; echo keep > other.txt
  touch -d 2020-01-01 toolnest-2020* other.txt; chown postgres ./*'
sleep 1
job create > /dev/null && job check || fail "a second backup is made and found"
[ "$(shell 'ls /out/place | grep -c toolnest-2020 || true; ls /out/place/other.txt' | tr '\n' ' ')" = "0 /out/place/other.txt " ] \
  || fail "only old backups are deleted"
ok "backups are made, found and pruned"

# What a person does after losing the database, as in SERVERLESS_BACKUP_RESTORE.md: a new database with the same
# accounts, then the copy as their owner. The list leaves out the schema "public", which a new database has.
docker exec "$db" psql -q -U neon -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE restored"
docker exec -i "$db" psql -q -U neon -d restored -v prefix=r -v owner_password=owner -v app_password=app < "$here/../neon-roles.sql"
docker run --rm --network "container:$db" -u root -v "$out:/out" --entrypoint bash "$backup" -euc '
  age --decrypt --identity /out/private --output /tmp/copy.dump "$(ls /out/place/*.age | tail -n 1)"
  pg_restore --list /tmp/copy.dump | grep -v "SCHEMA.* public" > /tmp/list
  pg_restore --use-list /tmp/list --no-owner --no-privileges --exit-on-error --single-transaction \
    -d "postgresql://r_owner:owner@127.0.0.1/restored" /tmp/copy.dump'
read_back() { docker exec "$db" psql -At -U r_app -d restored -v ON_ERROR_STOP=1 -c "$1"; }
[ "$(read_back "SELECT value FROM counters WHERE key = 'marker'")" = 42 ] || fail "the restored database holds the data"
read_back "UPDATE counters SET value = 43" > /dev/null || fail "the application can use the restored database"
ok "the copy was decrypted and restored, and the application's account can use it"

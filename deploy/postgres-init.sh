#!/bin/sh
# Creates the two accounts the application uses, when the database is first set up.
#   toolnest_owner  owns the tables; used by migrations only
#   toolnest_app    reads and writes rows; cannot create, change or drop tables
# psql reads the passwords from the secret files itself, so no command line contains them.
# No "set -u": PostgreSQL's start script may read this file into itself.
set -e

psql -v ON_ERROR_STOP=1 --no-psqlrc --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\set owner_password `cat /run/secrets/postgres_owner_password`
\set app_password `cat /run/secrets/postgres_app_password`
CREATE ROLE toolnest_owner LOGIN PASSWORD :'owner_password';
CREATE ROLE toolnest_app LOGIN PASSWORD :'app_password';
REVOKE ALL ON DATABASE toolnest FROM PUBLIC;
GRANT CONNECT ON DATABASE toolnest TO toolnest_owner, toolnest_app;
ALTER SCHEMA public OWNER TO toolnest_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO toolnest_app;
ALTER DEFAULT PRIVILEGES FOR ROLE toolnest_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO toolnest_app;
ALTER DEFAULT PRIVILEGES FOR ROLE toolnest_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO toolnest_app;
SQL

-- The two accounts of the application, as in ../postgres-init.sh. Run it once on the new database with
-- psql, signed in as the owner of the Neon project:
--   psql "$NEON_URL" -v owner_password=... -v app_password=... -f neon-roles.sql
--   toolnest_owner  owns the tables; used by migrations and backups only
--   toolnest_app    reads and writes rows; cannot create, change or drop tables
\set ON_ERROR_STOP on
CREATE ROLE toolnest_owner LOGIN PASSWORD :'owner_password';
CREATE ROLE toolnest_app LOGIN PASSWORD :'app_password';
SELECT current_database() AS db \gset
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO toolnest_owner, toolnest_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO toolnest_owner;
GRANT USAGE ON SCHEMA public TO toolnest_app;
-- Neon's first account is no superuser, so it must belong to a role to change that role's defaults.
GRANT toolnest_owner TO CURRENT_USER;
ALTER DEFAULT PRIVILEGES FOR ROLE toolnest_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO toolnest_app;
ALTER DEFAULT PRIVILEGES FOR ROLE toolnest_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO toolnest_app;

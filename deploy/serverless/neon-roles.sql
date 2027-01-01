-- The two accounts of the application, as in ../postgres-init.sh. Run it once on the new database with
-- psql, signed in as the owner of the Neon project:
--   psql "$NEON_URL" -v prefix=toolnest_staging -v owner_password=... -v app_password=... -f neon-roles.sql
--   PREFIX_owner  owns the tables; used by migrations and backups only
--   PREFIX_app    reads and writes rows; cannot create, change or drop tables
-- Accounts belong to the whole Neon project, not to one database. So staging and production need prefixes
-- of their own. Without one it is "toolnest".
\set ON_ERROR_STOP on
\if :{?prefix}
\else
\set prefix toolnest
\endif
\set owner :prefix _owner
\set app :prefix _app
CREATE ROLE :"owner" LOGIN PASSWORD :'owner_password';
CREATE ROLE :"app" LOGIN PASSWORD :'app_password';
SELECT current_database() AS db \gset
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO :"owner", :"app";
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO :"owner";
GRANT USAGE ON SCHEMA public TO :"app";
-- Neon's first account is no superuser, so it must belong to a role to change that role's defaults.
GRANT :"owner" TO CURRENT_USER;
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO :"app";

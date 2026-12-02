-- The agent's read-only login on Neon: the same rules as docker/initdb/03-readonly-role.sql,
-- but with a random password (passed in by neon-setup.sh as :'ro_password') and
-- for whatever the database is called (Neon's default is neondb, not pagila).
-- Safe to run again: it creates the role only once, and sets a new password each time.

SELECT 'CREATE ROLE agent_ro LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_ro')
\gexec

ALTER ROLE agent_ro LOGIN PASSWORD :'ro_password';

SELECT format('GRANT CONNECT ON DATABASE %I TO agent_ro', current_database())
\gexec
GRANT USAGE ON SCHEMA public TO agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO agent_ro;

ALTER ROLE agent_ro SET default_transaction_read_only = on;
ALTER ROLE agent_ro SET statement_timeout = '5s';

-- A dedicated login for the agent that can only READ.
-- Even if the LLM writes a bad query (or someone tricks it), the database
-- itself refuses writes. This is our last line of defence; sqlglot checks come first.

CREATE ROLE agent_ro LOGIN PASSWORD 'agent_ro';

GRANT CONNECT ON DATABASE pagila TO agent_ro;
GRANT USAGE ON SCHEMA public TO agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO agent_ro;

-- Every transaction this role opens is read-only, and no query may run over 5 seconds.
ALTER ROLE agent_ro SET default_transaction_read_only = on;
ALTER ROLE agent_ro SET statement_timeout = '5s';

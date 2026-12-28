CREATE TABLE IF NOT EXISTS accounts (
    id text PRIMARY KEY, name text NOT NULL UNIQUE, domain text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS contacts (
    email text PRIMARY KEY, name text NOT NULL, account_id text NOT NULL REFERENCES accounts
);
-- The CRM record. Only an approved update changes it.
CREATE TABLE IF NOT EXISTS crm (
    account_id text NOT NULL REFERENCES accounts, field text NOT NULL, value text,
    PRIMARY KEY (account_id, field)
);
CREATE TABLE IF NOT EXISTS messages (
    id text PRIMARY KEY,                       -- from the source, so a second delivery is ignored
    source text NOT NULL, date date NOT NULL, author text NOT NULL, hint text NOT NULL,
    text text NOT NULL,
    account_id text REFERENCES accounts,       -- NULL: nothing says which company it is
    contact text REFERENCES contacts,
    link_reason text NOT NULL,
    same_as text REFERENCES messages           -- the same message under another ID
);
-- What the search looks through. Filled at the first search after a message came.
CREATE TABLE IF NOT EXISTS sentences (
    message_id text NOT NULL REFERENCES messages, place int NOT NULL,
    text text NOT NULL, vector real[] NOT NULL,
    words tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    PRIMARY KEY (message_id, place)
);
CREATE TABLE IF NOT EXISTS briefs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id text NOT NULL REFERENCES accounts,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    claims jsonb NOT NULL,                     -- one entry per topic, also when nothing was found
    refused jsonb NOT NULL                     -- what the model said and the checks didn't accept
);
CREATE TABLE IF NOT EXISTS updates (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id text NOT NULL REFERENCES accounts, field text NOT NULL,
    brief_id bigint NOT NULL REFERENCES briefs,
    old_value text, new_value text NOT NULL, sources jsonb NOT NULL,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'replaced')),
    decided_by text, written_value text,
    CHECK ((status IN ('approved', 'rejected')) = (decided_by IS NOT NULL)),
    CHECK ((status = 'approved') = (written_value IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON updates (account_id, field) WHERE status = 'pending';
-- One row for every change of the CRM, written in the same transaction as the change.
CREATE TABLE IF NOT EXISTS audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    idempotency_key text NOT NULL UNIQUE,
    account_id text NOT NULL REFERENCES accounts, field text NOT NULL,
    old_value text, new_value text NOT NULL, update_id bigint NOT NULL REFERENCES updates,
    actor text NOT NULL
);
CREATE OR REPLACE FUNCTION append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;
CREATE OR REPLACE TRIGGER append_only BEFORE UPDATE OR DELETE ON audit
    FOR EACH ROW EXECUTE FUNCTION append_only();

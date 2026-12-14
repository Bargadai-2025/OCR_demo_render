-- Login accounts and Admin-approved extraction results.
-- Additive only: creates new tables and indexes, never drops or rewrites existing data.

CREATE TABLE IF NOT EXISTS app_users (
    id             BIGSERIAL PRIMARY KEY,
    username       TEXT        NOT NULL,
    password_hash  TEXT        NOT NULL,
    role           TEXT        NOT NULL CHECK (role IN ('admin', 'user')),
    is_active      BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS app_users_username_lower_key ON app_users (lower(username));

CREATE TABLE IF NOT EXISTS approved_documents (
    id                        BIGSERIAL PRIMARY KEY,
    document_name             TEXT        NOT NULL,
    cin                       TEXT        NOT NULL,
    -- Case- and whitespace-normalized copies used for matching and uniqueness.
    document_name_normalized  TEXT        NOT NULL CHECK (length(document_name_normalized) > 0),
    cin_normalized            TEXT        NOT NULL CHECK (length(cin_normalized) > 0),
    result_kind               TEXT        NOT NULL CHECK (result_kind IN ('verification', 'extraction')),
    extracted_json            JSONB       NOT NULL,
    file_path                 TEXT        NOT NULL,
    document_hash             CHAR(64)    NOT NULL CHECK (document_hash ~ '^[0-9a-f]{64}$'),
    approved_by               BIGINT      NOT NULL REFERENCES app_users (id) ON DELETE RESTRICT,
    approved_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT approved_documents_name_cin_key UNIQUE (document_name_normalized, cin_normalized)
);

CREATE INDEX IF NOT EXISTS approved_documents_name_hash_idx
    ON approved_documents (document_name_normalized, document_hash);

-- Draft admin field corrections (intake workspace). Approved values are baked into approved_documents.extracted_json.

CREATE TABLE IF NOT EXISTS admin_intake_corrections (
    id                      BIGSERIAL PRIMARY KEY,
    admin_user_id           BIGINT      NOT NULL REFERENCES app_users (id) ON DELETE CASCADE,
    document_name           TEXT        NOT NULL,
    document_name_normalized TEXT       NOT NULL CHECK (length(document_name_normalized) > 0),
    run_scope               TEXT        NOT NULL CHECK (length(run_scope) > 0),
    cin_normalized            TEXT      NOT NULL DEFAULT '',
    doc_index               INT         NOT NULL CHECK (doc_index >= 0),
    field_label             TEXT        NOT NULL CHECK (length(field_label) > 0),
    document_type           TEXT        NOT NULL DEFAULT '',
    document_identity       JSONB       NOT NULL DEFAULT '{}'::jsonb,
    ocr_original            TEXT,
    corrected_value         TEXT        NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT admin_intake_corrections_scope_field_key
        UNIQUE (admin_user_id, document_name_normalized, run_scope, doc_index, field_label)
);

CREATE INDEX IF NOT EXISTS admin_intake_corrections_lookup_idx
    ON admin_intake_corrections (admin_user_id, document_name_normalized, run_scope);
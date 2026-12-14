-- Draft vs published saved records; company name for admin list; one published row per packet name.

ALTER TABLE approved_documents
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'published'
        CHECK (status IN ('draft', 'published'));

ALTER TABLE approved_documents
    ADD COLUMN IF NOT EXISTS company_name TEXT NOT NULL DEFAULT '';

CREATE UNIQUE INDEX IF NOT EXISTS approved_documents_published_name_key
    ON approved_documents (document_name_normalized)
    WHERE status = 'published';

CREATE INDEX IF NOT EXISTS approved_documents_status_name_idx
    ON approved_documents (status, document_name_normalized);
-- Reviewer decisions on Consistency Check rows ("Mark as Reviewed").
-- Additive only: creates one new table, never touches existing data.
--
-- One row is one reviewed field of one case, for one subject (the company or one individual).
-- `signature` fingerprints the values the reviewer saw. When the extracted values change, the
-- signature no longer matches and the field is open again instead of silently staying reviewed.

CREATE TABLE IF NOT EXISTS consistency_reviews (
    id               BIGSERIAL PRIMARY KEY,
    case_id          TEXT        NOT NULL CHECK (length(case_id) BETWEEN 1 AND 200),
    tab              TEXT        NOT NULL CHECK (length(tab) BETWEEN 1 AND 100),
    subject_key      TEXT        NOT NULL CHECK (length(subject_key) BETWEEN 1 AND 300),
    subject_label    TEXT        NOT NULL DEFAULT '',
    field_key        TEXT        NOT NULL CHECK (length(field_key) BETWEEN 1 AND 200),
    signature        TEXT        NOT NULL CHECK (length(signature) BETWEEN 1 AND 100),
    -- The values each document showed when the reviewer marked the field. Kept as an audit trail.
    values_snapshot  JSONB       NOT NULL DEFAULT '[]'::jsonb,
    reviewed_by      TEXT        NOT NULL,
    reviewed_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT consistency_reviews_row_key UNIQUE (case_id, tab, subject_key, field_key)
);

CREATE INDEX IF NOT EXISTS consistency_reviews_case_idx ON consistency_reviews (case_id);

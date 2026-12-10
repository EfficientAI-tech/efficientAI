"""Opt-in provider batch inference for call-import evaluations.

Adds ``inference_mode`` / ``batch_collecting`` on the evaluation and the
``eval_batch_jobs`` catalog table that tracks provider Batch API chunks.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

description = "Eval batch inference mode and eval_batch_jobs"
MIGRATION_SCOPE = "catalog"


def _table_exists(db: Session, table_name: str) -> bool:
    row = db.execute(
        text(
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = :table_name
            """
        ),
        {"table_name": table_name},
    ).first()
    return row is not None


def _column_exists(db: Session, table_name: str, column_name: str) -> bool:
    row = db.execute(
        text(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = :table_name
              AND column_name = :column_name
            """
        ),
        {"table_name": table_name, "column_name": column_name},
    ).first()
    return row is not None


def upgrade(db: Session):
    if _table_exists(db, "call_import_evaluations"):
        if not _column_exists(db, "call_import_evaluations", "inference_mode"):
            db.execute(
                text(
                    """
                    ALTER TABLE call_import_evaluations
                        ADD COLUMN inference_mode VARCHAR(16) NOT NULL DEFAULT 'sync'
                    """
                )
            )
        if not _column_exists(db, "call_import_evaluations", "batch_collecting"):
            db.execute(
                text(
                    """
                    ALTER TABLE call_import_evaluations
                        ADD COLUMN batch_collecting BOOLEAN NOT NULL DEFAULT false
                    """
                )
            )

    if not _table_exists(db, "eval_batch_jobs"):
        db.execute(
            text(
                """
                CREATE TABLE eval_batch_jobs (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    evaluation_id UUID NOT NULL
                        REFERENCES call_import_evaluations(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL DEFAULT 0,
                    attempt INTEGER NOT NULL DEFAULT 1,
                    provider VARCHAR(50) NOT NULL,
                    model VARCHAR(100) NOT NULL,
                    credential_id UUID NULL,
                    llm_bucket_key VARCHAR(512) NOT NULL DEFAULT '',
                    provider_batch_id VARCHAR(255) NULL,
                    input_file_id VARCHAR(255) NULL,
                    output_file_id VARCHAR(255) NULL,
                    error_file_id VARCHAR(255) NULL,
                    status VARCHAR(32) NOT NULL DEFAULT 'pending_submission',
                    system_prompt_snapshot TEXT NULL,
                    response_schema_snapshot JSONB NULL,
                    metric_ids JSONB NOT NULL DEFAULT '[]',
                    row_ids JSONB NOT NULL DEFAULT '[]',
                    total_rows INTEGER NOT NULL DEFAULT 0,
                    succeeded_rows INTEGER NOT NULL DEFAULT 0,
                    failed_rows INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NULL,
                    submitted_at TIMESTAMPTZ NULL,
                    next_poll_at TIMESTAMPTZ NULL,
                    completed_at TIMESTAMPTZ NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    CONSTRAINT uq_eval_batch_job_chunk
                        UNIQUE (evaluation_id, llm_bucket_key, chunk_index, attempt)
                )
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS ix_eval_batch_jobs_evaluation
                    ON eval_batch_jobs (evaluation_id)
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS ix_eval_batch_jobs_status_next_poll
                    ON eval_batch_jobs (status, next_poll_at)
                """
            )
        )
    db.commit()


def downgrade(db: Session):
    if _table_exists(db, "eval_batch_jobs"):
        db.execute(text("DROP TABLE IF EXISTS eval_batch_jobs"))
    if _table_exists(db, "call_import_evaluations"):
        if _column_exists(db, "call_import_evaluations", "batch_collecting"):
            db.execute(
                text(
                    "ALTER TABLE call_import_evaluations DROP COLUMN batch_collecting"
                )
            )
        if _column_exists(db, "call_import_evaluations", "inference_mode"):
            db.execute(
                text(
                    "ALTER TABLE call_import_evaluations DROP COLUMN inference_mode"
                )
            )
    db.commit()

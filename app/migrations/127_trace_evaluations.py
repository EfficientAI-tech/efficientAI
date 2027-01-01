"""Trace evaluation runs for Langfuse imports and Observability calls."""

from sqlalchemy import text
from sqlalchemy.orm import Session

description = "Trace evaluation runs, rows, auto-eval config, and batch jobs"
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
    if not _table_exists(db, "trace_auto_eval_configs"):
        db.execute(
            text(
                """
                CREATE TABLE trace_auto_eval_configs (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    organization_id UUID NOT NULL
                        REFERENCES organizations(id) ON DELETE CASCADE,
                    workspace_id UUID NOT NULL
                        REFERENCES workspaces(id) ON DELETE CASCADE,
                    enabled BOOLEAN NOT NULL DEFAULT false,
                    modality_filter VARCHAR(16) NOT NULL DEFAULT 'all',
                    include_webhook_calls BOOLEAN NOT NULL DEFAULT true,
                    sampling_rate DOUBLE PRECISION NOT NULL DEFAULT 1.0,
                    selected_metric_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
                    selected_metric_groups JSONB NULL,
                    llm_provider VARCHAR(50) NULL,
                    llm_model VARCHAR(100) NULL,
                    llm_credential_id UUID NULL
                        REFERENCES aiproviders(id) ON DELETE SET NULL,
                    llm_config JSONB NULL,
                    metric_llm_overrides JSONB NULL,
                    discover_new_metrics BOOLEAN NOT NULL DEFAULT false,
                    updated_by_user_id UUID NULL
                        REFERENCES users(id) ON DELETE SET NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    UNIQUE (organization_id, workspace_id)
                )
                """
            )
        )

    if not _table_exists(db, "trace_evaluation_runs"):
        db.execute(
            text(
                """
                CREATE TABLE trace_evaluation_runs (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    organization_id UUID NOT NULL
                        REFERENCES organizations(id) ON DELETE CASCADE,
                    workspace_id UUID NOT NULL
                        REFERENCES workspaces(id) ON DELETE RESTRICT,
                    created_by_user_id UUID NULL
                        REFERENCES users(id) ON DELETE SET NULL,
                    name VARCHAR(255) NULL,
                    dataset VARCHAR(255) NULL,
                    source_type VARCHAR(32) NOT NULL,
                    langfuse_import_job_id UUID NULL
                        REFERENCES langfuse_import_jobs(id) ON DELETE CASCADE,
                    auto_eval_config_id UUID NULL
                        REFERENCES trace_auto_eval_configs(id) ON DELETE SET NULL,
                    window_start TIMESTAMPTZ NULL,
                    window_end TIMESTAMPTZ NULL,
                    source_filters JSONB NOT NULL DEFAULT '{}'::jsonb,
                    selected_metric_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
                    selected_metric_groups JSONB NULL,
                    discovered_label_aliases JSONB NOT NULL DEFAULT '{}'::jsonb,
                    discover_new_metrics BOOLEAN NOT NULL DEFAULT false,
                    discovered_metric_aliases JSONB NOT NULL DEFAULT '{}'::jsonb,
                    llm_provider VARCHAR(50) NULL,
                    llm_model VARCHAR(100) NULL,
                    llm_credential_id UUID NULL
                        REFERENCES aiproviders(id) ON DELETE SET NULL,
                    llm_config JSONB NULL,
                    metric_llm_overrides JSONB NULL,
                    inference_mode VARCHAR(16) NOT NULL DEFAULT 'sync',
                    batch_collecting BOOLEAN NOT NULL DEFAULT false,
                    status VARCHAR(24) NOT NULL DEFAULT 'pending',
                    materialization_cursor JSONB NULL,
                    total_rows INTEGER NOT NULL DEFAULT 0,
                    completed_rows INTEGER NOT NULL DEFAULT 0,
                    failed_rows INTEGER NOT NULL DEFAULT 0,
                    skipped_rows INTEGER NOT NULL DEFAULT 0,
                    billed_completed_rows INTEGER NOT NULL DEFAULT 0,
                    progress_counter_gen INTEGER NOT NULL DEFAULT 0,
                    progress_flush_seq INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NULL,
                    aggregate_cache JSONB NULL,
                    tldr_summary JSONB NULL,
                    user_insights JSONB NULL,
                    metric_clusters JSONB NULL,
                    started_at TIMESTAMPTZ NULL,
                    finished_at TIMESTAMPTZ NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_trace_evaluation_runs_workspace_created
                    ON trace_evaluation_runs (workspace_id, created_at DESC)
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_trace_evaluation_runs_langfuse_job
                    ON trace_evaluation_runs (langfuse_import_job_id)
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_trace_evaluation_runs_source_status
                    ON trace_evaluation_runs (workspace_id, source_type, status)
                """
            )
        )

    if _table_exists(db, "langfuse_import_jobs"):
        if not _column_exists(db, "langfuse_import_jobs", "eval_config"):
            db.execute(
                text(
                    """
                    ALTER TABLE langfuse_import_jobs
                        ADD COLUMN eval_config JSONB NULL
                    """
                )
            )
        if not _column_exists(db, "langfuse_import_jobs", "latest_evaluation_id"):
            db.execute(
                text(
                    """
                    ALTER TABLE langfuse_import_jobs
                        ADD COLUMN latest_evaluation_id UUID NULL
                            REFERENCES trace_evaluation_runs(id) ON DELETE SET NULL
                    """
                )
            )

    if not _table_exists(db, "trace_evaluation_rows"):
        db.execute(
            text(
                """
                CREATE TABLE trace_evaluation_rows (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    run_id UUID NULL
                        REFERENCES trace_evaluation_runs(id) ON DELETE CASCADE,
                    auto_eval_config_id UUID NULL
                        REFERENCES trace_auto_eval_configs(id) ON DELETE SET NULL,
                    organization_id UUID NOT NULL
                        REFERENCES organizations(id) ON DELETE CASCADE,
                    workspace_id UUID NOT NULL
                        REFERENCES workspaces(id) ON DELETE RESTRICT,
                    trace_source VARCHAR(24) NOT NULL,
                    trace_id UUID NOT NULL,
                    external_ref VARCHAR(255) NULL,
                    trace_started_at TIMESTAMPTZ NULL,
                    modality VARCHAR(16) NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'pending',
                    metric_scores JSONB NOT NULL DEFAULT '{}'::jsonb,
                    error_message TEXT NULL,
                    celery_task_id VARCHAR(255) NULL,
                    started_at TIMESTAMPTZ NULL,
                    finished_at TIMESTAMPTZ NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    CONSTRAINT uq_trace_eval_run_trace UNIQUE (run_id, trace_id)
                )
                """
            )
        )
        db.execute(
            text(
                """
                CREATE UNIQUE INDEX uq_trace_eval_live_auto_trace
                    ON trace_evaluation_rows (auto_eval_config_id, trace_id)
                    WHERE run_id IS NULL
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_trace_evaluation_rows_dispatch
                    ON trace_evaluation_rows (workspace_id, status, created_at)
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_trace_evaluation_rows_run_status
                    ON trace_evaluation_rows (run_id, status)
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_trace_evaluation_rows_trace_lookup
                    ON trace_evaluation_rows (workspace_id, trace_source, trace_id, created_at DESC)
                """
            )
        )

    if not _table_exists(db, "trace_eval_batch_jobs"):
        db.execute(
            text(
                """
                CREATE TABLE trace_eval_batch_jobs (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    run_id UUID NOT NULL
                        REFERENCES trace_evaluation_runs(id) ON DELETE CASCADE,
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
                    metric_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
                    row_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
                    total_rows INTEGER NOT NULL DEFAULT 0,
                    succeeded_rows INTEGER NOT NULL DEFAULT 0,
                    failed_rows INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NULL,
                    submitted_at TIMESTAMPTZ NULL,
                    next_poll_at TIMESTAMPTZ NULL,
                    completed_at TIMESTAMPTZ NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    UNIQUE (run_id, llm_bucket_key, chunk_index, attempt)
                )
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_trace_eval_batch_jobs_status_poll
                    ON trace_eval_batch_jobs (status, next_poll_at)
                """
            )
        )

    db.commit()


def downgrade(db: Session):
    if _table_exists(db, "langfuse_import_jobs") and _column_exists(
        db, "langfuse_import_jobs", "latest_evaluation_id"
    ):
        db.execute(text("ALTER TABLE langfuse_import_jobs DROP COLUMN latest_evaluation_id"))
    if _table_exists(db, "langfuse_import_jobs") and _column_exists(
        db, "langfuse_import_jobs", "eval_config"
    ):
        db.execute(text("ALTER TABLE langfuse_import_jobs DROP COLUMN eval_config"))
    db.execute(text("DROP TABLE IF EXISTS trace_eval_batch_jobs"))
    db.execute(text("DROP TABLE IF EXISTS trace_evaluation_rows"))
    db.execute(text("DROP TABLE IF EXISTS trace_evaluation_runs"))
    db.execute(text("DROP TABLE IF EXISTS trace_auto_eval_configs"))
    db.commit()

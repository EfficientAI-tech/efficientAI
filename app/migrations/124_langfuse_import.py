"""Langfuse integration settings and staged import job tables."""

from sqlalchemy import text
from sqlalchemy.orm import Session

description = "Langfuse integration settings and import jobs"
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
    if _table_exists(db, "integrations") and not _column_exists(db, "integrations", "settings"):
        db.execute(
            text(
                """
                ALTER TABLE integrations
                    ADD COLUMN settings JSONB NOT NULL DEFAULT '{}'::jsonb
                """
            )
        )

    if not _table_exists(db, "langfuse_import_jobs"):
        db.execute(
            text(
                """
                CREATE TABLE langfuse_import_jobs (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    organization_id UUID NOT NULL
                        REFERENCES organizations(id) ON DELETE CASCADE,
                    workspace_id UUID NOT NULL
                        REFERENCES workspaces(id) ON DELETE CASCADE,
                    integration_id UUID NOT NULL
                        REFERENCES integrations(id) ON DELETE CASCADE,
                    mode VARCHAR(16) NOT NULL DEFAULT 'api',
                    status VARCHAR(24) NOT NULL DEFAULT 'pending',
                    include_io BOOLEAN NOT NULL DEFAULT true,
                    range_start TIMESTAMPTZ NULL,
                    range_end TIMESTAMPTZ NULL,
                    blob_prefix VARCHAR(1024) NULL,
                    discovery JSONB NOT NULL DEFAULT '{}'::jsonb,
                    observations_total BIGINT NOT NULL DEFAULT 0,
                    observations_written BIGINT NOT NULL DEFAULT 0,
                    traces_written BIGINT NOT NULL DEFAULT 0,
                    last_error TEXT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    started_at TIMESTAMPTZ NULL,
                    finished_at TIMESTAMPTZ NULL
                )
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_langfuse_import_jobs_org_created
                    ON langfuse_import_jobs (organization_id, created_at DESC)
                """
            )
        )

    if not _table_exists(db, "langfuse_import_windows"):
        db.execute(
            text(
                """
                CREATE TABLE langfuse_import_windows (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    job_id UUID NOT NULL
                        REFERENCES langfuse_import_jobs(id) ON DELETE CASCADE,
                    window_start TIMESTAMPTZ NOT NULL,
                    window_end TIMESTAMPTZ NOT NULL,
                    cursor TEXT NULL,
                    status VARCHAR(24) NOT NULL DEFAULT 'pending',
                    rows_written BIGINT NOT NULL DEFAULT 0,
                    last_error TEXT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
        )
        db.execute(
            text(
                """
                CREATE INDEX ix_langfuse_import_windows_job_start
                    ON langfuse_import_windows (job_id, window_start DESC)
                """
            )
        )

    db.commit()

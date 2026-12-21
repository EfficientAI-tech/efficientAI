"""Add name and dataset labels to Langfuse import jobs."""

from sqlalchemy import text
from sqlalchemy.orm import Session

description = "Langfuse import job name and dataset"
MIGRATION_SCOPE = "catalog"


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
    if not _column_exists(db, "langfuse_import_jobs", "name"):
        db.execute(text("ALTER TABLE langfuse_import_jobs ADD COLUMN name VARCHAR(255) NULL"))
    if not _column_exists(db, "langfuse_import_jobs", "dataset"):
        db.execute(text("ALTER TABLE langfuse_import_jobs ADD COLUMN dataset VARCHAR(255) NULL"))

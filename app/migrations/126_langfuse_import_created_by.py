"""Add created_by_user_id to Langfuse import jobs."""

from sqlalchemy import text
from sqlalchemy.orm import Session

description = "Langfuse import job created_by_user_id"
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
    if _column_exists(db, "langfuse_import_jobs", "created_by_user_id"):
        return
    db.execute(
        text(
            """
            ALTER TABLE langfuse_import_jobs
            ADD COLUMN created_by_user_id UUID NULL
                REFERENCES users(id) ON DELETE SET NULL
            """
        )
    )


def downgrade(db: Session):
    if not _column_exists(db, "langfuse_import_jobs", "created_by_user_id"):
        return
    db.execute(text("ALTER TABLE langfuse_import_jobs DROP COLUMN created_by_user_id"))

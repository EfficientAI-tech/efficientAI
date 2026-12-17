"""Store the metric ids scored by each provider batch chunk.

Databases that already applied migration 122 get the column here. Fresh
installs also create it in 122; both upgrades are safe to run.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

description = "Add eval_batch_jobs.metric_ids"
MIGRATION_SCOPE = "catalog"


def _column_exists(db: Session) -> bool:
    row = db.execute(
        text(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'eval_batch_jobs'
              AND column_name = 'metric_ids'
            """
        )
    ).first()
    return row is not None


def upgrade(db: Session):
    table = db.execute(
        text("SELECT to_regclass('public.eval_batch_jobs')")
    ).scalar()
    if table and not _column_exists(db):
        db.execute(
            text(
                """
                ALTER TABLE eval_batch_jobs
                    ADD COLUMN metric_ids JSONB NOT NULL DEFAULT '[]'
                """
            )
        )
    db.commit()


def downgrade(db: Session):
    if _column_exists(db):
        db.execute(text("ALTER TABLE eval_batch_jobs DROP COLUMN metric_ids"))
    db.commit()

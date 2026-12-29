"""Resolve user emails for audit display."""

from __future__ import annotations

from typing import Dict, Iterable
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import User


def emails_for_user_ids(db: Session, user_ids: Iterable[UUID]) -> Dict[UUID, str]:
    unique = {uid for uid in user_ids if uid is not None}
    if not unique:
        return {}
    rows = db.query(User.id, User.email).filter(User.id.in_(unique)).all()
    return {row.id: row.email for row in rows if row.email}

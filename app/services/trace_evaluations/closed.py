"""Closed-status checks so traces are scored only after they finish."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import CallRecording

CLOSED_STATUSES = {"closed", "finalized"}


def status_is_closed(status: Optional[str]) -> bool:
    return str(status or "").strip().lower() in CLOSED_STATUSES


def trace_is_closed(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_source: str,
    trace_id: UUID,
) -> bool:
    if trace_source == "langfuse":
        from app.services.langfuse.store import _get_imported_trace_record

        trace = _get_imported_trace_record(
            organization_id=organization_id,
            workspace_id=workspace_id,
            trace_id=trace_id,
        )
        return bool(trace) and status_is_closed(getattr(trace, "status", None))
    if trace_source == "otlp_trace":
        from app.services.synthetic_traces.clickhouse_store import get_trace_by_uuid

        trace = get_trace_by_uuid(trace_id)
        if trace is None or trace.workspace_id != workspace_id:
            return False
        return status_is_closed(getattr(trace, "status", None))
    if trace_source == "webhook_call":
        recording = (
            db.query(CallRecording)
            .filter(
                CallRecording.id == trace_id,
                CallRecording.organization_id == organization_id,
                CallRecording.workspace_id == workspace_id,
            )
            .first()
        )
        return bool(recording) and str(recording.call_event or "") == "call_ended"
    return False

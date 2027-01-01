"""Cross-run insights for Langfuse imports and live Calls traces."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import CallRecording, CallRecordingSource, LangfuseImportJob, TraceEvaluationRow, TraceEvaluationRun
from app.services.clickhouse.client import clickhouse_enabled, get_client


def _numeric_mean(payload: Dict[str, Any]) -> Optional[float]:
    value = payload.get("value")
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().lower()
    if text in {"true", "pass", "yes"}:
        return 1.0
    if text in {"false", "fail", "no"}:
        return 0.0
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _run_metric_snapshot(db: Session, run: TraceEvaluationRun) -> List[Dict[str, Any]]:
    cached = run.aggregate_cache if isinstance(run.aggregate_cache, dict) else None
    if (
        cached
        and int(cached.get("completed_rows") or -1) == int(run.completed_rows or 0)
        and isinstance(cached.get("metrics"), list)
    ):
        return list(cached.get("metrics") or [])
    from app.services.trace_evaluations.scoring import score_summary

    metrics: Dict[str, Dict[str, Any]] = {}
    query = (
        db.query(TraceEvaluationRow.metric_scores)
        .filter(TraceEvaluationRow.run_id == run.id, TraceEvaluationRow.status == "completed")
        .yield_per(500)
    )
    for (metric_scores,) in query:
        scores = metric_scores if isinstance(metric_scores, dict) else {}
        for metric_id, payload in scores.items():
            if str(metric_id).startswith("__") or not isinstance(payload, dict):
                continue
            bucket = metrics.setdefault(
                str(metric_id),
                {
                    "metric_id": str(metric_id),
                    "metric_name": payload.get("metric_name") or str(metric_id),
                    "type": payload.get("type"),
                    "count": 0,
                    "pass_count": 0,
                    "fail_count": 0,
                    "mean_total": 0.0,
                    "mean_count": 0,
                    "value_counts": {},
                },
            )
            bucket["count"] += 1
            summary = score_summary({metric_id: payload})
            bucket["pass_count"] += summary["pass_count"]
            bucket["fail_count"] += summary["fail_count"]
            mean = _numeric_mean(payload)
            if mean is not None:
                bucket["mean_total"] += mean
                bucket["mean_count"] += 1
            label = str(payload.get("value") if payload.get("value") is not None else "—")
            bucket["value_counts"][label] = int(bucket["value_counts"].get(label) or 0) + 1
    items = []
    for bucket in metrics.values():
        count = max(1, int(bucket["count"]))
        mean = (
            bucket["mean_total"] / bucket["mean_count"]
            if bucket["mean_count"]
            else bucket["pass_count"] / count
        )
        items.append(
            {
                "metric_id": bucket["metric_id"],
                "metric_name": bucket["metric_name"],
                "type": bucket["type"],
                "count": bucket["count"],
                "pass_count": bucket["pass_count"],
                "fail_count": bucket["fail_count"],
                "pass_rate": bucket["pass_count"] / count,
                "mean": mean,
                "value_counts": [
                    {"label": label, "count": value}
                    for label, value in sorted(
                        bucket["value_counts"].items(), key=lambda item: item[1], reverse=True
                    )
                ],
            }
        )
    return items


def _environment_counts(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: Optional[str] = None,
) -> Dict[str, int]:
    if not clickhouse_enabled():
        return {}
    conditions = [
        "organization_id = {org_id:UUID}",
        "workspace_id = {ws_id:UUID}",
    ]
    params: Dict[str, Any] = {"org_id": organization_id, "ws_id": workspace_id}
    if import_job_id:
        conditions.append("import_job_id = {import_job_id:String}")
        params["import_job_id"] = import_job_id
    try:
        result = get_client().query(
            f"""
            SELECT environment, uniqExact(trace_uuid)
            FROM langfuse_traces
            WHERE {' AND '.join(conditions)}
            GROUP BY environment
            """,
            parameters=params,
        )
    except Exception:
        return {}
    counts: Dict[str, int] = {}
    for environment, count in result.result_rows:
        key = str(environment or "unknown")
        counts[key] = int(count or 0)
    return counts


def _langfuse_status_counts(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: str,
) -> Dict[str, int]:
    if not clickhouse_enabled():
        return {"closed": 0, "open": 0}
    try:
        result = get_client().query(
            """
            SELECT trace_status, count()
            FROM (
                SELECT trace_uuid, anyLast(status) AS trace_status
                FROM langfuse_traces
                WHERE organization_id = {org_id:UUID}
                  AND workspace_id = {ws_id:UUID}
                  AND import_job_id = {import_job_id:String}
                GROUP BY trace_uuid
            )
            GROUP BY trace_status
            """,
            parameters={
                "org_id": organization_id,
                "ws_id": workspace_id,
                "import_job_id": import_job_id,
            },
        )
    except Exception:
        return {"closed": 0, "open": 0}
    closed = 0
    open_count = 0
    for status, count in result.result_rows:
        if str(status or "").lower() in {"closed", "finalized"}:
            closed += int(count or 0)
        else:
            open_count += int(count or 0)
    return {"closed": closed, "open": open_count}


def _calls_mix(db: Session, *, organization_id: UUID, workspace_id: UUID) -> Dict[str, int]:
    webhook = (
        db.query(CallRecording)
        .filter(
            CallRecording.organization_id == organization_id,
            CallRecording.workspace_id == workspace_id,
            CallRecording.source == CallRecordingSource.WEBHOOK,
            CallRecording.call_event == "call_ended",
        )
        .count()
    )
    otlp = 0
    if clickhouse_enabled():
        try:
            result = get_client().query(
                """
                SELECT uniqExact(trace_uuid)
                FROM call_traces
                WHERE organization_id = {org_id:UUID}
                  AND workspace_id = {ws_id:UUID}
                  AND status IN ('closed', 'finalized')
                """,
                parameters={"org_id": organization_id, "ws_id": workspace_id},
            )
            otlp = int(result.result_rows[0][0]) if result.result_rows else 0
        except Exception:
            otlp = 0
    return {"pipeline": otlp, "webhook": int(webhook)}


def build_source_insights(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    langfuse_import_job_id: Optional[UUID] = None,
    source_type: Optional[str] = None,
) -> Dict[str, Any]:
    query = db.query(TraceEvaluationRun).filter(
        TraceEvaluationRun.organization_id == organization_id,
        TraceEvaluationRun.workspace_id == workspace_id,
    )
    if langfuse_import_job_id:
        query = query.filter(TraceEvaluationRun.langfuse_import_job_id == langfuse_import_job_id)
    elif source_type == "observability":
        query = query.filter(TraceEvaluationRun.source_type.in_(("observability_window", "live_auto")))
    elif source_type:
        query = query.filter(TraceEvaluationRun.source_type == source_type)
    runs = query.order_by(TraceEvaluationRun.created_at.asc()).limit(50).all()

    metrics: Dict[str, Dict[str, Any]] = {}
    scored_rows = 0
    for run in runs:
        if run.status not in {"completed", "partial", "failed", "cancelled"}:
            continue
        scored_rows += int(run.completed_rows or 0)
        for item in _run_metric_snapshot(db, run):
            metric_id = str(item.get("metric_id"))
            bucket = metrics.setdefault(
                metric_id,
                {
                    "metric_id": metric_id,
                    "metric_name": item.get("metric_name") or metric_id,
                    "metric_type": item.get("type"),
                    "trend": [],
                    "latest": None,
                },
            )
            mean = item.get("mean")
            if mean is None:
                mean = item.get("pass_rate")
            point = {
                "evaluation_id": str(run.id),
                "name": run.name,
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "mean": mean,
                "pass_rate": item.get("pass_rate"),
                "completed_rows": int(run.completed_rows or 0),
            }
            bucket["trend"].append(point)
            bucket["latest"] = {
                "count": item.get("count") or 0,
                "mean": mean,
                "pass_rate": item.get("pass_rate"),
                "value_counts": item.get("value_counts") or [],
            }
            if item.get("metric_name"):
                bucket["metric_name"] = item.get("metric_name")
            if item.get("type"):
                bucket["metric_type"] = item.get("type")

    payload: Dict[str, Any] = {
        "evaluation_count": len(runs),
        "scored_rows": scored_rows,
        "metrics": list(metrics.values()),
        "mix_counts": {},
        "mix_label": "Mix",
        "total_rows": 0,
        "closed_rows": 0,
        "open_rows": 0,
    }
    if langfuse_import_job_id:
        job = (
            db.query(LangfuseImportJob)
            .filter(
                LangfuseImportJob.id == langfuse_import_job_id,
                LangfuseImportJob.organization_id == organization_id,
            )
            .first()
        )
        status_counts = _langfuse_status_counts(
            organization_id=organization_id,
            workspace_id=workspace_id,
            import_job_id=str(langfuse_import_job_id),
        )
        payload["total_rows"] = int(getattr(job, "traces_written", 0) or 0)
        payload["closed_rows"] = status_counts["closed"]
        payload["open_rows"] = status_counts["open"]
        payload["observations"] = int(getattr(job, "observations_written", 0) or 0)
        payload["mix_counts"] = _environment_counts(
            organization_id=organization_id,
            workspace_id=workspace_id,
            import_job_id=str(langfuse_import_job_id),
        )
        payload["mix_label"] = "Environment mix"
    else:
        mix = _calls_mix(db, organization_id=organization_id, workspace_id=workspace_id)
        payload["mix_counts"] = mix
        payload["mix_label"] = "Source mix"
        payload["total_rows"] = int(mix.get("pipeline") or 0) + int(mix.get("webhook") or 0)
        payload["closed_rows"] = payload["total_rows"]
        payload["open_rows"] = 0
    return payload

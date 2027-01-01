"""Score one reconstructed trace transcript with the platform LLM judge."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import AIProvider, Metric, TraceEvaluationRow, TraceEvaluationRun
from app.services.trace_evaluations.validation import (
    TraceEvalValidationError,
    load_selected_metrics,
    resolve_eval_judge,
)
from app.services.usage.context import llm_usage_context
from app.services.usage.trace_eval_context import usage_context_for_trace_evaluation
from app.workers.tasks.helpers.llm_evaluation import MetricPromptGroup, evaluate_with_llm


def judge_from_run(run: TraceEvaluationRun, metric: Optional[Metric] = None) -> SimpleNamespace:
    overrides = run.metric_llm_overrides if isinstance(run.metric_llm_overrides, dict) else {}
    override = overrides.get(str(metric.id)) if metric is not None else None
    if isinstance(override, dict) and override.get("provider") and override.get("model"):
        return SimpleNamespace(
            llm_provider=override.get("provider"),
            llm_model=override.get("model"),
            llm_credential_id=override.get("credential_id") or run.llm_credential_id,
            llm_config=override.get("llm_config") or run.llm_config,
        )
    llm_config = run.llm_config if isinstance(run.llm_config, dict) else {}
    classification = str(getattr(metric, "custom_data_type", "") or "").lower() == "classification"
    if classification and llm_config.get("classification_provider") and llm_config.get("classification_model"):
        return SimpleNamespace(
            llm_provider=llm_config.get("classification_provider"),
            llm_model=llm_config.get("classification_model"),
            llm_credential_id=llm_config.get("classification_credential_id") or run.llm_credential_id,
            llm_config=run.llm_config,
        )
    return SimpleNamespace(
        llm_provider=run.llm_provider,
        llm_model=run.llm_model,
        llm_credential_id=run.llm_credential_id,
        llm_config=run.llm_config,
    )


def metric_groups_for_run(metrics: List[Metric]) -> List[MetricPromptGroup]:
    parents = {metric.id: metric for metric in metrics if metric.parent_metric_id is None}
    children_by_parent: Dict[UUID, List[Metric]] = {}
    standalone: List[Metric] = []
    for metric in metrics:
        if metric.parent_metric_id:
            children_by_parent.setdefault(metric.parent_metric_id, []).append(metric)
        elif metric.selection_mode:
            continue
        else:
            standalone.append(metric)
    groups: List[MetricPromptGroup] = []
    if standalone:
        groups.append(MetricPromptGroup(parent_metric=None, metrics=standalone))
    for parent_id, children in children_by_parent.items():
        parent = parents.get(parent_id)
        groups.append(MetricPromptGroup(parent_metric=parent, metrics=children))
    return groups


def score_transcript(
    db: Session,
    *,
    run: TraceEvaluationRun,
    row: TraceEvaluationRow,
    transcript: str,
) -> Dict[str, Any]:
    metrics = load_selected_metrics(
        db,
        organization_id=run.organization_id,
        workspace_id=run.workspace_id,
        metric_ids=list(run.selected_metric_ids or []),
    )
    providers = (
        db.query(AIProvider)
        .filter(
            AIProvider.organization_id == run.organization_id,
            AIProvider.is_active.is_(True),
        )
        .all()
    )
    if not str(run.llm_model or "").strip():
        try:
            resolved = resolve_eval_judge(
                db,
                organization_id=run.organization_id,
                payload={
                    "llm_provider": run.llm_provider,
                    "llm_model": run.llm_model,
                    "llm_credential_id": run.llm_credential_id,
                },
            )
        except TraceEvalValidationError as exc:
            raise ValueError(str(exc)) from exc
        run.llm_model = resolved.get("llm_model")
        run.llm_provider = resolved.get("llm_provider") or run.llm_provider
    groups = metric_groups_for_run(metrics)
    buckets: Dict[tuple, List[Metric]] = {}
    for metric in metrics:
        judge = judge_from_run(run, metric)
        if not str(judge.llm_provider or "").strip() or not str(judge.llm_model or "").strip():
            raise ValueError("Select an evaluation LLM provider and model")
        key = (judge.llm_provider, judge.llm_model, str(judge.llm_credential_id or ""))
        buckets.setdefault(key, []).append(metric)

    scores: Dict[str, Any] = {}
    usage_ctx = usage_context_for_trace_evaluation(run)
    with llm_usage_context(usage_ctx):
        for (_provider, _model, _cred), bucket_metrics in buckets.items():
            judge = judge_from_run(run, bucket_metrics[0])
            bucket_ids = {metric.id for metric in bucket_metrics}
            bucket_groups = [
                group
                for group in groups
                if any(metric.id in bucket_ids for metric in group.metrics)
            ]
            partial, _elapsed = evaluate_with_llm(
                transcription=transcript,
                llm_metrics=bucket_metrics,
                ai_providers=providers,
                organization_id=run.organization_id,
                result_id=str(row.id),
                db=db,
                evaluator=judge,
                discover_new_metrics=bool(run.discover_new_metrics),
                metric_groups=bucket_groups or None,
            )
            scores.update(partial or {})
    return scores


def score_summary(metric_scores: Optional[dict]) -> Dict[str, int]:
    passed = 0
    failed = 0
    scored = 0
    if not isinstance(metric_scores, dict):
        return {"pass_count": 0, "fail_count": 0, "scored_count": 0, "flagged_count": 0}
    for key, value in metric_scores.items():
        if str(key).startswith("__") or not isinstance(value, dict):
            continue
        raw = value.get("value")
        if raw is None:
            continue
        scored += 1
        metric_type = str(value.get("type") or "").lower()
        if metric_type == "boolean":
            if raw in (True, "true", "True", 1, "1", "yes"):
                passed += 1
            else:
                failed += 1
        elif isinstance(raw, (int, float)):
            if float(raw) >= 0.5:
                passed += 1
            else:
                failed += 1
        else:
            passed += 1
    return {
        "pass_count": passed,
        "fail_count": failed,
        "scored_count": scored,
        "flagged_count": failed,
    }

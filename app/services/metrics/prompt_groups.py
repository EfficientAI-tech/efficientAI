"""Group parent/child metrics so one LLM call can score a family together."""

from __future__ import annotations

from uuid import UUID

from app.models.database import Metric
from app.workers.tasks.helpers.llm_evaluation import MetricPromptGroup


def build_parent_groups(
    db, llm_metrics: list[Metric]
) -> tuple[dict[UUID, Metric], dict[UUID, list[Metric]], list[Metric]]:
    children_by_parent: dict[UUID, list[Metric]] = {}
    standalone: list[Metric] = []
    for metric in llm_metrics:
        if metric.parent_metric_id:
            children_by_parent.setdefault(metric.parent_metric_id, []).append(metric)
        else:
            standalone.append(metric)

    parents_by_id: dict[UUID, Metric] = {}
    if children_by_parent:
        rows = (
            db.query(Metric)
            .filter(Metric.id.in_(list(children_by_parent.keys())))
            .all()
        )
        # Scoring reads name/description after this session commits and closes.
        for row in rows:
            db.expunge(row)
        parents_by_id = {row.id: row for row in rows}
        orphaned: list[UUID] = []
        for parent_id in list(children_by_parent.keys()):
            if parent_id not in parents_by_id:
                orphaned.append(parent_id)
        for parent_id in orphaned:
            standalone.extend(children_by_parent.pop(parent_id))

    return parents_by_id, children_by_parent, standalone


def build_metric_prompt_groups(
    db,
    metrics: list[Metric],
    *,
    running_discovered_by_parent: dict[UUID, list] | None = None,
) -> list[MetricPromptGroup]:
    parents_by_id, children_by_parent, standalone = build_parent_groups(db, metrics)
    discovered_map = running_discovered_by_parent or {}
    groups: list[MetricPromptGroup] = []
    if standalone:
        groups.append(MetricPromptGroup(None, standalone, None))
    for parent_id, children in children_by_parent.items():
        parent_metric = parents_by_id.get(parent_id)
        if parent_metric is None:
            groups.append(MetricPromptGroup(None, children, None))
        else:
            groups.append(
                MetricPromptGroup(
                    parent_metric,
                    children,
                    discovered_map.get(parent_id),
                )
            )
    return groups

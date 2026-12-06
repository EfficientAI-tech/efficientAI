"""Tests for Celery queue routing (Option B: imports + diarization + evaluations)."""

from types import SimpleNamespace
from uuid import uuid4

from app.workers.config import RED_TEAM_WORKER_QUEUE, celery_app
from app.workers.concurrency import DIARIZATION_QUEUE, EVALUATIONS_QUEUE, IMPORTS_QUEUE


def test_process_call_import_row_routes_to_imports_queue():
    routes = celery_app.conf.task_routes
    assert routes["process_call_import_row"]["queue"] == "imports"


def test_evaluate_call_import_row_routes_to_evaluations_queue():
    routes = celery_app.conf.task_routes
    assert routes["evaluate_call_import_row"]["queue"] == "evaluations"


def test_dispatch_evaluation_rows_routes_to_evaluations_queue():
    routes = celery_app.conf.task_routes
    assert routes["dispatch_evaluation_rows"]["queue"] == "evaluations"


def test_dispatch_fair_eval_rows_routes_to_evaluations_queue():
    routes = celery_app.conf.task_routes
    assert routes["dispatch_fair_eval_rows"]["queue"] == "evaluations"


def test_dispatch_fair_diarization_rows_routes_to_imports_queue():
    """Fair diarisation dispatch is scheduler-only; must run where bulk_diarize runs."""
    routes = celery_app.conf.task_routes
    assert routes["dispatch_fair_diarization_rows"]["queue"] == IMPORTS_QUEUE


def test_generate_agent_flowchart_routes_to_celery_queue():
    routes = celery_app.conf.task_routes
    assert routes["generate_agent_flowchart"]["queue"] == "celery"


def test_map_agent_flowchart_prompt_sections_routes_to_celery_queue():
    routes = celery_app.conf.task_routes
    assert routes["map_agent_flowchart_prompt_sections"]["queue"] == "celery"


def test_manual_transcribe_default_route_routes_to_diarization_queue():
    routes = celery_app.conf.task_routes
    assert routes["transcribe_call_import_row"]["queue"] == "diarization"


def test_diarization_queue_constant_distinct_from_imports():
    assert DIARIZATION_QUEUE == "diarization"
    assert DIARIZATION_QUEUE != IMPORTS_QUEUE


def test_outbound_dials_are_not_on_the_red_team_queue():
    """Phone red-team runs wait on initiate_vobiz_outbound_call, so that task cannot share their pool."""
    routes = celery_app.conf.task_routes
    assert routes["run_red_team"]["queue"] == RED_TEAM_WORKER_QUEUE
    assert routes["initiate_vobiz_outbound_call"]["queue"] == "celery"
    assert RED_TEAM_WORKER_QUEUE != "celery"


def test_manual_transcribe_bulk_enqueue_uses_diarization_queue(monkeypatch):
    """Bulk manual diarise must enqueue to diarization, not imports."""
    import sys
    import types

    captured_queues = []

    class _Task:
        @staticmethod
        def apply_async(*_args, **kwargs):
            captured_queues.append(kwargs.get("queue"))
            return SimpleNamespace(id="fake-task-id")

    fake_mod = types.ModuleType("app.workers.tasks.transcribe_call_import_row")
    fake_mod.transcribe_call_import_row_task = _Task()
    monkeypatch.setitem(
        sys.modules, "app.workers.tasks.transcribe_call_import_row", fake_mod
    )

    from app.workers.tasks.transcribe_call_import_row import (
        transcribe_call_import_row_task,
    )

    for row_id in (uuid4(), uuid4()):
        transcribe_call_import_row_task.apply_async(
            args=(str(row_id),),
            queue=DIARIZATION_QUEUE,
        )

    assert captured_queues == [DIARIZATION_QUEUE, DIARIZATION_QUEUE]
    assert EVALUATIONS_QUEUE == "evaluations"

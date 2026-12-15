"""batch_waiting flag on evaluation row API responses."""

from types import SimpleNamespace

from app.api.v1.routes.call_import_evaluations._shared import (
    _eval_row_batch_waiting,
)


def test_eval_row_batch_waiting_when_parked():
    row = SimpleNamespace(
        celery_task_id="batch-wait",
        status="pending",
    )
    assert _eval_row_batch_waiting(row) is True


def test_eval_row_batch_waiting_false_for_sync_pending():
    row = SimpleNamespace(
        celery_task_id="celery-uuid-123",
        status="pending",
    )
    assert _eval_row_batch_waiting(row) is False


def test_eval_row_batch_waiting_false_when_completed():
    row = SimpleNamespace(
        celery_task_id="batch-wait",
        status="completed",
    )
    assert _eval_row_batch_waiting(row) is False
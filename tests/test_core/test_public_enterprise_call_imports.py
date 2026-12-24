"""Public build leaves call imports and clustering to the private edition."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_moved_call_import_modules_are_absent_from_public_tree():
    missing = [
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "call_imports",
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "call_import_evaluations",
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "platform_call_imports.py",
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "call_import_schemas.py",
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "call_import_tags.py",
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "evaluator_result_metric_clusters.py",
        REPO_ROOT / "app" / "workers" / "tasks" / "process_call_import_row.py",
        REPO_ROOT / "app" / "workers" / "tasks" / "evaluate_call_import_row.py",
        REPO_ROOT / "app" / "services" / "evaluation" / "batch_runs.py",
        REPO_ROOT / "frontend" / "src" / "pages" / "callImports",
    ]
    for path in missing:
        assert not path.exists(), f"{path} should live in the private edition"


def test_public_api_does_not_register_call_import_or_clustering_routers():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "call_imports" not in api_source
    assert "platform_call_imports" not in api_source
    assert "call_import_schemas" not in api_source
    assert "call_import_tags" not in api_source
    assert "call_import_evaluations" not in api_source
    assert "evaluator_result_metric_clusters" not in api_source


def test_public_workers_do_not_register_call_import_tasks():
    tasks_init = (REPO_ROOT / "app" / "workers" / "tasks" / "__init__.py").read_text(
        encoding="utf-8"
    )
    celery_source = (REPO_ROOT / "app" / "workers" / "celery_app.py").read_text(
        encoding="utf-8"
    )
    assert "process_call_import_row" not in tasks_init
    assert "evaluate_call_import_row" not in tasks_init
    assert "generate_evaluator_result_metric_clusters" not in tasks_init
    assert "process_call_import_row_task" not in celery_source


def test_public_keeps_call_import_migrations_models_and_shared_helpers():
    assert (REPO_ROOT / "app" / "migrations" / "024_add_call_import_tables.py").exists()
    assert (REPO_ROOT / "app" / "services" / "call_imports" / "eval_settings_version.py").exists()
    assert (REPO_ROOT / "app" / "services" / "call_import_metric_clusters.py").exists()
    assert (REPO_ROOT / "app" / "services" / "call_import_prompt_push.py").exists()
    assert (REPO_ROOT / "app" / "services" / "call_import_user_insights.py").exists()
    assert (REPO_ROOT / "app" / "services" / "call_import_user_insights_wave.py").exists()
    assert (REPO_ROOT / "app" / "services" / "platform_import_imported_agent.py").exists()
    assert (REPO_ROOT / "app" / "services" / "reporting" / "call_import_evaluation_pdf_report.py").exists()
    assert (REPO_ROOT / "app" / "db_sharding").exists()
    assert (REPO_ROOT / "frontend" / "src" / "components" / "metricClusters").exists()
    assert (REPO_ROOT / "frontend" / "src" / "lib" / "callImportsApi.ts").exists()


def test_public_frontend_uses_call_import_fallbacks():
    app_source = (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    fallback_root = REPO_ROOT / "frontend" / "src" / "_fallbacks" / "enterprise"
    assert "@enterprise/call_imports" in app_source
    assert "./pages/callImports/CallImports" not in app_source
    assert (fallback_root / "call_imports" / "index.ts").exists()
    assert (fallback_root / "call_imports" / "CallImports.tsx").exists()
    assert 'feature="call_imports"' in app_source


def test_public_workers_still_export_usage_recompute_task():
    tasks_init = (REPO_ROOT / "app" / "workers" / "tasks" / "__init__.py").read_text(
        encoding="utf-8"
    )
    assert (
        "recompute_usage_costs_task = recompute_usage_costs.recompute_usage_costs_task"
        in tasks_init
    )
    assert "flush_usage_counters_task = flush_usage_counters.flush_usage_counters_task" in tasks_init
    assert (
        "prune_oss_usage_history_task = prune_oss_usage_history.prune_oss_usage_history_task"
        in tasks_init
    )
    assert "dispatch_cron_jobs_task = dispatch_cron_jobs.dispatch_cron_jobs_task" in tasks_init
    assert "refresh_fx_rates_task = refresh_fx_rates.refresh_fx_rates_task" in tasks_init
    assert (
        "run_cron_evaluator_job_task = run_cron_evaluator_job.run_cron_evaluator_job_task"
        in tasks_init
    )
    assert (
        "ingest_knowledge_document_task = ingest_knowledge_document.ingest_knowledge_document_task"
        in tasks_init
    )


def test_public_oss_helpers_remain_importable():
    from app.core.auth.user_emails import emails_for_user_ids
    from app.services.metrics.prompt_groups import build_metric_prompt_groups
    from app.services.evaluation.deleting_status import EVAL_DELETING_STATUS
    from app.db_sharding.conversation_search import apply_conversation_id_search

    assert callable(emails_for_user_ids)
    assert callable(build_metric_prompt_groups)
    assert EVAL_DELETING_STATUS == "deleting"
    assert callable(apply_conversation_id_search)

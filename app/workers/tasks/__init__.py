"""Celery task modules - import to register tasks with the app."""

from app.workers.config import celery_app

# Import task modules to register tasks with Celery
from . import process_evaluation
from . import process_evaluator_result
from . import run_evaluator
from . import tts_comparison
from . import tts_report
from . import run_prompt_optimization
from . import process_call_import_row
from . import platform_call_import_hydrate  # noqa: F401 — fail fast at worker boot
from . import evaluate_call_import_row
from . import evaluate_call_import_row_audio
from . import sweep_stale_evaluations
from . import sweep_stuck_deletes
from . import finalize_call_import_evaluation
from . import flush_eval_progress
from . import poll_eval_batch_jobs  # noqa: F401
from . import transcribe_call_import_row
from . import run_judge_alignment
from . import generate_evaluation_user_insights
from . import generate_evaluation_tldr_insights
from . import generate_evaluation_metric_clusters
from . import generate_evaluator_result_metric_clusters
from . import generate_evaluation_prompt_improvements
from . import agent_flowchart_jobs
from . import initiate_vobiz_outbound
from . import finalize_telephony_recording
from . import evaluate_studio_run_item
from . import call_import_bulk_ops
from . import flush_usage_counters
from . import recompute_usage_costs
from . import prune_oss_usage_history
from . import dispatch_cron_jobs
from . import evaluate_alerts
from . import evaluate_alerts_for_org
from . import send_alert_notifications
from . import refresh_fx_rates
from . import run_cron_evaluator_job
from . import trace_tasks
from . import langfuse_tasks
from . import ingest_knowledge_document
from . import run_harbor_simulation
from . import analyze_simulation_run_failures
from app.workers.concurrency import eval_dispatch
from app.workers.concurrency import fair_dispatch
from app.workers.concurrency import fair_diarization_dispatch
from app.workers.concurrency import fair_import_dispatch
from app.workers.concurrency import fair_platform_import_dispatch

__all__ = [
    "celery_app",
    "process_evaluation_task",
    "process_evaluator_result_task",
    "run_evaluator_task",
    "generate_tts_comparison_task",
    "evaluate_tts_comparison_task",
    "generate_tts_report_pdf_task",
    "run_prompt_optimization_task",
    "process_call_import_row_task",
    "evaluate_call_import_row_task",
    "evaluate_call_import_row_audio_task",
    "transcribe_call_import_row_task",
    "run_judge_alignment_task",
    "generate_evaluation_user_insights_task",
    "generate_evaluation_tldr_insights_task",
    "generate_evaluation_metric_clusters_task",
    "generate_evaluation_prompt_improvements_task",
    "generate_agent_flowchart_task",
    "map_agent_flowchart_prompt_sections_task",
    "initiate_vobiz_outbound_call_task",
    "finalize_telephony_recording_task",
    "dispatch_evaluation_rows_task",
    "dispatch_fair_eval_rows_task",
    "dispatch_fair_diarization_rows_task",
    "evaluate_studio_run_item_task",
    "dispatch_fair_import_rows_task",
    "dispatch_fair_platform_import_rows_task",
    "discover_platform_slice_task",
    "bulk_diarize_call_import_task",
    "bulk_delete_call_import_rows_task",
    "materialize_call_import_rows_task",
    "delete_call_import_task",
    "materialize_call_import_evaluation_task",
]

process_evaluation_task = process_evaluation.process_evaluation_task
process_evaluator_result_task = process_evaluator_result.process_evaluator_result_task
run_evaluator_task = run_evaluator.run_evaluator_task
generate_tts_comparison_task = tts_comparison.generate_tts_comparison_task
evaluate_tts_comparison_task = tts_comparison.evaluate_tts_comparison_task
generate_tts_report_pdf_task = tts_report.generate_tts_report_pdf_task
run_prompt_optimization_task = run_prompt_optimization.run_prompt_optimization_task
process_call_import_row_task = process_call_import_row.process_call_import_row_task
evaluate_call_import_row_task = evaluate_call_import_row.evaluate_call_import_row_task
evaluate_call_import_row_audio_task = (
    evaluate_call_import_row_audio.evaluate_call_import_row_audio_task
)
transcribe_call_import_row_task = (
    transcribe_call_import_row.transcribe_call_import_row_task
)
run_judge_alignment_task = run_judge_alignment.run_judge_alignment_task
generate_evaluation_user_insights_task = (
    generate_evaluation_user_insights.generate_evaluation_user_insights_task
)
generate_evaluation_tldr_insights_task = (
    generate_evaluation_tldr_insights.generate_evaluation_tldr_insights_task
)
generate_evaluation_metric_clusters_task = (
    generate_evaluation_metric_clusters.generate_evaluation_metric_clusters_task
)
generate_evaluator_result_metric_clusters_task = (
    generate_evaluator_result_metric_clusters.generate_evaluator_result_metric_clusters_task
)
generate_evaluation_prompt_improvements_task = (
    generate_evaluation_prompt_improvements.generate_evaluation_prompt_improvements_task
)
generate_agent_flowchart_task = agent_flowchart_jobs.generate_agent_flowchart_task
map_agent_flowchart_prompt_sections_task = (
    agent_flowchart_jobs.map_agent_flowchart_prompt_sections_task
)
initiate_vobiz_outbound_call_task = initiate_vobiz_outbound.initiate_vobiz_outbound_call_task
finalize_telephony_recording_task = (
    finalize_telephony_recording.finalize_telephony_recording_task
)
dispatch_evaluation_rows_task = eval_dispatch.dispatch_evaluation_rows_task
dispatch_fair_eval_rows_task = fair_dispatch.dispatch_fair_eval_rows_task
dispatch_fair_diarization_rows_task = (
    fair_diarization_dispatch.dispatch_fair_diarization_rows_task
)
dispatch_fair_import_rows_task = (
    fair_import_dispatch.dispatch_fair_import_rows_task
)
dispatch_fair_platform_import_rows_task = (
    fair_platform_import_dispatch.dispatch_fair_platform_import_rows_task
)
discover_platform_slice_task = fair_platform_import_dispatch.discover_platform_slice_task
bulk_diarize_call_import_task = call_import_bulk_ops.bulk_diarize_call_import_task
bulk_delete_call_import_rows_task = (
    call_import_bulk_ops.bulk_delete_call_import_rows_task
)
materialize_call_import_rows_task = (
    call_import_bulk_ops.materialize_call_import_rows_task
)
delete_call_import_task = call_import_bulk_ops.delete_call_import_task
evaluate_studio_run_item_task = (
    evaluate_studio_run_item.evaluate_studio_run_item_task
)
materialize_call_import_evaluation_task = (
    call_import_bulk_ops.materialize_call_import_evaluation_task
)
flush_usage_counters_task = flush_usage_counters.flush_usage_counters_task
recompute_usage_costs_task = recompute_usage_costs.recompute_usage_costs_task
prune_oss_usage_history_task = prune_oss_usage_history.prune_oss_usage_history_task
dispatch_cron_jobs_task = dispatch_cron_jobs.dispatch_cron_jobs_task
evaluate_alerts_task = evaluate_alerts.evaluate_alerts_task
refresh_fx_rates_task = refresh_fx_rates.refresh_fx_rates_task
run_cron_evaluator_job_task = run_cron_evaluator_job.run_cron_evaluator_job_task
ingest_knowledge_document_task = ingest_knowledge_document.ingest_knowledge_document_task

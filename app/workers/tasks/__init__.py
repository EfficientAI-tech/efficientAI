"""Celery task modules - import to register tasks with the app."""

from app.workers.config import celery_app

# Import task modules to register tasks with Celery
from . import process_evaluation
from . import process_evaluator_result
from . import run_evaluator
from . import run_prompt_optimization
from . import run_judge_alignment
from . import agent_flowchart_jobs
from . import initiate_vobiz_outbound
from . import finalize_telephony_recording
from . import flush_usage_counters
from . import recompute_usage_costs
from . import prune_oss_usage_history
from . import dispatch_cron_jobs
from . import refresh_fx_rates
from . import run_cron_evaluator_job
from . import trace_tasks
from . import langfuse_tasks
from . import trace_eval_tasks
from . import ingest_knowledge_document
from . import run_harbor_simulation
from . import analyze_simulation_run_failures

__all__ = [
    "celery_app",
    "process_evaluation_task",
    "process_evaluator_result_task",
    "run_evaluator_task",
    "run_prompt_optimization_task",
    "run_judge_alignment_task",
    "generate_agent_flowchart_task",
    "map_agent_flowchart_prompt_sections_task",
    "initiate_vobiz_outbound_call_task",
    "finalize_telephony_recording_task",
]

process_evaluation_task = process_evaluation.process_evaluation_task
process_evaluator_result_task = process_evaluator_result.process_evaluator_result_task
run_evaluator_task = run_evaluator.run_evaluator_task
run_prompt_optimization_task = run_prompt_optimization.run_prompt_optimization_task
run_judge_alignment_task = run_judge_alignment.run_judge_alignment_task
generate_agent_flowchart_task = agent_flowchart_jobs.generate_agent_flowchart_task
map_agent_flowchart_prompt_sections_task = (
    agent_flowchart_jobs.map_agent_flowchart_prompt_sections_task
)
initiate_vobiz_outbound_call_task = initiate_vobiz_outbound.initiate_vobiz_outbound_call_task
finalize_telephony_recording_task = (
    finalize_telephony_recording.finalize_telephony_recording_task
)
flush_usage_counters_task = flush_usage_counters.flush_usage_counters_task
recompute_usage_costs_task = recompute_usage_costs.recompute_usage_costs_task
prune_oss_usage_history_task = prune_oss_usage_history.prune_oss_usage_history_task
dispatch_cron_jobs_task = dispatch_cron_jobs.dispatch_cron_jobs_task
refresh_fx_rates_task = refresh_fx_rates.refresh_fx_rates_task
run_cron_evaluator_job_task = run_cron_evaluator_job.run_cron_evaluator_job_task
ingest_knowledge_document_task = ingest_knowledge_document.ingest_knowledge_document_task

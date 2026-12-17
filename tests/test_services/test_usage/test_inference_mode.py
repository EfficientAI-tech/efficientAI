from app.services.usage.inference_mode import (
    inference_mode_for_evaluation_usage,
    resolve_inference_filter,
    should_split_inference_rows,
)


def test_resolve_inference_filter_prefers_inference_mode():
    assert resolve_inference_filter("batch_any", None) == "batch_any"
    assert resolve_inference_filter("sync", "batch") == "sync"
    assert resolve_inference_filter(None, "batch") == "batch"


def test_should_split_inference_rows_only_model_and_scoped_usage_kind():
    assert should_split_inference_rows(group_by="model", model_filter=None)
    assert not should_split_inference_rows(group_by="resource", model_filter="gpt-4o")
    assert should_split_inference_rows(group_by="usage_kind", model_filter="gpt-4o")
    assert not should_split_inference_rows(group_by="usage_kind", model_filter=None)


def test_inference_mode_for_evaluation_usage_priority():
    assert (
        inference_mode_for_evaluation_usage(
            has_openrouter_batch=True,
            has_litellm_batch=True,
            eval_inference_mode="sync",
        )
        == "openrouter_batch"
    )
    assert (
        inference_mode_for_evaluation_usage(
            has_openrouter_batch=False,
            has_litellm_batch=True,
            eval_inference_mode="sync",
        )
        == "batch"
    )
    assert (
        inference_mode_for_evaluation_usage(
            has_openrouter_batch=False,
            has_litellm_batch=False,
            eval_inference_mode="batch",
        )
        == "batch"
    )
    assert (
        inference_mode_for_evaluation_usage(
            has_openrouter_batch=False,
            has_litellm_batch=False,
            eval_inference_mode="sync",
        )
        == "sync"
    )
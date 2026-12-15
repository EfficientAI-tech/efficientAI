"""Opt-in provider batch inference: JSONL, chunking, ingest fold, and pricing."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from uuid import UUID, uuid4

from app.models.schemas import CallImportEvaluationCreate
from fastapi import HTTPException

from app.services.evaluation.batch_runs import assert_batch_mode_allowed, should_park_for_batch
from app.services.evaluation.batch_schema import (
    BATCH_CHUNK_MAX_ROWS,
    JsonlChunkSpool,
    batch_block_reason,
    batch_custom_id,
    build_response_schema,
    chunk_jsonl_lines,
    collecting_gate_from_counts,
    batch_meta_terminal,
    note_planned_bucket,
    batch_usage_snapshot,
    fold_bucket_result,
    index_parsed_lines,
    seal_batch_scores,
    job_status_is_polled,
    judge_buckets_block_reason,
    missing_batch_transcript_error,
    parse_custom_id,
    parse_output_jsonl,
    provider_jsonl_line,
    sanitize_gemini_schema,
)
from app.services.usage.normalize import normalize_llm_usage
from app.services.usage.pricing import (
    RateCard,
    UsageMetrics,
    compute_cost,
    rate_multiplier_for_context,
)

ROW_A = UUID("11111111-1111-1111-1111-111111111111")
ROW_B = UUID("22222222-2222-2222-2222-222222222222")


def _metric(name: str, metric_type: str = "boolean"):
    return SimpleNamespace(
        id=uuid4(),
        name=name,
        metric_type=metric_type,
        custom_data_type=None,
        custom_config={},
        capture_rationale=True,
        parent_metric_id=None,
    )


def _messages():
    return [
        {"role": "system", "content": "Score the call."},
        {"role": "user", "content": "Transcript: hello"},
    ]


def _schema():
    metric = _metric("Greeting")
    return build_response_schema(None, [metric]), metric


def test_create_payload_defaults_to_sync():
    payload = CallImportEvaluationCreate(metric_ids=[uuid4()])
    assert payload.inference_mode == "sync"


def test_batch_mode_is_opt_in_until_collecting_starts():
    sync = SimpleNamespace(inference_mode="sync", batch_collecting=False)
    parked = SimpleNamespace(inference_mode="batch", batch_collecting=True)
    retry = SimpleNamespace(inference_mode="batch", batch_collecting=False)
    assert should_park_for_batch(sync) is False
    assert should_park_for_batch(parked) is True
    assert should_park_for_batch(parked, ["metric-id"]) is False
    assert should_park_for_batch(retry) is False
    retried_row = SimpleNamespace(metric_scores={"_batch_sync": True})
    assert should_park_for_batch(parked, eval_row=retried_row) is False


def test_batch_rejected_for_together_jev_and_non_gemini_google():
    assert "together" in (batch_block_reason("together", "llama-3") or "")
    assert "JEV/TEV" in (batch_block_reason("openai", "tev1-judge") or "")
    assert batch_block_reason(None, None) is None
    assert batch_block_reason("openai", "gpt-4o") is None
    assert batch_block_reason("anthropic", "claude-3-5-sonnet") is None
    assert batch_block_reason("google", "gemini-2.5-flash") is None
    assert "Gemini" in (batch_block_reason("google", "palm-2") or "")
    reason = judge_buckets_block_reason(
        [("openai", "gpt-4o"), ("together", "llama-3")]
    )
    assert reason and "together" in reason


def test_provider_jsonl_shapes_and_gemini_sanitizer():
    schema, _metric_obj = _schema()
    dirty = {
        "title": "drop-me",
        "type": "object",
        "$defs": {"X": {"type": "string"}},
        "anyOf": [{"type": "string"}, {"type": "null"}],
        "properties": {"greeting": {"title": "Greeting", "type": ["boolean", "null"]}},
    }
    cleaned = sanitize_gemini_schema(dirty)
    assert "title" not in cleaned
    assert "$defs" not in cleaned
    assert "anyOf" not in cleaned
    assert cleaned == {"type": "STRING"}
    nested = sanitize_gemini_schema(
        {
            "type": "object",
            "additionalProperties": True,
            "properties": {"greeting": {"title": "Greeting", "type": "boolean"}},
        }
    )
    assert nested["properties"]["greeting"] == {"type": "BOOLEAN"}
    assert "additionalProperties" not in nested
    sanitized = sanitize_gemini_schema(schema)
    assert "$defs" not in json.dumps(sanitized)
    assert "additionalProperties" not in json.dumps(sanitized)

    custom_id = batch_custom_id(ROW_A, 0)
    openai_line = json.loads(
        provider_jsonl_line(
            "openai",
            custom_id=custom_id,
            model="gpt-4o",
            messages=_messages(),
            max_tokens=2000,
            temperature=0.3,
            response_schema=schema,
        )
    )
    assert openai_line["custom_id"] == str(ROW_A)
    assert openai_line["url"] == "/v1/chat/completions"
    assert openai_line["body"]["response_format"]["type"] == "json_schema"
    assert openai_line["body"]["messages"][0]["role"] == "system"

    anthropic_line = json.loads(
        provider_jsonl_line(
            "anthropic",
            custom_id=batch_custom_id(ROW_A, 1),
            model="claude-3-5-sonnet",
            messages=_messages(),
            max_tokens=2000,
            temperature=0.3,
            response_schema=schema,
        )
    )
    assert anthropic_line["custom_id"] == f"{ROW_A}_1"
    assert anthropic_line["params"]["system"][0]["cache_control"]["type"] == "ephemeral"
    anthropic_schema = anthropic_line["params"]["output_config"]["format"]["schema"]
    assert anthropic_schema["additionalProperties"] is False
    assert anthropic_schema["required"]
    assert parse_custom_id(anthropic_line["custom_id"]) == ROW_A

    gemini_line = json.loads(
        provider_jsonl_line(
            "google",
            custom_id=str(ROW_B),
            model="gemini-2.5-flash",
            messages=_messages(),
            max_tokens=4096,
            temperature=0.3,
            response_schema=schema,
        )
    )
    assert gemini_line["key"] == str(ROW_B)
    generation = gemini_line["request"]["generationConfig"]
    assert generation["responseMimeType"] == "application/json"
    assert "title" not in json.dumps(generation["responseSchema"])
    assert generation["thinkingConfig"]["thinkingBudget"] == 0
    pro_line = json.loads(
        provider_jsonl_line(
            "google",
            custom_id=str(ROW_B),
            model="gemini-2.5-pro",
            messages=_messages(),
            max_tokens=4096,
            temperature=0.3,
            response_schema=schema,
        )
    )
    assert pro_line["request"]["generationConfig"]["thinkingConfig"]["thinkingBudget"] == 128


def test_output_maps_by_custom_id_out_of_order_and_keeps_partial_failures():
    payload = "\n".join(
        [
            json.dumps(
                {
                    "custom_id": str(ROW_B),
                    "response": {
                        "status_code": 200,
                        "body": {
                            "choices": [{"message": {"content": "{\"greeting\": true}"}}],
                            "usage": {
                                "prompt_tokens": 10,
                                "completion_tokens": 4,
                                "prompt_tokens_details": {"cached_tokens": 3},
                            },
                        },
                    },
                }
            ),
            json.dumps(
                {
                    "custom_id": str(ROW_A),
                    "error": {"message": "provider exploded"},
                }
            ),
        ]
    )
    indexed = index_parsed_lines(parse_output_jsonl("openai", payload))
    assert list(indexed) == [ROW_B, ROW_A] or set(indexed) == {ROW_A, ROW_B}
    assert indexed[ROW_A].error
    assert indexed[ROW_B].text and "greeting" in indexed[ROW_B].text
    assert indexed[ROW_A].eval_row_id == ROW_A

    scores, terminal = fold_bucket_result(
        {},
        {"m1": {"value": True}},
        bucket_key_value="bucket-a",
        outcome="ok",
        expected=1,
    )
    assert terminal == "completed"
    assert scores["m1"]["value"] is True
    assert "_batch" not in scores

    partial, status = fold_bucket_result(
        {},
        {"m1": {"value": True}},
        bucket_key_value="bucket-a",
        outcome="ok",
        expected=2,
    )
    assert status is None
    failed, failed_status = fold_bucket_result(
        partial,
        None,
        bucket_key_value="bucket-b",
        outcome="error",
        expected=2,
    )
    assert failed_status == "failed"
    assert failed["m1"]["value"] is True

    again, again_status = fold_bucket_result(
        partial,
        {"m1": {"value": False}},
        bucket_key_value="bucket-a",
        outcome="ok",
        expected=2,
    )
    assert again["m1"]["value"] is True
    assert again_status is None


def test_chunk_split_on_row_count_and_byte_cap():
    lines = [b'{"n": %d}\n' % i for i in range(BATCH_CHUNK_MAX_ROWS + 5)]
    chunks = list(chunk_jsonl_lines(lines, max_rows=10_000, max_bytes=10**12))
    assert len(chunks) == 2
    assert len(chunks[0]) == 10_000
    assert len(chunks[1]) == 5

    wide = [b"x" * 80 for _ in range(5)]
    byte_chunks = list(chunk_jsonl_lines(wide, max_rows=100, max_bytes=100))
    assert len(byte_chunks) > 1
    for chunk in byte_chunks:
        assert sum(len(line) for line in chunk) <= 100 or len(chunk) == 1


def test_usage_shapes_record_cache_tokens_at_half_price():
    openai = normalize_llm_usage(
        usage={
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "prompt_tokens_details": {"cached_tokens": 40},
        }
    )
    anthropic = normalize_llm_usage(
        usage={
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_read_input_tokens": 15,
            "cache_creation_input_tokens": 5,
        }
    )
    gemini = normalize_llm_usage(
        usage={
            "promptTokenCount": 80,
            "candidatesTokenCount": 10,
            "cachedContentTokenCount": 7,
        }
    )
    assert (openai.prompt_tokens, openai.completion_tokens, openai.cache_read_tokens) == (
        100,
        20,
        40,
    )
    assert anthropic.cache_read_tokens == 15
    assert anthropic.cache_creation_tokens == 5
    assert (gemini.prompt_tokens, gemini.completion_tokens, gemini.cache_read_tokens) == (
        80,
        10,
        7,
    )

    rate = RateCard(
        source="test",
        rate_id=uuid4(),
        input_micro_usd_per_million=1_000_000,
        output_micro_usd_per_million=2_000_000,
        cache_read_micro_usd_per_million=500_000,
    )
    metrics = UsageMetrics(
        prompt_tokens=openai.prompt_tokens,
        completion_tokens=openai.completion_tokens,
        cache_read_tokens=openai.cache_read_tokens,
    )
    full = compute_cost(metrics, rate)
    half = compute_cost(metrics, rate, rate_multiplier=0.5)
    assert half.total_cost_micro_usd * 2 == full.total_cost_micro_usd
    assert half.cache_read_cost_micro_usd * 2 == full.cache_read_cost_micro_usd
    assert rate_multiplier_for_context({"billing_tier": "batch"}) == 0.5
    assert rate_multiplier_for_context({}) == 1.0


def test_missing_transcript_message_matches_live_judge():
    assert missing_batch_transcript_error("diarised") == (
        "No diarised transcript for this row; LLM-evaluated metrics could not be scored."
    )


def test_collecting_gate_waits_for_transcription_and_materialize():
    assert collecting_gate_from_counts(
        expected=10, seen=4, unparked_pending=4, parked=0
    ) == "wait"
    assert collecting_gate_from_counts(
        expected=10, seen=10, unparked_pending=3, parked=7
    ) == "wait"
    assert collecting_gate_from_counts(
        expected=10, seen=10, unparked_pending=0, parked=6
    ) == "submit"
    assert collecting_gate_from_counts(
        expected=10, seen=10, unparked_pending=0, parked=0
    ) == "idle"
    assert collecting_gate_from_counts(
        expected=0, seen=0, unparked_pending=0, parked=0
    ) == "wait"


def test_retrying_the_same_bucket_does_not_raise_expected_count():
    once = note_planned_bucket({}, "bucket-a")
    twice = note_planned_bucket(once, "bucket-a")
    both = seal_batch_scores(note_planned_bucket(twice, "bucket-b"))
    assert twice["_batch"]["expected"] == 1
    assert both["_batch"]["expected"] == 2
    _scores, terminal = fold_bucket_result(
        both,
        {"m1": {"value": True}},
        bucket_key_value="bucket-a",
        outcome="ok",
    )
    assert terminal is None
    _scores, terminal = fold_bucket_result(
        _scores,
        {"m2": {"value": False}},
        bucket_key_value="bucket-b",
        outcome="ok",
    )
    assert terminal == "completed"


def test_first_result_completes_an_unsealed_single_bucket():
    """One judge file is done when its only planned bucket reports back.

    OpenAI, Anthropic, and Google all land here. The provider parser is
    not involved; ingest calls this fold for every provider.
    """
    planned = note_planned_bucket({}, '["openai","gpt-5.6-luna",null,null]')
    assert planned["_batch"].get("sealed") is not True
    merged, terminal = fold_bucket_result(
        planned,
        {"metric-1": {"value": 0.9}},
        bucket_key_value='["openai","gpt-5.6-luna",null,null]',
        outcome="ok",
    )
    assert terminal == "completed"
    assert merged["metric-1"]["value"] == 0.9
    assert "_batch" not in merged


def test_unsealed_second_bucket_is_kept_until_it_reports():
    planned = note_planned_bucket({}, "bucket-a")
    planned = note_planned_bucket(planned, "bucket-b")
    partial, status = fold_bucket_result(
        planned,
        {"m1": {"value": True}},
        bucket_key_value="bucket-a",
        outcome="ok",
    )
    assert status is None
    assert partial["_batch"]["planned"] == ["bucket-a", "bucket-b"]
    finished, terminal = fold_bucket_result(
        partial,
        {"m2": {"value": False}},
        bucket_key_value="bucket-b",
        outcome="ok",
    )
    assert terminal == "completed"
    assert finished["m1"]["value"] is True
    assert "_batch" not in finished


def test_stripped_batch_meta_still_counts_as_finished():
    """Rows saved before ``planned`` was preserved must not be sent again."""
    stored = {
        "expected": 1,
        "done": {'["google","gemini-2.5-flash",null,null]': "ok"},
    }
    assert batch_meta_terminal(stored) == "completed"
    waiting = {
        "expected": 2,
        "planned": ["bucket-a", "bucket-b"],
        "done": {"bucket-a": "ok"},
    }
    assert batch_meta_terminal(waiting) is None


def test_fold_completes_when_all_planned_buckets_are_done_without_sealed():
    scores = {
        "_batch": {
            "expected": 1,
            "planned": ['["openai","gpt-4o",null,null]'],
            "done": {'["openai","gpt-4o",null,null]': "ok"},
        },
        "metric-1": {"value": True, "type": "boolean"},
    }
    merged, terminal = fold_bucket_result(
        scores,
        None,
        bucket_key_value='["openai","gpt-4o",null,null]',
        outcome="ok",
    )
    assert terminal == "completed"
    assert "_batch" not in merged


def test_completed_job_is_not_polled_again():
    assert job_status_is_polled("submitted") is True
    assert job_status_is_polled("in_progress") is True
    assert job_status_is_polled("completed") is False
    assert job_status_is_polled("ingesting") is False
    assert job_status_is_polled("failed") is False


def test_jsonl_spool_rotates_to_disk_without_keeping_lines():
    spool = JsonlChunkSpool(max_rows=2, max_bytes=10_000)
    paths = []
    try:
        for index in range(5):
            finished = spool.write(f'{{"n": {index}}}\n'.encode(), index)
            if finished is not None:
                paths.append(finished)
        last = spool.finish()
        if last is not None:
            paths.append(last)
        assert len(paths) == 3
        assert [len(row_ids) for _path, row_ids in paths] == [2, 2, 1]
        for path, row_ids in paths:
            with open(path, "rb") as handle:
                body = handle.read().splitlines()
            assert len(body) == len(row_ids)
        assert spool._row_ids == []
    finally:
        for path, _row_ids in paths:
            import os

            if os.path.exists(path):
                os.unlink(path)
        spool.discard()


def test_batch_mode_rejects_together_jev_and_override():
    metric = SimpleNamespace(id=uuid4(), name="Quality", scoring_method="llm")
    with pytest.raises(HTTPException) as together:
        assert_batch_mode_allowed(
            None,
            [metric],
            overrides=None,
            run_provider="together",
            run_model="llama-3",
            run_llm_config=None,
            run_credential_id=None,
        )
    assert together.value.status_code == 400
    assert "together" in together.value.detail

    with pytest.raises(HTTPException) as jev:
        assert_batch_mode_allowed(
            None,
            [metric],
            overrides=None,
            run_provider="openai",
            run_model="tev1-judge",
            run_llm_config=None,
            run_credential_id=None,
        )
    assert "JEV/TEV" in jev.value.detail

    with pytest.raises(HTTPException) as override:
        assert_batch_mode_allowed(
            None,
            [metric],
            overrides={str(metric.id): {"provider": "azure", "model": "gpt-4o"}},
            run_provider="openai",
            run_model="gpt-4o",
            run_llm_config=None,
            run_credential_id=None,
        )
    assert "azure" in override.value.detail

    assert_batch_mode_allowed(
        None,
        [metric],
        overrides=None,
        run_provider="openai",
        run_model="gpt-4o",
        run_llm_config=None,
        run_credential_id=None,
    )


def test_malformed_jsonl_keeps_valid_lines_and_anthropic_errors_keep_their_reason():
    payload = "\n".join(
        [
            json.dumps(
                {
                    "custom_id": str(ROW_A),
                    "response": {
                        "status_code": 200,
                        "body": {"choices": [{"message": {"content": "{\"ok\": true}"}}]},
                    },
                }
            ),
            "{not-json",
        ]
    )
    indexed = index_parsed_lines(parse_output_jsonl("openai", payload))
    assert indexed[ROW_A].text
    assert any(line.error == "malformed batch output line" for line in parse_output_jsonl("openai", payload))

    errored = parse_output_jsonl(
        "anthropic",
        json.dumps(
            {
                "custom_id": str(ROW_B),
                "result": {
                    "type": "errored",
                    "error": {"message": "overloaded"},
                },
            }
        ),
    )
    assert errored[0].error and "overloaded" in errored[0].error


def test_gemini_precondition_is_a_permanent_key_refusal():
    from app.services.evaluation.batch_provider import gemini_batch_refusal_message

    message = gemini_batch_refusal_message(
        'Gemini batch create failed (400): {"error": {"status": "FAILED_PRECONDITION"}}'
    )
    assert message and "paid billing account" in message
    assert gemini_batch_refusal_message("temporary 503") is None


def test_gemini_batch_create_names_the_uploaded_file():
    from app.services.evaluation.batch_provider import TransportResponse, submit_batch

    seen: list[dict] = []

    class Gemini:
        def request(self, method, url, **kwargs):
            if url.endswith("/upload/v1beta/files"):
                return TransportResponse(
                    200,
                    b"{}",
                    headers={"x-goog-upload-url": "https://uploads.example/session"},
                )
            if url == "https://uploads.example/session":
                return TransportResponse(
                    200,
                    b'{"file": {"name": "https://generativelanguage.googleapis.com/v1beta/files/abc123"}}',
                    headers={},
                )
            if "/v1beta/files/abc123" in url:
                return TransportResponse(200, b'{"state": "ACTIVE"}', headers={})
            seen.append(kwargs.get("json_body") or {})
            return TransportResponse(200, b'{"name": "batches/job-1"}', headers={})

    handle = submit_batch(
        "google",
        api_key="local-fixture",
        model="gemini-3-flash-preview",
        jsonl=b'{"key": "row-1", "request": {}}\n',
        transport=Gemini(),
    )
    assert handle.provider_batch_id == "batches/job-1"
    assert handle.input_file_id == "files/abc123"
    assert seen[0]["batch"]["inputConfig"]["fileName"] == "files/abc123"
    assert "file_name" not in seen[0]["batch"].get("input_config", {})
    assert "input_config" not in seen[0]["batch"]


def test_openai_result_file_is_jsonl_not_one_json_document():
    from app.services.evaluation.batch_provider import (
        ProviderBatchStatus,
        TransportResponse,
        download_batch_output,
    )

    class JsonlFile:
        def request(self, *_args, **_kwargs):
            body = b'{"custom_id":"one"}\n{"custom_id":"two"}\n'
            return TransportResponse(200, body, headers={})

    output, _errors = download_batch_output(
        "openai",
        api_key="local",
        status=ProviderBatchStatus("completed", output_file_id="file-1"),
        transport=JsonlFile(),
    )
    assert output.count(b"\n") == 2


def test_anthropic_and_gemini_result_downloads_return_multiline_jsonl():
    from app.services.evaluation.batch_provider import (
        ProviderBatchStatus,
        TransportResponse,
        download_batch_output,
    )

    class JsonlUrl:
        def request(self, *_args, **_kwargs):
            body = b'{"custom_id":"one"}\n{"custom_id":"two"}\n'
            return TransportResponse(200, body, headers={})

    anthropic_out, _ = download_batch_output(
        "anthropic",
        api_key="local",
        status=ProviderBatchStatus("completed", results_url="https://example.test/out"),
        transport=JsonlUrl(),
    )
    assert anthropic_out.count(b"\n") == 2

    gemini_out, _ = download_batch_output(
        "google",
        api_key="local",
        status=ProviderBatchStatus("completed", output_file_id="files/abc"),
        transport=JsonlUrl(),
    )
    assert gemini_out.count(b"\n") == 2


def test_download_failure_is_not_an_empty_result():
    from app.services.evaluation.batch_provider import (
        ProviderBatchStatus,
        TransportResponse,
        download_batch_output,
    )

    class Unavailable:
        def request(self, *_args, **_kwargs):
            return TransportResponse(503, b"temporarily unavailable", headers={})

    with pytest.raises(RuntimeError, match="503"):
        download_batch_output(
            "openai",
            api_key="local",
            status=ProviderBatchStatus("completed", output_file_id="file-1"),
            transport=Unavailable(),
        )


def test_openai_cached_tokens_are_not_priced_twice_at_the_batch_rate():
    snapshot = batch_usage_snapshot(
        {
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "prompt_tokens_details": {"cached_tokens": 40},
        }
    )
    assert snapshot.prompt_tokens == 60
    assert snapshot.cache_read_tokens == 40
    anthropic = batch_usage_snapshot(
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_read_input_tokens": 40,
        }
    )
    assert anthropic.prompt_tokens == 100
    rate = RateCard(
        source="test",
        rate_id=uuid4(),
        input_micro_usd_per_million=1_000_000,
        cache_read_micro_usd_per_million=500_000,
    )
    cost = compute_cost(
        UsageMetrics(
            prompt_tokens=snapshot.prompt_tokens,
            cache_read_tokens=snapshot.cache_read_tokens,
        ),
        rate,
        rate_multiplier=0.5,
    )
    assert cost.total_cost_micro_usd == 40


def test_next_poll_at_allows_polls_until_25_hours():
    from datetime import datetime, timedelta, timezone

    from app.services.evaluation.batch_schema import next_poll_at

    now = datetime.now(timezone.utc)
    within = now - timedelta(hours=24, minutes=30)
    assert next_poll_at(within, now=now) is not None
    past = now - timedelta(hours=25, minutes=1)
    assert next_poll_at(past, now=now) is None


def test_provider_batch_has_output_for_partial_expired_jobs():
    from app.services.evaluation.batch_provider import ProviderBatchStatus
    from app.services.evaluation.batch_runs import _provider_batch_has_output

    assert _provider_batch_has_output(
        ProviderBatchStatus("expired", output_file_id="file-out")
    )
    assert _provider_batch_has_output(
        ProviderBatchStatus("cancelled", error_file_id="file-err")
    )
    assert not _provider_batch_has_output(ProviderBatchStatus("expired"))


def test_openai_error_jsonl_maps_batch_expired_per_row():
    openai_error = "\n".join(
        [
            json.dumps(
                {
                    "custom_id": str(ROW_A),
                    "response": None,
                    "error": {
                        "code": "batch_expired",
                        "message": "completion window expired",
                    },
                }
            )
        ]
    )
    lines = parse_output_jsonl("openai", openai_error.encode("utf-8"))
    assert len(lines) == 1
    assert lines[0].eval_row_id == ROW_A
    assert lines[0].error

"""Pure helpers for opt-in provider batch evaluation.

JSONL bodies, chunking, output parsing, and the Gemini schema sanitizer
live here so tests can cover them without a provider or a database.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Iterator
from uuid import UUID

from app.services.evaluation.batch_provider import (
    LITELLM_BATCH_APP_PROVIDERS,
    NATIVE_BATCH_APP_PROVIDERS,
    is_litellm_batch_provider,
    is_native_batch_provider,
)

BATCH_PROVIDERS = (
    frozenset(LITELLM_BATCH_APP_PROVIDERS)
    | frozenset({"openrouter"})
    | NATIVE_BATCH_APP_PROVIDERS
)
_OPENROUTER_PROVIDER = "openrouter"
_MODELS_JSON = (
    Path(__file__).resolve().parent.parent.parent / "config" / "models.json"
)
BATCH_WAIT_TASK_ID = "batch-wait"
BATCH_SYNC_KEY = "_batch_sync"
BATCH_CHUNK_MAX_ROWS = 10_000
BATCH_CHUNK_MAX_BYTES = 150 * 1024 * 1024
BATCH_RATE_MULTIPLIER = 0.5
MAX_BATCH_ATTEMPTS = 2

_GEMINI_DROP_KEYS = frozenset(
    {
        "$defs",
        "$schema",
        "$ref",
        "title",
        "anyOf",
        "oneOf",
        "allOf",
        "definitions",
        "additionalProperties",
    }
)
_GEMINI_TYPES = {
    "object": "OBJECT",
    "string": "STRING",
    "number": "NUMBER",
    "integer": "INTEGER",
    "boolean": "BOOLEAN",
    "array": "ARRAY",
}


def bucket_key(provider: str | None, model: str | None, config_key: str | None, credential_id: str | None) -> str:
    return json.dumps([provider, model, config_key, credential_id], separators=(",", ":"))


def stored_bucket_key(raw: str | None) -> str:
    """Stable id that fits ``eval_batch_jobs.llm_bucket_key`` (varchar 512).

    Short keys are stored as-is. Longer llm_config payloads are hashed so the
    value planned on the row matches the value saved on the job.
    """
    import hashlib

    value = raw or ""
    if value.startswith("sha256:") and len(value) == 71:
        return value
    if len(value) <= 512:
        return value
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def batch_custom_id(eval_row_id: UUID | str, bucket_index: int) -> str:
    """OpenAI custom_id: 1-64 chars of ``[A-Za-z0-9_-]``."""
    row_id = str(eval_row_id)
    if bucket_index <= 0:
        return row_id
    return f"{row_id}_{bucket_index}"


def parse_custom_id(value: str) -> UUID:
    raw = (value or "").strip()
    if "_" in raw:
        head, tail = raw.rsplit("_", 1)
        if tail.isdigit():
            raw = head
    return UUID(raw)


def _openrouter_batch_catalog_id(model: str) -> str:
    cleaned = (model or "").strip()
    if cleaned.endswith(":batch"):
        return cleaned
    return f"{cleaned}:batch"


def openrouter_batch_variant_exists(model: str) -> bool:
    """True when models.json lists a ``:batch`` catalog entry for this slug."""
    if not _MODELS_JSON.is_file():
        return False
    try:
        catalog = json.loads(_MODELS_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return _openrouter_batch_catalog_id(model) in catalog


def batch_block_reason(provider: str | None, model: str | None) -> str | None:
    """Why this judge cannot use a provider Batch API, or None when it can.

    Missing provider and model mean the historical OpenAI gpt-4o default,
    which is batch-capable.
    """
    from app.workers.tasks.helpers.llm_evaluation import _is_jev_model

    provider_norm = (provider or "").strip().lower()
    model_norm = (model or "").strip()
    if not provider_norm and not model_norm:
        provider_norm = "openai"
        model_norm = "gpt-4o"
    elif not provider_norm:
        provider_norm = "openai"
    elif not model_norm:
        model_norm = "gpt-4o"
    if _is_jev_model(model_norm):
        return (
            f"{model_norm} is a JEV/TEV classifier and cannot use batch inference."
        )
    if provider_norm == _OPENROUTER_PROVIDER:
        if not openrouter_batch_variant_exists(model_norm):
            return (
                f"{model_norm} has no OpenRouter batch variant in the model catalog. "
                "Pick a model that supports the OpenRouter Batch API."
            )
        return None
    if provider_norm not in BATCH_PROVIDERS:
        return (
            f"{provider_norm} does not support batch inference. "
            "Choose OpenAI, Azure, AWS, Mistral, xAI, Anthropic, Google, or OpenRouter."
        )
    if is_litellm_batch_provider(provider_norm) or is_native_batch_provider(provider_norm):
        return None
    return f"{provider_norm} does not support batch inference."


def judge_buckets_block_reason(
    buckets: Iterable[tuple[str | None, str | None]],
) -> str | None:
    for provider, model in buckets:
        reason = batch_block_reason(provider, model)
        if reason:
            return reason
    return None


def sanitize_gemini_schema(schema: Any) -> Any:
    """Drop JSON Schema keywords Gemini's responseSchema rejects."""
    if isinstance(schema, dict):
        if any(key in schema for key in ("anyOf", "oneOf", "allOf")):
            return {"type": "STRING"}
        cleaned: dict[str, Any] = {}
        for key, value in schema.items():
            if key in _GEMINI_DROP_KEYS:
                continue
            cleaned[key] = sanitize_gemini_schema(value)
        type_value = cleaned.get("type")
        if isinstance(type_value, list):
            concrete = [item for item in type_value if item != "null"]
            type_value = concrete[0] if concrete else "string"
        if isinstance(type_value, str):
            cleaned["type"] = _GEMINI_TYPES.get(type_value.lower(), type_value)
        return cleaned
    if isinstance(schema, list):
        return [sanitize_gemini_schema(item) for item in schema]
    return schema


def build_response_schema(metric_groups: list | None, llm_metrics: list) -> dict[str, Any]:
    """JSON schema whose keys match ``_map_evaluation_to_metrics``."""
    from app.workers.tasks.helpers.llm_evaluation import (
        _child_slug,
        _get_custom_data_type,
        _get_enum_options,
        _namespaced_child_key,
        _parent_key,
        _sequence_key,
        _use_namespaced_child_keys,
        _wants_rationale,
    )
    from app.workers.tasks.helpers.score_utils import get_metric_type_value

    properties: dict[str, Any] = {}
    use_namespaced = _use_namespaced_child_keys(metric_groups)

    def _add(key: str, schema: dict[str, Any]) -> None:
        properties[key] = schema

    def _value_schema(metric) -> dict[str, Any]:
        metric_type = get_metric_type_value(metric)
        custom = _get_custom_data_type(metric)
        if custom == "enum" or metric_type == "enum":
            options = _get_enum_options(metric)
            schema: dict[str, Any] = {"type": "string"}
            if options:
                schema["enum"] = list(options)
            return schema
        if metric_type == "boolean" or custom == "boolean":
            return {"type": "boolean"}
        if metric_type in {"number", "rating"} or custom == "number_range":
            return {"type": "number"}
        if metric_type == "text":
            return {"type": "string"}
        return {"type": "string"}

    def _add_metric(metric, *, boolean: bool = False) -> None:
        key = _child_slug(metric)
        _add(key, {"type": "boolean"} if boolean else _value_schema(metric))
        if _wants_rationale(metric) and get_metric_type_value(metric) != "text":
            _add(f"{key}_rationale", {"type": "string"})

    if metric_groups:
        for group in metric_groups:
            parent = group.parent_metric
            if parent is None:
                for metric in group.metrics:
                    _add_metric(metric)
                continue
            selection_mode = (getattr(parent, "selection_mode", None) or "multi_label").lower()
            for child in group.metrics:
                key = (
                    _namespaced_child_key(parent, child)
                    if use_namespaced
                    else _child_slug(child)
                )
                _add(key, {"type": "boolean"})
            if selection_mode == "single_choice":
                _add(_parent_key(parent), {"type": "string"})
            _add(
                _sequence_key(parent),
                {"type": "array", "items": {"type": "string"}},
            )
            if _wants_rationale(parent):
                _add(f"{_parent_key(parent)}_rationale", {"type": "string"})
    else:
        for metric in llm_metrics:
            _add_metric(metric)

    return {
        "type": "object",
        "properties": properties,
        "additionalProperties": True,
    }


def collecting_gate_from_counts(
    *,
    expected: int,
    seen: int,
    unparked_pending: int,
    parked: int,
) -> str:
    """Whether a batch run may submit.

    ``wait`` while rows are still materializing or a transcribe/audio task
    owns them. ``submit`` when at least one row is parked. ``idle`` when
    every row is already terminal.
    """
    if expected <= 0 or seen < expected or unparked_pending > 0:
        return "wait"
    if parked <= 0:
        return "idle"
    return "submit"


POLLABLE_JOB_STATUSES = ("submitted", "in_progress")


def note_planned_bucket(scores: dict | None, bucket_key_value: str) -> dict:
    """Record that this row was included in a provider bucket.

    Repeating the same bucket on a retry does not raise the expected count,
    so one successful result can still finish the row.
    """
    merged = dict(scores or {})
    progress = dict(merged.get("_batch") or {})
    planned = [str(item) for item in (progress.get("planned") or [])]
    if bucket_key_value not in planned:
        planned.append(bucket_key_value)
    done = progress.get("done") if isinstance(progress.get("done"), dict) else {}
    progress["planned"] = planned
    progress["expected"] = len(planned)
    progress["done"] = done
    merged["_batch"] = progress
    return merged


def job_status_is_polled(status: str) -> bool:
    """Completed and failed jobs are not polled again."""
    return status in POLLABLE_JOB_STATUSES


def missing_batch_transcript_error(label: str) -> str:
    return (
        f"No {label} transcript for this row; LLM-evaluated metrics could not be scored."
    )


class JsonlChunkSpool:
    """Write JSONL to one temp file and rotate at the row or byte cap.

    Only the open chunk is on disk. Closed chunk paths are returned to the
    caller, which uploads and deletes them. Line bodies are not kept in memory.
    """

    def __init__(
        self,
        *,
        max_rows: int = BATCH_CHUNK_MAX_ROWS,
        max_bytes: int = BATCH_CHUNK_MAX_BYTES,
    ) -> None:
        self.max_rows = max_rows
        self.max_bytes = max_bytes
        self._fh = None
        self._path: str | None = None
        self._rows = 0
        self._size = 0
        self._row_ids: list[Any] = []

    def write(self, line: bytes, row_id: Any) -> tuple[str, list[Any]] | None:
        payload = line if line.endswith(b"\n") else line + b"\n"
        finished = None
        if self._rows and (
            self._rows >= self.max_rows or self._size + len(payload) > self.max_bytes
        ):
            finished = self._rotate()
        self._ensure()
        self._fh.write(payload)
        self._rows += 1
        self._size += len(payload)
        self._row_ids.append(row_id)
        return finished

    def finish(self) -> tuple[str, list[Any]] | None:
        if not self._rows:
            self.discard()
            return None
        return self._rotate()

    def discard(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        if self._path and os.path.exists(self._path):
            os.unlink(self._path)
        self._path = None
        self._rows = 0
        self._size = 0
        self._row_ids = []

    def _ensure(self) -> None:
        if self._fh is not None:
            return
        import tempfile

        handle = tempfile.NamedTemporaryFile(
            prefix="eval-batch-",
            suffix=".jsonl",
            delete=False,
        )
        self._fh = handle
        self._path = handle.name

    def _rotate(self) -> tuple[str, list[Any]]:
        path = self._path or ""
        row_ids = list(self._row_ids)
        if self._fh is not None:
            self._fh.close()
        self._fh = None
        self._path = None
        self._rows = 0
        self._size = 0
        self._row_ids = []
        return path, row_ids


def chunk_jsonl_lines(
    lines: Iterable[bytes],
    *,
    max_rows: int = BATCH_CHUNK_MAX_ROWS,
    max_bytes: int = BATCH_CHUNK_MAX_BYTES,
) -> Iterator[list[bytes]]:
    """Split JSONL records on row count or byte size, whichever hits first."""
    chunk: list[bytes] = []
    size = 0
    for line in lines:
        payload = line if line.endswith(b"\n") else line + b"\n"
        if chunk and (len(chunk) >= max_rows or size + len(payload) > max_bytes):
            yield chunk
            chunk = []
            size = 0
        chunk.append(payload)
        size += len(payload)
    if chunk:
        yield chunk


def _system_and_user(messages: list[dict[str, Any]]) -> tuple[str, str]:
    system_parts: list[str] = []
    user_parts: list[str] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content") or ""
        if not isinstance(content, str):
            content = json.dumps(content)
        if role == "system":
            system_parts.append(content)
        else:
            user_parts.append(content)
    return "\n\n".join(system_parts), "\n\n".join(user_parts)


# Chat Completions accepts these aliases. The Batch API only accepts the concrete id.
_OPENAI_BATCH_MODEL_ALIASES = {
    "gpt-5.6": "gpt-5.6-sol",
}


def openai_batch_model_id(model: str) -> str:
    raw = (model or "").strip()
    key = raw.split("/", 1)[1] if raw.lower().startswith("openai/") else raw
    return _OPENAI_BATCH_MODEL_ALIASES.get(key, raw)


def _openai_model_base(model: str) -> str:
    raw = (model or "").strip()
    if raw.lower().startswith("openai/"):
        return raw.split("/", 1)[1]
    return raw


def _is_openai_reasoning_model(model: str) -> bool:
    return _openai_model_base(model).lower().startswith(("o1", "o3", "o4", "gpt-5"))


def _batch_sampling_extras(llm_config: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(llm_config, dict):
        return {}
    extras: dict[str, Any] = {}
    for key in (
        "top_p",
        "top_k",
        "frequency_penalty",
        "presence_penalty",
        "seed",
    ):
        value = llm_config.get(key)
        if value is not None:
            extras[key] = value
    return extras


def openai_jsonl_line(
    *,
    custom_id: str,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float,
    response_schema: dict[str, Any],
    llm_config: dict[str, Any] | None = None,
) -> bytes:
    resolved_model = openai_batch_model_id(model)
    token_field = "max_completion_tokens" if _is_openai_reasoning_model(resolved_model) else "max_tokens"
    request_body = {
        "model": resolved_model,
        "messages": messages,
        token_field: max_tokens,
        "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "call_evaluation",
                    "strict": False,
                    "schema": response_schema,
                },
            },
    }
    if token_field == "max_tokens":
        request_body["temperature"] = temperature
        request_body.update(_batch_sampling_extras(llm_config))
    body = {
        "custom_id": custom_id,
        "method": "POST",
        "url": "/v1/chat/completions",
        "body": request_body,
    }
    return (json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8")


def anthropic_output_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Anthropic structured output requires closed objects."""

    def _walk(node: Any) -> Any:
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if not isinstance(node, dict):
            return node
        cleaned = {
            key: _walk(value)
            for key, value in node.items()
            if key != "additionalProperties"
        }
        if cleaned.get("type") == "object":
            cleaned["additionalProperties"] = False
            properties = cleaned.get("properties")
            if isinstance(properties, dict) and properties:
                cleaned["required"] = list(properties)
        return cleaned

    return _walk(schema)


def anthropic_request(
    *,
    custom_id: str,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float,
    response_schema: dict[str, Any],
    llm_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    system, user = _system_and_user(messages)
    params: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": [
                {
                    "type": "text",
                    "text": system,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": user}],
            "output_config": {
                "format": {
                    "type": "json_schema",
                    "schema": anthropic_output_schema(response_schema),
                }
            },
        }
    sampling = _batch_sampling_extras(llm_config)
    if sampling.get("top_p") is not None:
        params["top_p"] = sampling["top_p"]
    if sampling.get("top_k") is not None:
        params["top_k"] = sampling["top_k"]
    return {
        "custom_id": custom_id,
        "params": params,
    }


def gemini_jsonl_line(
    *,
    custom_id: str,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float,
    response_schema: dict[str, Any],
    llm_config: dict[str, Any] | None = None,
) -> bytes:
    system, user = _system_and_user(messages)
    generation: dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseSchema": sanitize_gemini_schema(response_schema),
        "maxOutputTokens": max_tokens,
        "temperature": temperature,
    }
    sampling = _batch_sampling_extras(llm_config)
    if sampling.get("top_p") is not None:
        generation["topP"] = sampling["top_p"]
    if sampling.get("top_k") is not None:
        generation["topK"] = sampling["top_k"]
    if sampling.get("seed") is not None:
        generation["seed"] = sampling["seed"]
    lowered = (model or "").lower()
    if "gemini-2.5" in lowered or "gemini-2-5" in lowered:
        # Pro cannot disable thinking. Flash matches the live judge at zero.
        budget = 128 if "pro" in lowered and "flash" not in lowered else 0
        generation["thinkingConfig"] = {"thinkingBudget": budget}
    elif "gemini-3" in lowered:
        generation["thinkingConfig"] = {
            "thinkingLevel": "LOW" if "pro" in lowered else "MINIMAL"
        }
    body = {
        "key": custom_id,
        "request": {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": generation,
        },
    }
    return (json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8")


def provider_jsonl_line(
    provider: str,
    *,
    custom_id: str,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float,
    response_schema: dict[str, Any],
    llm_config: dict[str, Any] | None = None,
) -> bytes:
    """Provider-specific batch input lines (OpenAI-shaped for LiteLLM / OpenRouter)."""
    key = (provider or "").strip().lower()
    if key == "anthropic":
        request = anthropic_request(
            custom_id=custom_id,
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            response_schema=response_schema,
            llm_config=llm_config,
        )
        return (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
    if key == "google":
        return gemini_jsonl_line(
            custom_id=custom_id,
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            response_schema=response_schema,
            llm_config=llm_config,
        )
    if key == _OPENROUTER_PROVIDER or is_litellm_batch_provider(key):
        return openai_jsonl_line(
            custom_id=custom_id,
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            response_schema=response_schema,
            llm_config=llm_config,
        )
    raise ValueError(f"Unsupported batch provider '{provider}'")


@dataclass
class ParsedBatchLine:
    custom_id: str
    text: str | None = None
    error: str | None = None
    usage: dict[str, Any] | None = None
    eval_row_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.eval_row_id is None and self.custom_id:
            try:
                self.eval_row_id = parse_custom_id(self.custom_id)
            except (TypeError, ValueError):
                self.eval_row_id = None


def _output_parser_provider(provider: str) -> str:
    key = (provider or "").strip().lower()
    if key == _OPENROUTER_PROVIDER:
        return _OPENROUTER_PROVIDER
    if key in {"anthropic", "google"}:
        return key
    if is_litellm_batch_provider(key) or key == "openai":
        return "openai"
    raise ValueError(f"Unsupported batch provider '{provider}'")


def parse_output_line(provider: str, record: dict[str, Any]) -> ParsedBatchLine:
    parser = _output_parser_provider(provider)
    if parser == "openai":
        return _parse_openai_line(record)
    if parser == _OPENROUTER_PROVIDER:
        return _parse_openrouter_line(record)
    if parser == "anthropic":
        return _parse_anthropic_line(record)
    if parser == "google":
        return _parse_gemini_line(record)
    raise ValueError(f"Unsupported batch provider '{provider}'")


def _salvage_custom_id(line: str) -> str:
    match = re.search(r'"(?:custom_id|key)"\s*:\s*"([^"]+)"', line)
    return match.group(1) if match else ""


def parse_output_jsonl(provider: str, payload: bytes | str) -> list[ParsedBatchLine]:
    """Parse each record independently. One bad line does not drop the file."""
    if isinstance(payload, bytes):
        text = payload.decode("utf-8", errors="replace")
    else:
        text = payload
    parsed: list[ParsedBatchLine] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            parsed.append(
                ParsedBatchLine(
                    custom_id=_salvage_custom_id(line),
                    error="malformed batch output line",
                )
            )
            continue
        if isinstance(record, dict):
            parsed.append(parse_output_line(provider, record))
    return parsed


def _parse_openai_line(record: dict[str, Any]) -> ParsedBatchLine:
    custom_id = str(record.get("custom_id") or "")
    if record.get("error"):
        return ParsedBatchLine(custom_id=custom_id, error=_error_text(record.get("error")))
    response = record.get("response") or {}
    status = response.get("status_code")
    body = response.get("body") or {}
    if status and int(status) >= 400:
        return ParsedBatchLine(custom_id=custom_id, error=_error_text(body.get("error") or body))
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return ParsedBatchLine(custom_id=custom_id, error="missing completion content")
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else None
    return ParsedBatchLine(custom_id=custom_id, text=text if isinstance(text, str) else json.dumps(text), usage=usage)


def _parse_openrouter_line(record: dict[str, Any]) -> ParsedBatchLine:
    custom_id = str(record.get("custom_id") or "")
    if record.get("error"):
        return ParsedBatchLine(custom_id=custom_id, error=_error_text(record.get("error")))
    response = record.get("response")
    if isinstance(response, dict) and response.get("error"):
        return ParsedBatchLine(custom_id=custom_id, error=_error_text(response.get("error")))
    body: dict[str, Any] = {}
    if isinstance(response, dict) and "choices" in response:
        body = response
    elif isinstance(response, dict):
        status_code = response.get("status_code")
        nested = response.get("body")
        if isinstance(nested, dict):
            body = nested
        if status_code and int(status_code) >= 400:
            return ParsedBatchLine(
                custom_id=custom_id,
                error=_error_text(body.get("error") or body),
            )
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return ParsedBatchLine(custom_id=custom_id, error="missing completion content")
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else None
    return ParsedBatchLine(
        custom_id=custom_id,
        text=text if isinstance(text, str) else json.dumps(text),
        usage=usage,
    )


def _parse_anthropic_line(record: dict[str, Any]) -> ParsedBatchLine:
    custom_id = str(record.get("custom_id") or "")
    result = record.get("result") or {}
    result_type = str(result.get("type") or "")
    if result_type in {"error", "errored", "expired", "canceled", "cancelled"} or record.get("error"):
        return ParsedBatchLine(
            custom_id=custom_id,
            error=_error_text(result.get("error") or record.get("error") or result),
        )
    message = result.get("message") or {}
    content = message.get("content") or []
    text = ""
    if content and isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and isinstance(block.get("text"), str) and block.get("text"):
                text = block["text"]
                break
    if not text:
        return ParsedBatchLine(custom_id=custom_id, error="missing message content")
    usage = message.get("usage") if isinstance(message.get("usage"), dict) else None
    return ParsedBatchLine(custom_id=custom_id, text=text, usage=usage)


def _parse_gemini_line(record: dict[str, Any]) -> ParsedBatchLine:
    custom_id = str(record.get("key") or record.get("custom_id") or "")
    if record.get("error") or record.get("status") in {"FAILED", "ERROR"}:
        return ParsedBatchLine(
            custom_id=custom_id,
            error=_error_text(record.get("error") or record.get("status")),
        )
    response = record.get("response") or {}
    text = None
    try:
        parts = response["candidates"][0]["content"]["parts"]
        for part in parts:
            if isinstance(part, dict) and isinstance(part.get("text"), str) and part.get("text"):
                text = part["text"]
                break
    except (KeyError, IndexError, TypeError):
        text = None
    if not text:
        return ParsedBatchLine(custom_id=custom_id, error="missing candidate text")
    usage = response.get("usageMetadata")
    if not isinstance(usage, dict):
        usage = None
    return ParsedBatchLine(
        custom_id=custom_id,
        text=text if isinstance(text, str) else json.dumps(text),
        usage=usage,
    )


def _error_text(value: Any) -> str:
    if value is None:
        return "provider error"
    if isinstance(value, str):
        return value[:2000]
    try:
        return json.dumps(value)[:2000]
    except TypeError:
        return str(value)[:2000]


def next_poll_at(submitted_at: datetime, *, now: datetime | None = None) -> datetime | None:
    """Tiered poll time. None means the provider window buffer has passed (25h).

    Matches the batch stale-run grace in ``sweep_stale_evaluations`` so we poll
    the provider at least once near the end of the window before giving up.
    """
    current = now or datetime.now(timezone.utc)
    if submitted_at.tzinfo is None:
        submitted_at = submitted_at.replace(tzinfo=timezone.utc)
    age = current - submitted_at
    if age >= timedelta(hours=25):
        return None
    if age < timedelta(minutes=15):
        delay = timedelta(minutes=2)
    elif age < timedelta(hours=2):
        delay = timedelta(minutes=5)
    else:
        delay = timedelta(minutes=15)
    return current + delay


@dataclass
class BucketProgress:
    expected: int
    done: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_scores(cls, scores: dict | None) -> "BucketProgress":
        raw = {}
        if isinstance(scores, dict):
            raw = scores.get("_batch") or {}
        if not isinstance(raw, dict):
            raw = {}
        done = raw.get("done") if isinstance(raw.get("done"), dict) else {}
        try:
            expected = int(raw.get("expected") or 0)
        except (TypeError, ValueError):
            expected = 0
        return cls(expected=expected, done={str(k): str(v) for k, v in done.items()})

    def as_meta(self) -> dict[str, Any]:
        return {"expected": self.expected, "done": dict(self.done)}


def batch_meta_terminal(raw: dict | None) -> str | None:
    """Return ``completed`` or ``failed`` when every planned bucket has reported.

    ``planned`` is the list of buckets this row was sent for. If a previous
    save dropped that list, ``expected`` plus ``done`` is enough: that shape
    is only written after each reported bucket was stored.
    """
    if not isinstance(raw, dict):
        return None
    done_raw = raw.get("done") if isinstance(raw.get("done"), dict) else {}
    done = {str(key): str(value) for key, value in done_raw.items()}
    planned_raw = raw.get("planned")
    planned = {str(item) for item in planned_raw} if isinstance(planned_raw, list) else set()
    try:
        expected = int(raw.get("expected") or 0)
    except (TypeError, ValueError):
        expected = 0
    if planned:
        if not planned <= set(done):
            return None
        relevant = [done[key] for key in planned]
    elif expected > 0 and len(done) >= expected:
        relevant = list(done.values())
    else:
        return None
    if not relevant:
        return None
    if any(value != "ok" for value in relevant):
        return "failed"
    return "completed"


def fold_bucket_result(
    scores: dict | None,
    new_scores: dict | None,
    *,
    bucket_key_value: str,
    outcome: str,
    expected: int | None = None,
) -> tuple[dict, str | None]:
    """Merge one bucket into metric_scores.

    Returns ``(scores, terminal_status)``. ``terminal_status`` is set only
    when every expected bucket has reported. Repeating a bucket key is a no-op.
    """
    merged = dict(scores or {})
    raw_progress = merged.get("_batch") if isinstance(merged.get("_batch"), dict) else {}
    sealed = bool(raw_progress.get("sealed")) or expected is not None
    progress = BucketProgress.from_scores(merged)
    planned_raw = raw_progress.get("planned")
    planned_list = (
        [str(item) for item in planned_raw] if isinstance(planned_raw, list) else []
    )
    if expected is not None and expected > progress.expected:
        progress.expected = expected
    if bucket_key_value not in progress.done:
        progress.done[bucket_key_value] = outcome
        if outcome == "ok" and new_scores:
            for key, value in new_scores.items():
                if key == "_batch":
                    continue
                merged[key] = value
    if planned_list and set(planned_list) <= set(progress.done):
        sealed = True
    stored = progress.as_meta()
    if planned_list:
        stored["planned"] = planned_list
    if sealed:
        stored["sealed"] = True
    merged["_batch"] = stored
    terminal = batch_meta_terminal(stored)
    if terminal is None or not sealed:
        return merged, None
    merged.pop("_batch", None)
    return merged, terminal


def seal_batch_scores(scores: dict | None) -> dict:
    """Mark the planned bucket set complete so ingest can finish the row."""
    merged = dict(scores or {})
    progress = dict(merged.get("_batch") or {})
    progress["sealed"] = True
    merged["_batch"] = progress
    return merged


def batch_usage_snapshot(raw: dict[str, Any] | None):
    """Price provider usage without charging cached input twice.

    OpenAI ``prompt_tokens`` and Gemini ``promptTokenCount`` already include
    cached tokens. Anthropic ``input_tokens`` does not.
    """
    from app.services.usage.normalize import UsageSnapshot, normalize_llm_usage

    data = raw if isinstance(raw, dict) else {}
    snapshot = normalize_llm_usage(usage=data)
    prompt = snapshot.prompt_tokens
    if "prompt_tokens" in data or "promptTokenCount" in data:
        prompt = max(
            0,
            prompt - snapshot.cache_read_tokens - snapshot.cache_creation_tokens,
        )
    reasoning = snapshot.reasoning_tokens
    if not reasoning:
        try:
            reasoning = int(data.get("thoughtsTokenCount") or 0)
        except (TypeError, ValueError):
            reasoning = 0
    return UsageSnapshot(
        prompt_tokens=prompt,
        completion_tokens=snapshot.completion_tokens,
        cache_read_tokens=snapshot.cache_read_tokens,
        cache_creation_tokens=snapshot.cache_creation_tokens,
        reasoning_tokens=reasoning,
    )


def index_parsed_lines(lines: list[ParsedBatchLine]) -> dict[UUID, ParsedBatchLine]:
    """Last line for a row wins; callers still map by id, not file order."""
    indexed: dict[UUID, ParsedBatchLine] = {}
    for line in lines:
        if line.eval_row_id is None:
            continue
        indexed[line.eval_row_id] = line
    return indexed

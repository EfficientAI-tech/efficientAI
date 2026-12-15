"""Eval batch inference: LiteLLM async Batch API and OpenRouter Batch API.

Uses ``litellm.create_file`` / ``create_batch`` in-process (not ``batch_completion``).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

OPENROUTER_BATCH_BASE = "https://openrouter.ai/api/v1"
ANTHROPIC_BATCH_BASE = "https://api.anthropic.com/v1"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_UPLOAD_BASE = "https://generativelanguage.googleapis.com/upload/v1beta/files"
GEMINI_DOWNLOAD_BASE = "https://generativelanguage.googleapis.com/download/v1beta"
_ANTHROPIC_VERSION = "2023-06-01"

# App provider ids that submit through litellm.create_file / create_batch (OpenAI-shaped JSONL).
LITELLM_BATCH_APP_PROVIDERS = frozenset({"openai", "azure", "aws", "mistral", "xai"})
# Direct provider Batch APIs (not on LiteLLM's batch list).
NATIVE_BATCH_APP_PROVIDERS = frozenset({"anthropic", "google"})

_OPENROUTER_PROVIDER = "openrouter"


@dataclass
class ProviderBatchHandle:
    provider_batch_id: str
    input_file_id: str | None = None


@dataclass
class ProviderBatchStatus:
    state: str  # submitted | in_progress | completed | failed | expired | cancelled
    output_file_id: str | None = None
    error_file_id: str | None = None
    results_url: str | None = None
    error_message: str | None = None


@dataclass
class TransportResponse:
    status_code: int
    content: bytes
    headers: dict[str, str] | None = None

    def json(self) -> Any:
        if not self.content:
            return {}
        return json.loads(self.content.decode("utf-8"))


def is_litellm_batch_provider(provider: str) -> bool:
    return (provider or "").strip().lower() in LITELLM_BATCH_APP_PROVIDERS


def is_openrouter_batch_provider(provider: str) -> bool:
    return (provider or "").strip().lower() == _OPENROUTER_PROVIDER


def is_native_batch_provider(provider: str) -> bool:
    return (provider or "").strip().lower() in NATIVE_BATCH_APP_PROVIDERS


def litellm_custom_llm_provider(provider: str) -> str:
    """Map app provider id to litellm ``custom_llm_provider`` for batch APIs."""
    key = (provider or "").strip().lower()
    if key == "aws":
        return "bedrock"
    return key


def _read_jsonl_file(jsonl_path: str | None) -> bytes:
    if not jsonl_path:
        raise ValueError("jsonl or jsonl_path is required")
    with open(jsonl_path, "rb") as handle:
        return handle.read()


def _read_jsonl_payload(
    jsonl: bytes | None,
    jsonl_path: str | None,
) -> bytes:
    if jsonl is not None:
        return jsonl
    return _read_jsonl_file(jsonl_path)


def _iter_jsonl_dicts(
    jsonl: bytes | None,
    jsonl_path: str | None,
) -> list[dict[str, Any]]:
    payload = _read_jsonl_payload(jsonl, jsonl_path)
    records: list[dict[str, Any]] = []
    for raw_line in payload.decode("utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        records.append(json.loads(line))
    if not records:
        raise ValueError("batch input requires at least one JSONL line")
    return records


def _anthropic_headers(api_key: str) -> dict[str, str]:
    return {
        "x-api-key": api_key,
        "anthropic-version": _ANTHROPIC_VERSION,
        "content-type": "application/json",
    }


def _normalize_gemini_model_id(model: str) -> str:
    cleaned = (model or "").strip()
    if not cleaned:
        raise ValueError("model is required for Gemini batch")
    if cleaned.startswith("models/"):
        return cleaned
    return f"models/{cleaned}"


def _gemini_batch_resource_id(provider_batch_id: str) -> str:
    raw = (provider_batch_id or "").strip()
    if raw.startswith("batches/"):
        return raw
    return f"batches/{raw}"


def _map_anthropic_batch_status(processing_status: str) -> str:
    lowered = (processing_status or "").strip().lower()
    if lowered == "ended":
        return "completed"
    if lowered in {"canceling", "cancelled", "canceled"}:
        return "cancelled"
    if lowered in {"failed"}:
        return "failed"
    return "in_progress"


def _map_gemini_batch_status(raw: str) -> str:
    lowered = (raw or "").strip().lower()
    if "succeed" in lowered or lowered == "completed":
        return "completed"
    if "fail" in lowered or lowered == "error":
        return "failed"
    if "cancel" in lowered:
        return "cancelled"
    if "expire" in lowered:
        return "expired"
    if lowered in {"pending", "queued", "submitted"}:
        return "submitted"
    return "in_progress"


def _gemini_upload_jsonl(api_key: str, payload: bytes) -> str:
    mime_type = "application/jsonl"
    headers = {
        "X-Goog-Upload-Protocol": "resumable",
        "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(len(payload)),
        "X-Goog-Upload-Header-Content-Type": mime_type,
        "Content-Type": "application/json",
    }
    start = httpx.post(
        f"{GEMINI_UPLOAD_BASE}?key={api_key}",
        headers=headers,
        json={"file": {"display_name": "call-import-eval"}},
        timeout=120,
    )
    if start.status_code >= 400:
        raise RuntimeError(
            f"Gemini batch upload start failed ({start.status_code}): {start.text[:2000]}"
        )
    upload_url = start.headers.get("X-Goog-Upload-URL") or start.headers.get("x-goog-upload-url")
    if not upload_url:
        raise RuntimeError("Gemini batch upload missing resumable URL")
    upload = httpx.post(
        upload_url,
        headers={
            "Content-Length": str(len(payload)),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
        },
        content=payload,
        timeout=600,
    )
    if upload.status_code >= 400:
        raise RuntimeError(
            f"Gemini batch upload failed ({upload.status_code}): {upload.text[:2000]}"
        )
    body = upload.json()
    file_info = body.get("file") if isinstance(body.get("file"), dict) else body
    file_name = str(file_info.get("name") or "")
    if not file_name:
        raise RuntimeError("Gemini batch upload missing file name")
    return file_name


def _gemini_wait_file_active(api_key: str, file_name: str) -> None:
    resource = file_name if file_name.startswith("files/") else f"files/{file_name}"
    for _ in range(8):
        response = httpx.get(
            f"{GEMINI_API_BASE}/{resource}",
            params={"key": api_key},
            timeout=60,
        )
        if response.status_code >= 400:
            raise RuntimeError(
                f"Gemini file poll failed ({response.status_code}): {response.text[:1000]}"
            )
        state = str((response.json().get("state") or "")).upper()
        if state == "ACTIVE":
            return
        if state == "FAILED":
            raise RuntimeError("Gemini batch input file failed processing")
        time.sleep(2)
    raise RuntimeError("Gemini batch input file did not become ACTIVE in time")


def _submit_anthropic(
    *,
    api_key: str,
    jsonl: bytes | None = None,
    jsonl_path: str | None = None,
) -> ProviderBatchHandle:
    requests = _iter_jsonl_dicts(jsonl, jsonl_path)
    response = httpx.post(
        f"{ANTHROPIC_BATCH_BASE}/messages/batches",
        headers=_anthropic_headers(api_key),
        json={"requests": requests},
        timeout=300,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Anthropic batch create failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    data = response.json()
    batch_id = str(data.get("id") or "")
    if not batch_id:
        raise RuntimeError("Anthropic batch create returned no id")
    return ProviderBatchHandle(provider_batch_id=batch_id)


def _submit_google(
    *,
    api_key: str,
    model: str,
    jsonl: bytes | None = None,
    jsonl_path: str | None = None,
) -> ProviderBatchHandle:
    payload = _read_jsonl_payload(jsonl, jsonl_path)
    file_name = _gemini_upload_jsonl(api_key, payload)
    _gemini_wait_file_active(api_key, file_name)
    model_id = _normalize_gemini_model_id(model)
    response = httpx.post(
        f"{GEMINI_API_BASE}/{model_id}:batchGenerateContent",
        params={"key": api_key},
        json={
            "batch": {
                "displayName": "call-import-eval",
                "inputConfig": {"fileName": file_name},
            }
        },
        timeout=300,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Gemini batch create failed ({response.status_code}): {response.text[:2000]}"
        )
    body = response.json()
    batch_name = str(body.get("name") or body.get("batch", {}).get("name") or "")
    batch_id = batch_name.split("/")[-1] if batch_name else str(body.get("id") or "")
    if not batch_id:
        raise RuntimeError("Gemini batch create returned no batch id")
    return ProviderBatchHandle(
        provider_batch_id=batch_id,
        input_file_id=file_name,
    )


def _poll_anthropic(*, api_key: str, provider_batch_id: str) -> ProviderBatchStatus:
    response = httpx.get(
        f"{ANTHROPIC_BATCH_BASE}/messages/batches/{provider_batch_id}",
        headers=_anthropic_headers(api_key),
        timeout=120,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Anthropic batch poll failed ({response.status_code}): {response.text[:500]}"
        )
    body = response.json()
    processing = str(body.get("processing_status") or "")
    return ProviderBatchStatus(
        state=_map_anthropic_batch_status(processing),
        results_url=body.get("results_url"),
        error_message=_short_error(body.get("error")),
    )


def _poll_google(*, api_key: str, provider_batch_id: str) -> ProviderBatchStatus:
    resource = _gemini_batch_resource_id(provider_batch_id)
    response = httpx.get(
        f"{GEMINI_API_BASE}/{resource}",
        params={"key": api_key},
        timeout=120,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Gemini batch poll failed ({response.status_code}): {response.text[:500]}"
        )
    body = response.json()
    state_raw = str(body.get("state") or body.get("metadata", {}).get("state") or "")
    output_file = None
    dest = body.get("dest")
    if isinstance(dest, dict):
        output_file = dest.get("fileName") or dest.get("name")
    if not output_file:
        output = body.get("response")
        if isinstance(output, dict):
            nested_dest = output.get("dest")
            if isinstance(nested_dest, dict):
                output_file = nested_dest.get("fileName") or nested_dest.get("name")
    error = body.get("error")
    return ProviderBatchStatus(
        state=_map_gemini_batch_status(state_raw),
        output_file_id=output_file,
        error_message=_short_error(error),
    )


def _download_anthropic_results(api_key: str, results_url: str | None) -> bytes:
    if not results_url:
        return b""
    response = httpx.get(
        results_url,
        headers=_anthropic_headers(api_key),
        timeout=600,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Anthropic batch results failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    return response.content or b""


def _download_google_results(api_key: str, file_name: str | None) -> bytes:
    if not file_name:
        return b""
    resource = file_name if file_name.startswith("files/") else f"files/{file_name}"
    response = httpx.get(
        f"{GEMINI_DOWNLOAD_BASE}/{resource}:download",
        params={"key": api_key, "alt": "media"},
        timeout=600,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Gemini batch download failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    return response.content or b""


def _cancel_anthropic(*, api_key: str, provider_batch_id: str) -> None:
    response = httpx.post(
        f"{ANTHROPIC_BATCH_BASE}/messages/batches/{provider_batch_id}/cancel",
        headers=_anthropic_headers(api_key),
        timeout=120,
    )
    if response.status_code >= 400 and response.status_code != 404:
        raise RuntimeError(
            f"Anthropic batch cancel failed ({response.status_code}): "
            f"{response.text[:500]}"
        )


def _cancel_google(*, api_key: str, provider_batch_id: str) -> None:
    resource = _gemini_batch_resource_id(provider_batch_id)
    response = httpx.post(
        f"{GEMINI_API_BASE}/{resource}:cancel",
        params={"key": api_key},
        timeout=120,
    )
    if response.status_code >= 400 and response.status_code != 404:
        raise RuntimeError(
            f"Gemini batch cancel failed ({response.status_code}): {response.text[:500]}"
        )


def _litellm_kwargs(*, api_key: str, base_url: str | None) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"api_key": api_key}
    if base_url:
        kwargs["api_base"] = base_url.rstrip("/")
    return kwargs


def _batch_object_attr(value: Any, key: str, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def _file_content_bytes(content: Any) -> bytes:
    if content is None:
        return b""
    if isinstance(content, bytes):
        return content
    if isinstance(content, str):
        return content.encode("utf-8")
    raw = getattr(content, "content", None)
    if isinstance(raw, bytes):
        return raw
    text = getattr(content, "text", None)
    if isinstance(text, str):
        return text.encode("utf-8")
    read = getattr(content, "read", None)
    if callable(read):
        data = read()
        return data if isinstance(data, bytes) else b""
    return b""


def _submit_litellm(
    provider: str,
    *,
    api_key: str,
    jsonl: bytes | None,
    jsonl_path: str | None,
    base_url: str | None,
) -> ProviderBatchHandle:
    import litellm

    llm_provider = litellm_custom_llm_provider(provider)
    kwargs = _litellm_kwargs(api_key=api_key, base_url=base_url)
    if jsonl_path:
        file_handle = open(jsonl_path, "rb")
    else:
        file_handle = jsonl or b""
    try:
        file_obj = litellm.create_file(
            file=file_handle,
            purpose="batch",
            custom_llm_provider=llm_provider,
            **kwargs,
        )
    finally:
        if jsonl_path:
            file_handle.close()
    file_id = str(_batch_object_attr(file_obj, "id") or "")
    batch = litellm.create_batch(
        completion_window="24h",
        endpoint="/v1/chat/completions",
        input_file_id=file_id,
        custom_llm_provider=llm_provider,
        **kwargs,
    )
    return ProviderBatchHandle(
        provider_batch_id=str(_batch_object_attr(batch, "id") or ""),
        input_file_id=file_id or None,
    )


def _jsonl_lines_to_openrouter_requests(jsonl: bytes, model: str) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    for raw in jsonl.decode("utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        record = json.loads(line)
        body = dict(record.get("body") or {})
        body.setdefault("model", model)
        requests.append(
            {
                "custom_id": str(record.get("custom_id") or ""),
                "body": body,
            }
        )
    if not requests:
        raise ValueError("OpenRouter batch requires at least one request")
    return requests


def _submit_openrouter(
    *,
    api_key: str,
    model: str,
    jsonl: bytes | None = None,
    jsonl_path: str | None = None,
    openrouter_requests: list[dict[str, Any]] | None = None,
) -> ProviderBatchHandle:
    if openrouter_requests is not None:
        requests = openrouter_requests
    else:
        payload = jsonl if jsonl is not None else _read_jsonl_file(jsonl_path)
        requests = _jsonl_lines_to_openrouter_requests(payload, model)
    body = {
        "endpoint": "/v1/chat/completions",
        "model": model,
        "completion_window": "24h",
        "requests": requests,
    }
    response = httpx.post(
        f"{OPENROUTER_BATCH_BASE}/batches",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=body,
        timeout=300,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"OpenRouter batch create failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    data = response.json()
    batch_id = str(data.get("id") or data.get("batch_id") or "")
    return ProviderBatchHandle(provider_batch_id=batch_id)


def submit_batch(
    provider: str,
    *,
    api_key: str,
    model: str,
    jsonl: bytes | None = None,
    jsonl_path: str | None = None,
    base_url: str | None = None,
    openrouter_requests: list[dict[str, Any]] | None = None,
) -> ProviderBatchHandle:
    key = (provider or "").strip().lower()
    if key == _OPENROUTER_PROVIDER:
        return _submit_openrouter(
            api_key=api_key,
            model=model,
            jsonl=jsonl,
            jsonl_path=jsonl_path,
            openrouter_requests=openrouter_requests,
        )
    if is_litellm_batch_provider(key):
        return _submit_litellm(
            key,
            api_key=api_key,
            jsonl=jsonl,
            jsonl_path=jsonl_path,
            base_url=base_url,
        )
    if key == "anthropic":
        return _submit_anthropic(api_key=api_key, jsonl=jsonl, jsonl_path=jsonl_path)
    if key == "google":
        return _submit_google(
            api_key=api_key,
            model=model,
            jsonl=jsonl,
            jsonl_path=jsonl_path,
        )
    raise ValueError(f"Unsupported batch provider '{provider}'")


def _map_openai_batch_status(raw: str) -> str:
    if raw in {"validating", "in_progress", "finalizing"}:
        return "in_progress"
    if raw == "completed":
        return "completed"
    if raw == "expired":
        return "expired"
    if raw in {"failed"}:
        return "failed"
    if raw in {"cancelling", "cancelled", "canceled"}:
        return "cancelled"
    return "submitted"


def _map_openrouter_batch_status(raw: str) -> str:
    lowered = (raw or "").strip().lower()
    if lowered in {"validating", "queued", "submitted"}:
        return "submitted"
    if lowered in {"in_progress", "processing", "running", "finalizing"}:
        return "in_progress"
    if lowered in {"completed", "succeeded", "success"}:
        return "completed"
    if lowered == "expired":
        return "expired"
    if lowered in {"failed", "error"}:
        return "failed"
    if lowered in {"cancelled", "canceled", "cancelling", "canceling"}:
        return "cancelled"
    return "in_progress"


def _poll_litellm(
    provider: str,
    *,
    api_key: str,
    provider_batch_id: str,
    base_url: str | None,
) -> ProviderBatchStatus:
    import litellm

    llm_provider = litellm_custom_llm_provider(provider)
    batch = litellm.retrieve_batch(
        batch_id=provider_batch_id,
        custom_llm_provider=llm_provider,
        **_litellm_kwargs(api_key=api_key, base_url=base_url),
    )
    raw = str(_batch_object_attr(batch, "status") or "")
    return ProviderBatchStatus(
        state=_map_openai_batch_status(raw),
        output_file_id=_batch_object_attr(batch, "output_file_id"),
        error_file_id=_batch_object_attr(batch, "error_file_id"),
        error_message=_short_error(_batch_object_attr(batch, "errors")),
    )


def _poll_openrouter(*, api_key: str, provider_batch_id: str) -> ProviderBatchStatus:
    response = httpx.get(
        f"{OPENROUTER_BATCH_BASE}/batches/{provider_batch_id}",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=120,
    )
    if response.status_code >= 400:
        body = response.text[:500]
        raise RuntimeError(f"OpenRouter batch poll failed ({response.status_code}): {body}")
    body = response.json()
    raw = str(body.get("status") or "")
    return ProviderBatchStatus(
        state=_map_openrouter_batch_status(raw),
        results_url=f"{OPENROUTER_BATCH_BASE}/batches/{provider_batch_id}/results",
        error_message=_short_error(body.get("error") or body.get("errors")),
    )


def poll_batch(
    provider: str,
    *,
    api_key: str,
    provider_batch_id: str,
    base_url: str | None = None,
) -> ProviderBatchStatus:
    key = (provider or "").strip().lower()
    if key == _OPENROUTER_PROVIDER:
        return _poll_openrouter(api_key=api_key, provider_batch_id=provider_batch_id)
    if is_litellm_batch_provider(key):
        return _poll_litellm(
            key,
            api_key=api_key,
            provider_batch_id=provider_batch_id,
            base_url=base_url,
        )
    if key == "anthropic":
        return _poll_anthropic(api_key=api_key, provider_batch_id=provider_batch_id)
    if key == "google":
        return _poll_google(api_key=api_key, provider_batch_id=provider_batch_id)
    raise ValueError(f"Unsupported batch provider '{provider}'")


def _download_litellm_file(
    provider: str,
    *,
    api_key: str,
    file_id: str | None,
    base_url: str | None,
) -> bytes:
    if not file_id:
        return b""
    import litellm

    llm_provider = litellm_custom_llm_provider(provider)
    content = litellm.file_content(
        file_id=file_id,
        custom_llm_provider=llm_provider,
        **_litellm_kwargs(api_key=api_key, base_url=base_url),
    )
    return _file_content_bytes(content)


def _openrouter_results_jsonl(api_key: str, batch_id: str) -> bytes:
    response = httpx.get(
        f"{OPENROUTER_BATCH_BASE}/batches/{batch_id}/results",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=600,
    )
    if response.status_code == 409:
        return b""
    if response.status_code >= 400:
        raise RuntimeError(
            f"OpenRouter batch results failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    data = response.json()
    lines: list[bytes] = []
    items = data.get("data") if isinstance(data, dict) else None
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                lines.append((json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8"))
    elif isinstance(data.get("results"), list):
        for item in data["results"]:
            if isinstance(item, dict):
                lines.append((json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8"))
    if lines:
        return b"".join(lines)
    return response.content or b""


def download_batch_output(
    provider: str,
    *,
    api_key: str,
    status: ProviderBatchStatus,
    provider_batch_id: str | None = None,
    base_url: str | None = None,
) -> tuple[bytes, bytes]:
    """Return ``(output_jsonl, error_jsonl)``."""
    key = (provider or "").strip().lower()
    if key == _OPENROUTER_PROVIDER:
        batch_id = provider_batch_id or ""
        output = _openrouter_results_jsonl(api_key, batch_id)
        return output, b""
    if is_litellm_batch_provider(key):
        output = _download_litellm_file(
            key, api_key=api_key, file_id=status.output_file_id, base_url=base_url
        )
        error = _download_litellm_file(
            key, api_key=api_key, file_id=status.error_file_id, base_url=base_url
        )
        return output, error
    if key == "anthropic":
        output = _download_anthropic_results(api_key, status.results_url)
        return output, b""
    if key == "google":
        output = _download_google_results(api_key, status.output_file_id)
        return output, b""
    raise ValueError(f"Unsupported batch provider '{provider}'")


def _cancel_litellm(
    provider: str,
    *,
    api_key: str,
    provider_batch_id: str,
    base_url: str | None,
) -> None:
    import litellm

    llm_provider = litellm_custom_llm_provider(provider)
    litellm.cancel_batch(
        batch_id=provider_batch_id,
        custom_llm_provider=llm_provider,
        **_litellm_kwargs(api_key=api_key, base_url=base_url),
    )


def _cancel_openrouter(*, api_key: str, provider_batch_id: str) -> None:
    response = httpx.post(
        f"{OPENROUTER_BATCH_BASE}/batches/{provider_batch_id}/cancel",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=120,
    )
    if response.status_code >= 400 and response.status_code != 404:
        raise RuntimeError(
            f"OpenRouter batch cancel failed ({response.status_code}): "
            f"{response.text[:500]}"
        )


def cancel_batch(
    provider: str,
    *,
    api_key: str,
    provider_batch_id: str,
    base_url: str | None = None,
) -> None:
    if not provider_batch_id:
        return
    key = (provider or "").strip().lower()
    if key == _OPENROUTER_PROVIDER:
        _cancel_openrouter(api_key=api_key, provider_batch_id=provider_batch_id)
        return
    if is_litellm_batch_provider(key):
        _cancel_litellm(
            key,
            api_key=api_key,
            provider_batch_id=provider_batch_id,
            base_url=base_url,
        )
        return
    if key == "anthropic":
        _cancel_anthropic(api_key=api_key, provider_batch_id=provider_batch_id)
        return
    if key == "google":
        _cancel_google(api_key=api_key, provider_batch_id=provider_batch_id)
        return


def gemini_batch_refusal_message(message: str | None) -> str | None:
    """Permanent provider refusals (formerly Gemini-specific; kept for ingest UX)."""
    text = message or ""
    if "Gemini's Batch API is not available" in text:
        return text
    if "FAILED_PRECONDITION" in text or "Precondition check failed" in text:
        return (
            "The provider refused this batch job before scoring any row "
            "(billing or project precondition). Link a paid account or use OpenRouter. "
            "Live scoring with this key may still work."
        )
    return None


def _short_error(value: Any) -> str | None:
    if not value:
        return None
    if isinstance(value, str):
        return value[:2000]
    try:
        return json.dumps(value)[:2000]
    except TypeError:
        return str(value)[:2000]


def resolve_provider_api_key(
    db,
    *,
    organization_id,
    provider: str,
    credential_id: str | None,
) -> tuple[str, str | None]:
    """Return ``(api_key, endpoint_url)`` using the same credential lookup as live calls."""
    from uuid import UUID

    from app.models.enums import ModelProvider
    from app.services.ai.llm_gateway import resolve_litellm_api_key
    from app.services.ai.llm_service import llm_service

    provider_enum = ModelProvider((provider or "").strip().lower())
    cred = None
    if credential_id:
        cred = credential_id if isinstance(credential_id, UUID) else UUID(str(credential_id))
    ai_provider, ctx = llm_service._resolve_credential_context(
        provider_enum,
        db,
        organization_id,
        credential_id=cred,
    )
    endpoint = None
    if ai_provider is not None:
        api_key = resolve_litellm_api_key(
            organization_id,
            db,
            ai_provider,
            credential=ctx,
        )
        endpoint = getattr(ai_provider, "endpoint_url", None) or getattr(
            ai_provider, "api_base_url", None
        )
    else:
        api_key = llm_service._resolve_api_key(
            provider_enum,
            db,
            organization_id,
            credential_id=cred,
        )
    if not api_key:
        raise RuntimeError(
            f"Batch inference needs a direct {provider} API key. "
            "Gateway-managed credentials cannot submit provider batch jobs."
        )
    provider_key = (provider or "").strip().lower()
    if provider_key == _OPENROUTER_PROVIDER:
        return api_key, OPENROUTER_BATCH_BASE
    if is_litellm_batch_provider(provider_key):
        endpoint_url = (str(endpoint).strip() or None) if endpoint else None
        return api_key, endpoint_url
    if is_native_batch_provider(provider_key):
        return api_key, None
    return api_key, (str(endpoint).strip() or None) if endpoint else None
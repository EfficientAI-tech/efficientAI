"""Eval batch inference: LiteLLM async Batch API and OpenRouter Batch API.

Uses ``litellm.create_file`` / ``create_batch`` in-process (not ``batch_completion``).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlparse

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
# Providers routed through Bifrost / LiteLLM Proxy batch APIs when gateway-managed.
GATEWAY_BATCH_APP_PROVIDERS = frozenset(
    {"openai", "azure", "aws", "anthropic", "google"}
)

_BATCH_TRANSPORT = Literal["direct", "bifrost", "litellm_proxy"]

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


@dataclass(frozen=True)
class ProviderBatchCredentials:
    """Resolved API auth and transport for one batch job."""

    api_key: str
    base_url: str | None = None
    transport: _BATCH_TRANSPORT = "direct"
    bifrost_upstream: str | None = None
    gateway_headers: dict[str, str] | None = None
    gateway_model: str | None = None

    @property
    def uses_gateway(self) -> bool:
        return self.transport in ("bifrost", "litellm_proxy")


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


def is_gateway_batch_provider(provider: str) -> bool:
    return (provider or "").strip().lower() in GATEWAY_BATCH_APP_PROVIDERS


def batch_jsonl_provider(app_provider: str, creds: ProviderBatchCredentials) -> str:
    """JSONL on disk: OpenAI-shaped when submitting through the LLM gateway."""
    key = (app_provider or "").strip().lower()
    if creds.uses_gateway and key in GATEWAY_BATCH_APP_PROVIDERS and is_native_batch_provider(key):
        return "openai"
    return key


def bifrost_openai_batch_base(api_base: str) -> str:
    """Map chat ``api_base`` to Bifrost's ``/openai`` batch surface."""
    parsed = urlparse((api_base or "").strip().rstrip("/"))
    if not parsed.scheme or not parsed.netloc:
        raise ValueError("invalid gateway api_base for Bifrost batch")
    path = parsed.path or ""
    for suffix in ("/litellm", "/v1"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
    return f"{parsed.scheme}://{parsed.netloc}/openai"


def bifrost_upstream_provider(app_provider: str) -> str:
    key = (app_provider or "").strip().lower()
    if key == "google":
        return "gemini"
    if key == "aws":
        return "bedrock"
    return key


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


def _litellm_kwargs(
    *,
    api_key: str,
    base_url: str | None,
    extra_headers: dict[str, str] | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"api_key": api_key}
    if base_url:
        kwargs["api_base"] = base_url.rstrip("/")
    if extra_headers:
        kwargs["extra_headers"] = dict(extra_headers)
    if model:
        kwargs["model"] = model
    return kwargs


def _gateway_auth_from_config(config: Any) -> tuple[str, dict[str, str]]:
    from app.services.ai.llm_gateway import (
        LITELLM_GATEWAY_PLACEHOLDER_API_KEY,
        _format_gateway_auth_header_value,
    )

    headers = dict(config.extra_headers or {})
    if config.gateway_type == "litellm_proxy":
        api_key = (
            config.master_key or config.virtual_key or LITELLM_GATEWAY_PLACEHOLDER_API_KEY
        )
        if config.virtual_key and config.auth_header:
            headers[config.auth_header] = _format_gateway_auth_header_value(
                config.auth_header,
                config.virtual_key,
            )
        return str(api_key), headers
    api_key = config.virtual_key or LITELLM_GATEWAY_PLACEHOLDER_API_KEY
    if config.virtual_key:
        header_name = config.auth_header or "x-bf-vk"
        headers[header_name] = _format_gateway_auth_header_value(
            header_name,
            config.virtual_key,
        )
    return str(api_key), headers


def _http_headers(creds: ProviderBatchCredentials) -> dict[str, str]:
    merged: dict[str, str] = {"Authorization": f"Bearer {creds.api_key}"}
    if creds.gateway_headers:
        merged.update(creds.gateway_headers)
    return merged


def _bifrost_batch_extras(
    creds: ProviderBatchCredentials,
    *,
    model: str,
    for_query: bool = False,
) -> dict[str, str]:
    upstream = creds.bifrost_upstream or "openai"
    extras = {"provider": upstream}
    if upstream in {"gemini", "bedrock"}:
        extras["model"] = (creds.gateway_model or model).strip()
    if for_query:
        return extras
    return extras


def _openai_jsonl_to_bifrost_anthropic_requests(
    jsonl: bytes | None,
    jsonl_path: str | None,
) -> list[dict[str, Any]]:
    requests_out: list[dict[str, Any]] = []
    for record in _iter_jsonl_dicts(jsonl, jsonl_path):
        body = dict(record.get("body") or {})
        params: dict[str, Any] = {
            "model": body.get("model"),
            "max_tokens": body.get("max_tokens"),
            "messages": body.get("messages") or [],
        }
        if body.get("temperature") is not None:
            params["temperature"] = body["temperature"]
        if body.get("response_format"):
            params["output_config"] = {
                "format": body["response_format"],
            }
        requests_out.append(
            {
                "custom_id": str(record.get("custom_id") or ""),
                "params": params,
            }
        )
    return requests_out


def _submit_bifrost(
    app_provider: str,
    *,
    creds: ProviderBatchCredentials,
    model: str,
    jsonl: bytes | None = None,
    jsonl_path: str | None = None,
) -> ProviderBatchHandle:
    base = (creds.base_url or "").rstrip("/")
    headers = _http_headers(creds)
    upstream = creds.bifrost_upstream or bifrost_upstream_provider(app_provider)

    if upstream == "anthropic":
        requests = _openai_jsonl_to_bifrost_anthropic_requests(jsonl, jsonl_path)
        payload: dict[str, Any] = {
            "endpoint": "/v1/chat/completions",
            "completion_window": "24h",
            "provider": "anthropic",
            "requests": requests,
        }
        response = httpx.post(
            f"{base}/v1/batches",
            headers=headers,
            json=payload,
            timeout=300,
        )
    else:
        payload_bytes = _read_jsonl_payload(jsonl, jsonl_path)
        upload = httpx.post(
            f"{base}/v1/files",
            headers=headers,
            files={
                "file": ("batch_input.jsonl", payload_bytes, "application/jsonl"),
            },
            data={"purpose": "batch"},
            params={"provider": upstream},
            timeout=300,
        )
        if upload.status_code >= 400:
            raise RuntimeError(
                f"Bifrost batch file upload failed ({upload.status_code}): "
                f"{upload.text[:2000]}"
            )
        file_id = str((upload.json() or {}).get("id") or "")
        if not file_id:
            raise RuntimeError("Bifrost batch file upload returned no id")
        body: dict[str, Any] = {
            "input_file_id": file_id,
            "endpoint": "/v1/chat/completions",
            "completion_window": "24h",
            "provider": upstream,
        }
        if upstream in {"gemini", "bedrock"}:
            body["model"] = (creds.gateway_model or model).strip()
        response = httpx.post(
            f"{base}/v1/batches",
            headers=headers,
            json=body,
            timeout=300,
        )
        if response.status_code < 400:
            return ProviderBatchHandle(
                provider_batch_id=str((response.json() or {}).get("id") or ""),
                input_file_id=file_id,
            )
        raise RuntimeError(
            f"Bifrost batch create failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )

    if response.status_code >= 400:
        raise RuntimeError(
            f"Bifrost batch create failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    data = response.json()
    batch_id = str(data.get("id") or "")
    if not batch_id:
        raise RuntimeError("Bifrost batch create returned no id")
    return ProviderBatchHandle(provider_batch_id=batch_id)


def _poll_bifrost(
    *,
    creds: ProviderBatchCredentials,
    provider_batch_id: str,
    model: str,
) -> ProviderBatchStatus:
    base = (creds.base_url or "").rstrip("/")
    headers = _http_headers(creds)
    params = _bifrost_batch_extras(creds, model=model, for_query=True)
    response = httpx.get(
        f"{base}/v1/batches/{provider_batch_id}",
        headers=headers,
        params=params,
        timeout=120,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Bifrost batch poll failed ({response.status_code}): {response.text[:500]}"
        )
    body = response.json()
    raw = str(body.get("status") or body.get("processing_status") or "")
    state = _map_openai_batch_status(raw.lower())
    if body.get("processing_status") == "ended":
        state = "completed"
    results_url = body.get("results_url")
    return ProviderBatchStatus(
        state=state,
        output_file_id=body.get("output_file_id"),
        error_file_id=body.get("error_file_id"),
        results_url=str(results_url) if results_url else None,
        error_message=_short_error(body.get("error") or body.get("errors")),
    )


def _download_bifrost_file(
    creds: ProviderBatchCredentials,
    file_id: str | None,
    *,
    model: str,
) -> bytes:
    if not file_id:
        return b""
    base = (creds.base_url or "").rstrip("/")
    headers = _http_headers(creds)
    params = _bifrost_batch_extras(creds, model=model, for_query=True)
    response = httpx.get(
        f"{base}/v1/files/{file_id}/content",
        headers=headers,
        params=params,
        timeout=600,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Bifrost batch file download failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    return response.content or b""


def _download_bifrost_results(
    creds: ProviderBatchCredentials,
    results_url: str,
) -> bytes:
    response = httpx.get(
        results_url,
        headers=_http_headers(creds),
        timeout=600,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Bifrost batch results failed ({response.status_code}): "
            f"{response.text[:2000]}"
        )
    return response.content or b""


def _cancel_bifrost(
    *,
    creds: ProviderBatchCredentials,
    provider_batch_id: str,
    model: str,
) -> None:
    base = (creds.base_url or "").rstrip("/")
    headers = _http_headers(creds)
    params = _bifrost_batch_extras(creds, model=model, for_query=True)
    response = httpx.post(
        f"{base}/v1/batches/{provider_batch_id}/cancel",
        headers=headers,
        params=params,
        timeout=120,
    )
    if response.status_code >= 400 and response.status_code not in {404, 409}:
        raise RuntimeError(
            f"Bifrost batch cancel failed ({response.status_code}): "
            f"{response.text[:500]}"
        )


def _submit_litellm_gateway(
    app_provider: str,
    *,
    creds: ProviderBatchCredentials,
    model: str,
    jsonl: bytes | None,
    jsonl_path: str | None,
) -> ProviderBatchHandle:
    import litellm

    routing_model = (creds.gateway_model or model).strip()
    kwargs = _litellm_kwargs(
        api_key=creds.api_key,
        base_url=creds.base_url,
        extra_headers=creds.gateway_headers,
        model=routing_model,
    )
    if jsonl_path:
        file_handle = open(jsonl_path, "rb")
    else:
        file_handle = jsonl or b""
    try:
        file_obj = litellm.create_file(
            file=file_handle,
            purpose="batch",
            custom_llm_provider="litellm_proxy",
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
        custom_llm_provider="litellm_proxy",
        **kwargs,
    )
    return ProviderBatchHandle(
        provider_batch_id=str(_batch_object_attr(batch, "id") or ""),
        input_file_id=file_id or None,
    )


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
    creds: ProviderBatchCredentials,
    model: str,
    jsonl: bytes | None = None,
    jsonl_path: str | None = None,
    openrouter_requests: list[dict[str, Any]] | None = None,
) -> ProviderBatchHandle:
    key = (provider or "").strip().lower()
    if creds.transport == "bifrost":
        return _submit_bifrost(
            key,
            creds=creds,
            model=model,
            jsonl=jsonl,
            jsonl_path=jsonl_path,
        )
    if creds.transport == "litellm_proxy":
        return _submit_litellm_gateway(
            key,
            creds=creds,
            model=model,
            jsonl=jsonl,
            jsonl_path=jsonl_path,
        )
    if key == _OPENROUTER_PROVIDER:
        return _submit_openrouter(
            api_key=creds.api_key,
            model=model,
            jsonl=jsonl,
            jsonl_path=jsonl_path,
            openrouter_requests=openrouter_requests,
        )
    if is_litellm_batch_provider(key):
        return _submit_litellm(
            key,
            api_key=creds.api_key,
            jsonl=jsonl,
            jsonl_path=jsonl_path,
            base_url=creds.base_url,
        )
    if key == "anthropic":
        return _submit_anthropic(api_key=creds.api_key, jsonl=jsonl, jsonl_path=jsonl_path)
    if key == "google":
        return _submit_google(
            api_key=creds.api_key,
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
    extra_headers: dict[str, str] | None = None,
    model: str | None = None,
    custom_llm_provider: str | None = None,
) -> ProviderBatchStatus:
    import litellm

    llm_provider = custom_llm_provider or litellm_custom_llm_provider(provider)
    batch = litellm.retrieve_batch(
        batch_id=provider_batch_id,
        custom_llm_provider=llm_provider,
        **_litellm_kwargs(
            api_key=api_key,
            base_url=base_url,
            extra_headers=extra_headers,
            model=model,
        ),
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
    creds: ProviderBatchCredentials,
    provider_batch_id: str,
    model: str = "",
) -> ProviderBatchStatus:
    key = (provider or "").strip().lower()
    if creds.transport == "bifrost":
        return _poll_bifrost(
            creds=creds,
            provider_batch_id=provider_batch_id,
            model=model,
        )
    if creds.transport == "litellm_proxy":
        return _poll_litellm(
            key,
            api_key=creds.api_key,
            provider_batch_id=provider_batch_id,
            base_url=creds.base_url,
            extra_headers=creds.gateway_headers,
            model=creds.gateway_model or model or None,
            custom_llm_provider="litellm_proxy",
        )
    if key == _OPENROUTER_PROVIDER:
        return _poll_openrouter(api_key=creds.api_key, provider_batch_id=provider_batch_id)
    if is_litellm_batch_provider(key):
        return _poll_litellm(
            key,
            api_key=creds.api_key,
            provider_batch_id=provider_batch_id,
            base_url=creds.base_url,
        )
    if key == "anthropic":
        return _poll_anthropic(api_key=creds.api_key, provider_batch_id=provider_batch_id)
    if key == "google":
        return _poll_google(api_key=creds.api_key, provider_batch_id=provider_batch_id)
    raise ValueError(f"Unsupported batch provider '{provider}'")


def _download_litellm_file(
    provider: str,
    *,
    api_key: str,
    file_id: str | None,
    base_url: str | None,
    custom_llm_provider: str | None = None,
    extra_headers: dict[str, str] | None = None,
    model: str | None = None,
) -> bytes:
    if not file_id:
        return b""
    import litellm

    llm_provider = custom_llm_provider or litellm_custom_llm_provider(provider)
    content = litellm.file_content(
        file_id=file_id,
        custom_llm_provider=llm_provider,
        **_litellm_kwargs(
            api_key=api_key,
            base_url=base_url,
            extra_headers=extra_headers,
            model=model,
        ),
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
    creds: ProviderBatchCredentials,
    status: ProviderBatchStatus,
    provider_batch_id: str | None = None,
    model: str = "",
) -> tuple[bytes, bytes]:
    """Return ``(output_jsonl, error_jsonl)``."""
    key = (provider or "").strip().lower()
    if creds.transport == "bifrost":
        if status.results_url:
            output = _download_bifrost_results(creds, status.results_url)
        else:
            output = _download_bifrost_file(
                creds, status.output_file_id, model=model
            )
        error = _download_bifrost_file(creds, status.error_file_id, model=model)
        return output, error
    if creds.transport == "litellm_proxy":
        proxy_provider = "litellm_proxy"
        output = _download_litellm_file(
            key,
            api_key=creds.api_key,
            file_id=status.output_file_id,
            base_url=creds.base_url,
            custom_llm_provider=proxy_provider,
            extra_headers=creds.gateway_headers,
            model=creds.gateway_model or model or None,
        )
        error = _download_litellm_file(
            key,
            api_key=creds.api_key,
            file_id=status.error_file_id,
            base_url=creds.base_url,
            custom_llm_provider=proxy_provider,
            extra_headers=creds.gateway_headers,
            model=creds.gateway_model or model or None,
        )
        return output, error
    if key == _OPENROUTER_PROVIDER:
        batch_id = provider_batch_id or ""
        output = _openrouter_results_jsonl(creds.api_key, batch_id)
        return output, b""
    if is_litellm_batch_provider(key):
        output = _download_litellm_file(
            key, api_key=creds.api_key, file_id=status.output_file_id, base_url=creds.base_url
        )
        error = _download_litellm_file(
            key, api_key=creds.api_key, file_id=status.error_file_id, base_url=creds.base_url
        )
        return output, error
    if key == "anthropic":
        output = _download_anthropic_results(creds.api_key, status.results_url)
        return output, b""
    if key == "google":
        output = _download_google_results(creds.api_key, status.output_file_id)
        return output, b""
    raise ValueError(f"Unsupported batch provider '{provider}'")


def _cancel_litellm(
    provider: str,
    *,
    api_key: str,
    provider_batch_id: str,
    base_url: str | None,
    custom_llm_provider: str | None = None,
    extra_headers: dict[str, str] | None = None,
    model: str | None = None,
) -> None:
    import litellm

    llm_provider = custom_llm_provider or litellm_custom_llm_provider(provider)
    litellm.cancel_batch(
        batch_id=provider_batch_id,
        custom_llm_provider=llm_provider,
        **_litellm_kwargs(
            api_key=api_key,
            base_url=base_url,
            extra_headers=extra_headers,
            model=model,
        ),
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
    creds: ProviderBatchCredentials,
    provider_batch_id: str,
    model: str = "",
) -> None:
    if not provider_batch_id:
        return
    key = (provider or "").strip().lower()
    if creds.transport == "bifrost":
        _cancel_bifrost(creds=creds, provider_batch_id=provider_batch_id, model=model)
        return
    if creds.transport == "litellm_proxy":
        _cancel_litellm(
            key,
            api_key=creds.api_key,
            provider_batch_id=provider_batch_id,
            base_url=creds.base_url,
            custom_llm_provider="litellm_proxy",
            extra_headers=creds.gateway_headers,
            model=creds.gateway_model or model or None,
        )
        return
    if key == _OPENROUTER_PROVIDER:
        _cancel_openrouter(api_key=creds.api_key, provider_batch_id=provider_batch_id)
        return
    if is_litellm_batch_provider(key):
        _cancel_litellm(
            key,
            api_key=creds.api_key,
            provider_batch_id=provider_batch_id,
            base_url=creds.base_url,
        )
        return
    if key == "anthropic":
        _cancel_anthropic(api_key=creds.api_key, provider_batch_id=provider_batch_id)
        return
    if key == "google":
        _cancel_google(api_key=creds.api_key, provider_batch_id=provider_batch_id)
        return


def submit_failure_is_permanent(message: str | None) -> bool:
    """True when retrying the same batch will not succeed.

    Balance, auth, and billing errors are rejected before the provider
    accepts the file. A later poll must close the run instead of leaving
    rows parked in ``preparing``.
    """
    text = (message or "").lower()
    if not text:
        return False
    needles = (
        "available balance",
        "cannot cover this batch",
        "add credits",
        "incorrect api key",
        "invalid api key",
        "api key not valid",
        "unauthorized",
        "failed_precondition",
        "precondition check failed",
        "billing",
        "insufficient_quota",
        "error code: 400",
        "error code: 401",
        "error code: 402",
        "error code: 403",
    )
    return any(needle in text for needle in needles)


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
    """Return ``(api_key, endpoint_url)`` — legacy tuple view of batch credentials."""
    creds = resolve_batch_credentials(
        db,
        organization_id=organization_id,
        provider=provider,
        credential_id=credential_id,
    )
    return creds.api_key, creds.base_url


def resolve_batch_credentials(
    db,
    *,
    organization_id,
    provider: str,
    credential_id: str | None,
) -> ProviderBatchCredentials:
    """Return batch transport credentials using the same routing rules as live LLM calls."""
    from uuid import UUID

    from app.models.enums import ModelProvider
    from app.services.ai.llm_gateway import (
        GATEWAY_MANAGED_KEY_SENTINEL,
        resolve_effective_routing,
        resolve_litellm_api_key,
    )
    from app.services.ai.llm_service import canonical_litellm_model_id, llm_service

    provider_key = (provider or "").strip().lower()
    provider_enum = ModelProvider(provider_key)
    cred = None
    if credential_id:
        cred = credential_id if isinstance(credential_id, UUID) else UUID(str(credential_id))
    ai_provider, ctx = llm_service._resolve_credential_context(
        provider_enum,
        db,
        organization_id,
        credential_id=cred,
    )

    config, effective = resolve_effective_routing(organization_id, db, ctx)
    gateway_model = None
    if (
        effective in ("bifrost", "litellm_proxy")
        and ctx is not None
        and ctx.gateway_model
    ):
        gateway_model = canonical_litellm_model_id(ctx.gateway_model)
    if (
        effective in ("bifrost", "litellm_proxy")
        and provider_key in GATEWAY_BATCH_APP_PROVIDERS
    ):
        if config is None:
            raise RuntimeError(
                "Batch inference through the LLM gateway requires gateway settings "
                f"(org {organization_id}, provider {provider_key})."
            )
        api_key, headers = _gateway_auth_from_config(config)
        transport: _BATCH_TRANSPORT = effective
        if transport == "bifrost":
            return ProviderBatchCredentials(
                api_key=api_key,
                base_url=bifrost_openai_batch_base(config.api_base),
                transport="bifrost",
                bifrost_upstream=bifrost_upstream_provider(provider_key),
                gateway_headers=headers or None,
                gateway_model=gateway_model,
            )
        return ProviderBatchCredentials(
            api_key=api_key,
            base_url=config.api_base.rstrip("/"),
            transport="litellm_proxy",
            gateway_headers=headers or None,
            gateway_model=gateway_model,
        )

    endpoint = None
    raw_key: str | None = None
    if ai_provider is not None:
        raw_key = resolve_litellm_api_key(
            organization_id,
            db,
            ai_provider,
            credential=ctx,
        )
        endpoint = getattr(ai_provider, "endpoint_url", None) or getattr(
            ai_provider, "api_base_url", None
        )
    else:
        raw_key = llm_service._resolve_api_key(
            provider_enum,
            db,
            organization_id,
            credential_id=cred,
        )

    if not raw_key and effective in ("bifrost", "litellm_proxy"):
        raise RuntimeError(
            f"Batch inference for {provider_key} is not available through the LLM gateway. "
            "Use OpenAI, Azure, AWS Bedrock, Anthropic, or Google with gateway routing, "
            "or add a direct API key."
        )
    if raw_key == GATEWAY_MANAGED_KEY_SENTINEL or not raw_key:
        raise RuntimeError(
            f"Batch inference needs a direct {provider_key} API key or LLM gateway routing "
            "for a gateway-supported provider."
        )

    if provider_key == _OPENROUTER_PROVIDER:
        return ProviderBatchCredentials(api_key=raw_key, base_url=OPENROUTER_BATCH_BASE)
    if is_litellm_batch_provider(provider_key):
        endpoint_url = (str(endpoint).strip() or None) if endpoint else None
        return ProviderBatchCredentials(api_key=raw_key, base_url=endpoint_url)
    if is_native_batch_provider(provider_key):
        return ProviderBatchCredentials(api_key=raw_key, base_url=None)
    endpoint_url = (str(endpoint).strip() or None) if endpoint else None
    return ProviderBatchCredentials(api_key=raw_key, base_url=endpoint_url)
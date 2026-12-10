"""Provider Batch API client for OpenAI, Anthropic, and Gemini.

``litellm.batch_completion`` is a fan-out of live calls and is not used here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

import httpx

OPENAI_BASE = "https://api.openai.com/v1"
ANTHROPIC_BASE = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"
GEMINI_BASE = "https://generativelanguage.googleapis.com"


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


class BatchTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        data: dict | None = None,
        files: dict | None = None,
        json_body: dict | None = None,
        timeout: float = 120,
    ) -> "TransportResponse": ...


@dataclass
class TransportResponse:
    status_code: int
    content: bytes
    headers: dict[str, str] | None = None

    def json(self) -> Any:
        if not self.content:
            return {}
        return json.loads(self.content.decode("utf-8"))


class HttpxTransport:
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        data: dict | None = None,
        files: dict | None = None,
        json_body: dict | None = None,
        timeout: float = 120,
    ) -> TransportResponse:
        response = httpx.request(
            method,
            url,
            headers=headers,
            content=content,
            data=data,
            files=files,
            json=json_body,
            timeout=timeout,
        )
        return TransportResponse(
            status_code=response.status_code,
            content=response.content,
            headers={str(key).lower(): value for key, value in response.headers.items()},
        )


def _raise_for_status(response: TransportResponse, action: str) -> Any:
    if response.status_code >= 400:
        body = response.content[:500].decode("utf-8", errors="replace")
        raise RuntimeError(f"{action} failed ({response.status_code}): {body}")
    if not response.content:
        return {}
    return response.json()


def submit_batch(
    provider: str,
    *,
    api_key: str,
    model: str,
    jsonl: bytes | None = None,
    jsonl_path: str | None = None,
    transport: BatchTransport | None = None,
    base_url: str | None = None,
) -> ProviderBatchHandle:
    client = transport or HttpxTransport()
    key = (provider or "").strip().lower()
    if key == "openai":
        return _submit_openai(client, api_key, jsonl, base_url, jsonl_path=jsonl_path)
    if key == "anthropic":
        payload = jsonl if jsonl is not None else _read_jsonl_file(jsonl_path)
        return _submit_anthropic(client, api_key, payload, base_url)
    if key == "google":
        payload = jsonl if jsonl is not None else _read_jsonl_file(jsonl_path)
        return _submit_gemini(client, api_key, model, payload, base_url, jsonl_path=jsonl_path)
    raise ValueError(f"Unsupported batch provider '{provider}'")


def poll_batch(
    provider: str,
    *,
    api_key: str,
    provider_batch_id: str,
    transport: BatchTransport | None = None,
    base_url: str | None = None,
) -> ProviderBatchStatus:
    client = transport or HttpxTransport()
    key = (provider or "").strip().lower()
    if key == "openai":
        return _poll_openai(client, api_key, provider_batch_id, base_url)
    if key == "anthropic":
        return _poll_anthropic(client, api_key, provider_batch_id, base_url)
    if key == "google":
        return _poll_gemini(client, api_key, provider_batch_id, base_url)
    raise ValueError(f"Unsupported batch provider '{provider}'")


def download_batch_output(
    provider: str,
    *,
    api_key: str,
    status: ProviderBatchStatus,
    transport: BatchTransport | None = None,
    base_url: str | None = None,
) -> tuple[bytes, bytes]:
    """Return ``(output_jsonl, error_jsonl)``."""
    client = transport or HttpxTransport()
    key = (provider or "").strip().lower()
    if key == "openai":
        output = _download_openai_file(client, api_key, status.output_file_id, base_url)
        error = _download_openai_file(client, api_key, status.error_file_id, base_url)
        return output, error
    if key == "anthropic":
        output = _download_url(client, api_key, status.results_url, anthropic=True)
        return output, b""
    if key == "google":
        output = _download_gemini_output(client, api_key, status, base_url)
        return output, b""
    raise ValueError(f"Unsupported batch provider '{provider}'")


def cancel_batch(
    provider: str,
    *,
    api_key: str,
    provider_batch_id: str,
    transport: BatchTransport | None = None,
    base_url: str | None = None,
) -> None:
    if not provider_batch_id:
        return
    client = transport or HttpxTransport()
    key = (provider or "").strip().lower()
    if key == "openai":
        root = (base_url or OPENAI_BASE).rstrip("/")
        response = client.request(
            "POST",
            f"{root}/batches/{provider_batch_id}/cancel",
            headers={"Authorization": f"Bearer {api_key}"},
        )
    elif key == "anthropic":
        root = (base_url or ANTHROPIC_BASE).rstrip("/")
        response = client.request(
            "POST",
            f"{root}/messages/batches/{provider_batch_id}/cancel",
            headers=_anthropic_headers(api_key),
        )
    elif key == "google":
        root = (base_url or GEMINI_BASE).rstrip("/")
        name = provider_batch_id
        if not name.startswith("batches/") and not name.startswith("operations/"):
            name = f"batches/{name}"
        response = client.request(
            "POST",
            f"{root}/v1beta/{name}:cancel?key={api_key}",
        )
    else:
        return
    _raise_for_status(response, "Batch cancel")


def _gemini_file_resource_name(value: str | None) -> str:
    """Return ``files/{id}``. Batch create rejects a URI or snake_case field."""
    name = (value or "").strip()
    if name.startswith(("http://", "https://")):
        path = name.split("?", 1)[0]
        marker = path.find("files/")
        if marker >= 0:
            name = path[marker:]
    name = name.lstrip("/")
    if name and not name.startswith("files/"):
        name = f"files/{name}"
    return name


def _wait_for_gemini_file(client: BatchTransport, root: str, api_key: str, file_name: str | None) -> None:
    """Gemini rejects a batch whose input file is not ACTIVE yet."""
    import time

    if not file_name:
        raise RuntimeError("Gemini file upload did not return a file name")
    last_state = ""
    for _attempt in range(5):
        response = client.request("GET", f"{root}/v1beta/{file_name}?key={api_key}")
        body = _raise_for_status(response, "Gemini file status")
        last_state = str(body.get("state") or "").upper()
        if last_state == "ACTIVE":
            return
        if "FAIL" in last_state:
            raise RuntimeError(f"Gemini file upload failed ({last_state})")
        time.sleep(1)
    raise RuntimeError(
        f"Gemini file upload did not become ACTIVE (state={last_state or 'unknown'})"
    )


def gemini_batch_refusal_message(message: str | None) -> str | None:
    """Explain a permanent Gemini refusal. The same response comes back for every body.

    Google returns ``FAILED_PRECONDITION`` before it reads the JSONL when the
    API key's project is not on a paid billing account. Retrying the same key
    cannot succeed.
    """
    text = message or ""
    if "Gemini's Batch API is not available" in text:
        return text
    if "FAILED_PRECONDITION" in text or "Precondition check failed" in text:
        return (
            "Gemini's Batch API is not available for this API key. "
            "Google refused the job before scoring any row. "
            "Link the Google AI project to a paid billing account, then start a new run. "
            "Live scoring with this key still works."
        )
    return None


def gemini_model_id(model: str) -> str:
    cleaned = (model or "").strip()
    if cleaned.lower().startswith("gemini/"):
        cleaned = cleaned.split("/", 1)[1]
    return cleaned or "gemini-2.5-flash"


def _read_jsonl_file(jsonl_path: str | None) -> bytes:
    if not jsonl_path:
        raise ValueError("jsonl or jsonl_path is required")
    with open(jsonl_path, "rb") as handle:
        return handle.read()


def _submit_openai(
    client: BatchTransport,
    api_key: str,
    jsonl: bytes | None,
    base_url: str | None,
    *,
    jsonl_path: str | None = None,
) -> ProviderBatchHandle:
    root = (base_url or OPENAI_BASE).rstrip("/")
    if jsonl_path:
        with open(jsonl_path, "rb") as handle:
            uploaded = client.request(
                "POST",
                f"{root}/files",
                headers={"Authorization": f"Bearer {api_key}"},
                data={"purpose": "batch"},
                files={"file": ("batch.jsonl", handle, "application/jsonl")},
            )
    else:
        uploaded = client.request(
            "POST",
            f"{root}/files",
            headers={"Authorization": f"Bearer {api_key}"},
            data={"purpose": "batch"},
            files={"file": ("batch.jsonl", jsonl or b"", "application/jsonl")},
        )
    body = _raise_for_status(uploaded, "OpenAI file upload")
    file_id = body.get("id")
    created = client.request(
        "POST",
        f"{root}/batches",
        headers={"Authorization": f"Bearer {api_key}"},
        json_body={
            "input_file_id": file_id,
            "endpoint": "/v1/chat/completions",
            "completion_window": "24h",
        },
    )
    batch = _raise_for_status(created, "OpenAI batch create")
    return ProviderBatchHandle(provider_batch_id=str(batch.get("id") or ""), input_file_id=file_id)


def _poll_openai(client: BatchTransport, api_key: str, batch_id: str, base_url: str | None) -> ProviderBatchStatus:
    root = (base_url or OPENAI_BASE).rstrip("/")
    response = client.request(
        "GET",
        f"{root}/batches/{batch_id}",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    body = _raise_for_status(response, "OpenAI batch poll")
    raw = str(body.get("status") or "")
    return ProviderBatchStatus(
        state=_map_openai_status(raw),
        output_file_id=body.get("output_file_id"),
        error_file_id=body.get("error_file_id"),
        error_message=_short_error(body.get("errors")),
    )


def _map_openai_status(raw: str) -> str:
    if raw in {"validating", "in_progress", "finalizing"}:
        return "in_progress"
    if raw == "completed":
        return "completed"
    if raw == "expired":
        return "expired"
    if raw in {"failed"}:
        return "failed"
    if raw in {"cancelling", "cancelled"}:
        return "cancelled"
    return "submitted"


def _download_openai_file(client: BatchTransport, api_key: str, file_id: str | None, base_url: str | None) -> bytes:
    if not file_id:
        return b""
    root = (base_url or OPENAI_BASE).rstrip("/")
    response = client.request(
        "GET",
        f"{root}/files/{file_id}/content",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    if response.status_code >= 400:
        body = response.content[:500].decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenAI file download failed ({response.status_code}): {body}")
    return response.content or b""


def _anthropic_headers(api_key: str) -> dict[str, str]:
    return {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
    }


def _submit_anthropic(client: BatchTransport, api_key: str, jsonl: bytes, base_url: str | None) -> ProviderBatchHandle:
    root = (base_url or ANTHROPIC_BASE).rstrip("/")
    requests = [json.loads(line) for line in jsonl.decode("utf-8").splitlines() if line.strip()]
    response = client.request(
        "POST",
        f"{root}/messages/batches",
        headers=_anthropic_headers(api_key),
        json_body={"requests": requests},
    )
    body = _raise_for_status(response, "Anthropic batch create")
    return ProviderBatchHandle(provider_batch_id=str(body.get("id") or ""))


def _poll_anthropic(client: BatchTransport, api_key: str, batch_id: str, base_url: str | None) -> ProviderBatchStatus:
    root = (base_url or ANTHROPIC_BASE).rstrip("/")
    response = client.request(
        "GET",
        f"{root}/messages/batches/{batch_id}",
        headers=_anthropic_headers(api_key),
    )
    body = _raise_for_status(response, "Anthropic batch poll")
    raw = str(body.get("processing_status") or "")
    state = "in_progress"
    if raw == "ended":
        state = "completed"
    elif raw in {"canceling", "canceled"}:
        state = "cancelled"
    return ProviderBatchStatus(
        state=state,
        results_url=body.get("results_url"),
    )


def _download_url(client: BatchTransport, api_key: str, url: str | None, *, anthropic: bool) -> bytes:
    if not url:
        return b""
    headers = _anthropic_headers(api_key) if anthropic else {"Authorization": f"Bearer {api_key}"}
    response = client.request("GET", url, headers=headers)
    if response.status_code >= 400:
        body = response.content[:500].decode("utf-8", errors="replace")
        raise RuntimeError(f"Batch result download failed ({response.status_code}): {body}")
    return response.content or b""


def _submit_gemini(
    client: BatchTransport,
    api_key: str,
    model: str,
    jsonl: bytes,
    base_url: str | None,
    *,
    jsonl_path: str | None = None,
) -> ProviderBatchHandle:
    root = (base_url or GEMINI_BASE).rstrip("/")
    model_id = gemini_model_id(model)
    if jsonl_path and not jsonl:
        jsonl = _read_jsonl_file(jsonl_path)
    started = client.request(
        "POST",
        f"{root}/upload/v1beta/files",
        headers={
            "x-goog-api-key": api_key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(jsonl)),
            "X-Goog-Upload-Header-Content-Type": "application/jsonl",
            "Content-Type": "application/json",
        },
        json_body={
            "file": {
                "displayName": "eval-batch.jsonl",
                "mimeType": "application/jsonl",
            }
        },
    )
    _raise_for_status(started, "Gemini file start")
    upload_url = (started.headers or {}).get("x-goog-upload-url")
    if not upload_url:
        raise RuntimeError("Gemini file upload did not return an upload URL")
    uploaded = client.request(
        "POST",
        upload_url,
        headers={
            "Content-Length": str(len(jsonl)),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
        },
        content=jsonl,
    )
    body = _raise_for_status(uploaded, "Gemini file upload")
    file_name = _gemini_file_resource_name(
        ((body.get("file") or {}).get("name")) or body.get("name")
    )
    _wait_for_gemini_file(client, root, api_key, file_name)
    created = client.request(
        "POST",
        f"{root}/v1beta/models/{model_id}:batchGenerateContent?key={api_key}",
        json_body={
            "batch": {
                "displayName": "call-import-eval",
                "inputConfig": {"fileName": file_name},
            }
        },
    )
    batch = _raise_for_status(created, "Gemini batch create")
    batch_name = ((batch.get("name")) or (batch.get("metadata") or {}).get("name") or "")
    return ProviderBatchHandle(provider_batch_id=str(batch_name), input_file_id=file_name)


def _poll_gemini(client: BatchTransport, api_key: str, batch_id: str, base_url: str | None) -> ProviderBatchStatus:
    root = (base_url or GEMINI_BASE).rstrip("/")
    name = batch_id.lstrip("/")
    response = client.request("GET", f"{root}/v1beta/{name}?key={api_key}")
    body = _raise_for_status(response, "Gemini batch poll")
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
    raw = str(
        metadata.get("state")
        or body.get("state")
        or metadata.get("batchStats", {}).get("state")
        or ""
    )
    dest = metadata.get("output") or body.get("dest") or {}
    file_name = None
    if isinstance(dest, dict):
        file_name = dest.get("file_name") or dest.get("fileName") or (dest.get("responsesFile") or None)
    return ProviderBatchStatus(
        state=_map_gemini_status(raw, done=bool(body.get("done"))),
        output_file_id=file_name,
        error_message=_short_error(body.get("error")),
    )


def _map_gemini_status(raw: str, *, done: bool) -> str:
    upper = (raw or "").upper()
    if "EXPIRE" in upper:
        return "expired"
    if "CANCEL" in upper:
        return "cancelled"
    if "FAIL" in upper:
        return "failed"
    if "SUCCEED" in upper:
        return "completed"
    if done and not upper:
        return "completed"
    if upper or not done:
        return "in_progress"
    return "submitted"


def _download_gemini_output(
    client: BatchTransport,
    api_key: str,
    status: ProviderBatchStatus,
    base_url: str | None,
) -> bytes:
    if not status.output_file_id:
        return b""
    root = (base_url or GEMINI_BASE).rstrip("/")
    name = status.output_file_id
    if name.startswith(("http://", "https://")):
        url = name
    else:
        url = f"{root}/download/v1beta/{name}:download?alt=media&key={api_key}"
    response = client.request("GET", url)
    if response.status_code >= 400:
        body = response.content[:500].decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini batch download failed ({response.status_code}): {body}")
    return response.content or b""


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
    organization_id: UUID,
    provider: str,
    credential_id: str | UUID | None,
) -> tuple[str, str | None]:
    """Return ``(api_key, endpoint_url)`` using the same credential lookup as live calls."""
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
    if provider_key in {"openai", "anthropic", "google"}:
        return api_key, None
    return api_key, (str(endpoint).strip() or None) if endpoint else None

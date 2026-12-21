"""HTTP client for Langfuse public read APIs."""

from __future__ import annotations

import base64
import json
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import httpx
from loguru import logger

from app.services.langfuse.constants import (
    ALL_FIELDS,
    DEFAULT_HOST,
    V1_PAGE_LIMIT,
    V2_PAGE_LIMIT,
)


class LangfuseClientError(Exception):
    """Raised when a Langfuse API call fails."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class LangfuseRateLimitError(LangfuseClientError):
    """Raised on HTTP 429 so the importer can checkpoint and retry."""

    def __init__(self, retry_after: float):
        super().__init__(f"Langfuse rate limited; retry after {retry_after:.0f}s", 429)
        self.retry_after = retry_after


def normalize_host(raw: Optional[str]) -> str:
    host = (raw or DEFAULT_HOST).strip().rstrip("/")
    if not host.startswith("http://") and not host.startswith("https://"):
        host = f"https://{host}"
    return host


class LangfuseClient:
    """Thin Langfuse public API client with v2/v1 observation fallback."""

    def __init__(
        self,
        *,
        secret_key: str,
        project_id: str,
        host: Optional[str] = None,
        public_key: Optional[str] = None,
        timeout: float = 60.0,
    ):
        if not secret_key:
            raise LangfuseClientError("Langfuse secret key is required")
        if not project_id:
            raise LangfuseClientError("Langfuse project id is required")
        self.secret_key = secret_key
        self.public_key = public_key
        self.project_id = project_id
        self.host = normalize_host(host)
        self.timeout = timeout
        self.observations_api = "v2"

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.secret_key}",
            "langfuse-project-id": self.project_id,
            "Accept": "application/json",
        }
        return headers

    def _basic_headers(self) -> Dict[str, str]:
        if not self.public_key:
            return self._headers()
        token = base64.b64encode(
            f"{self.public_key}:{self.secret_key}".encode("utf-8")
        ).decode("ascii")
        return {
            "Authorization": f"Basic {token}",
            "Accept": "application/json",
        }

    def _url(self, path: str) -> str:
        return urljoin(f"{self.host}/", path.lstrip("/"))

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
    ) -> httpx.Response:
        headers = self._headers()
        try:
            response = httpx.request(
                method,
                self._url(path),
                headers=headers,
                params=params,
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise LangfuseClientError(f"Langfuse request failed: {exc}") from exc

        if response.status_code == 401 and self.public_key:
            try:
                response = httpx.request(
                    method,
                    self._url(path),
                    headers=self._basic_headers(),
                    params=params,
                    timeout=self.timeout,
                )
            except httpx.HTTPError as exc:
                raise LangfuseClientError(f"Langfuse request failed: {exc}") from exc

        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            try:
                wait = float(retry_after) if retry_after else 5.0
            except ValueError:
                wait = 5.0
            raise LangfuseRateLimitError(max(1.0, wait))

        if response.status_code >= 400:
            detail = response.text[:400]
            raise LangfuseClientError(
                f"Langfuse {path} returned {response.status_code}: {detail}",
                response.status_code,
            )
        return response

    def get_projects(self) -> List[Dict[str, Any]]:
        payload = self._request("GET", "/api/public/projects").json()
        data = payload.get("data") if isinstance(payload, dict) else payload
        return list(data or [])

    def test_connection(self) -> Dict[str, Any]:
        projects = self.get_projects()
        match = next(
            (row for row in projects if str(row.get("id")) == self.project_id),
            projects[0] if projects else None,
        )
        if match is None:
            raise LangfuseClientError("Langfuse credentials worked but no project was returned")
        return match

    def probe_observations_api(self) -> str:
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            self._request(
                "GET",
                "/api/public/v2/observations",
                params={
                    "fromStartTime": "2020-01-01T00:00:00Z",
                    "toStartTime": now,
                    "limit": 1,
                    "fields": "core,basic",
                },
            )
            self.observations_api = "v2"
        except LangfuseClientError as exc:
            if exc.status_code != 404:
                raise
            self.observations_api = "v1"
        return self.observations_api

    def query_metrics_v2(self, query: Dict[str, Any]) -> List[Dict[str, Any]]:
        payload = self._request(
            "GET",
            "/api/public/v2/metrics",
            params={"query": json.dumps(query, separators=(",", ":"))},
        ).json()
        return list(payload.get("data") or [])

    def list_observations(
        self,
        *,
        from_start: str,
        to_start: str,
        cursor: Optional[str] = None,
        page: int = 1,
        limit: Optional[int] = None,
        fields: str = ALL_FIELDS,
        trace_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if self.observations_api == "v1":
            return self._list_observations_v1(
                from_start=from_start,
                to_start=to_start,
                page=page,
                limit=limit or V1_PAGE_LIMIT,
                trace_id=trace_id,
            )
        params: Dict[str, Any] = {
            "fromStartTime": from_start,
            "toStartTime": to_start,
            "limit": min(limit or V2_PAGE_LIMIT, V2_PAGE_LIMIT),
            "fields": fields,
        }
        if cursor:
            params["cursor"] = cursor
        if trace_id:
            params["traceId"] = trace_id
        payload = self._request(
            "GET", "/api/public/v2/observations", params=params
        ).json()
        meta = payload.get("meta") or {}
        return {
            "data": list(payload.get("data") or []),
            "cursor": meta.get("cursor"),
            "api": "v2",
        }

    def _list_observations_v1(
        self,
        *,
        from_start: str,
        to_start: str,
        page: int,
        limit: int,
        trace_id: Optional[str],
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "page": page,
            "limit": min(limit, V1_PAGE_LIMIT),
            "fromStartTime": from_start,
            "toStartTime": to_start,
        }
        if trace_id:
            params["traceId"] = trace_id
        payload = self._request(
            "GET", "/api/public/observations", params=params
        ).json()
        rows = list(payload.get("data") or [])
        meta = payload.get("meta") or {}
        total_pages = int(meta.get("totalPages") or 0)
        next_cursor = str(page + 1) if total_pages and page < total_pages else None
        if not total_pages and len(rows) >= min(limit, V1_PAGE_LIMIT):
            next_cursor = str(page + 1)
        return {"data": rows, "cursor": next_cursor, "api": "v1", "page": page}

    def sleep_for_rate_limit(self, retry_after: float) -> None:
        logger.info("Langfuse rate limited; sleeping {:.1f}s", retry_after)
        time.sleep(retry_after)

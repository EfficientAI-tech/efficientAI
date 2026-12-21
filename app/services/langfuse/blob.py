"""Ingest Langfuse blob-export manifests from object storage."""

from __future__ import annotations

import csv
import gzip
import io
import json
from typing import Any, Dict, Iterable, List, Optional

import boto3
from loguru import logger

from app.services.storage.blob_storage_service import blob_storage_service


def _decode_bytes(payload: bytes, key: str) -> bytes:
    if key.endswith(".gz"):
        return gzip.decompress(payload)
    return payload


def _export_name(key: str) -> str:
    return key[:-3] if key.endswith(".gz") else key


def parse_export_rows(payload: bytes, key: str) -> List[Dict[str, Any]]:
    raw = _decode_bytes(payload, key)
    name = _export_name(key)
    if name.endswith(".jsonl"):
        rows = []
        for line in raw.decode("utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        return rows
    if name.endswith(".json"):
        parsed = json.loads(raw.decode("utf-8"))
        if isinstance(parsed, list):
            return [row for row in parsed if isinstance(row, dict)]
        if isinstance(parsed, dict) and isinstance(parsed.get("data"), list):
            return [row for row in parsed["data"] if isinstance(row, dict)]
        return []
    if name.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8")))
        return [dict(row) for row in reader]
    if name.endswith(".parquet"):
        try:
            import pyarrow.parquet as pq
        except ImportError as exc:
            raise ValueError(
                "This Langfuse export is Parquet. Install pyarrow, or re-export as JSONL, JSON, or CSV."
            ) from exc
        table = pq.read_table(io.BytesIO(raw))
        return [dict(row) for row in table.to_pylist()]
    raise ValueError(
        f"Unsupported Langfuse export format for {key}. Use Parquet, JSONL, JSON, or CSV."
    )


class BlobExportReader:
    """Read Langfuse export manifests from our blob store or an external S3 bucket."""

    def __init__(
        self,
        *,
        prefix: str,
        bucket: Optional[str] = None,
        region: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        endpoint_url: Optional[str] = None,
    ):
        self.prefix = (prefix or "").strip().strip("/")
        self.bucket = bucket
        self._s3 = None
        if bucket:
            self._s3 = boto3.client(
                "s3",
                region_name=region or None,
                aws_access_key_id=access_key or None,
                aws_secret_access_key=secret_key or None,
                endpoint_url=endpoint_url or None,
            )

    def _join(self, *parts: str) -> str:
        return "/".join(part.strip("/") for part in parts if part and part.strip("/"))

    def _list_keys(self, full_prefix: str) -> List[str]:
        if self._s3 and self.bucket:
            keys: List[str] = []
            token = None
            while True:
                kwargs: Dict[str, Any] = {"Bucket": self.bucket, "Prefix": full_prefix}
                if token:
                    kwargs["ContinuationToken"] = token
                response = self._s3.list_objects_v2(**kwargs)
                for item in response.get("Contents") or []:
                    keys.append(item["Key"])
                if not response.get("IsTruncated"):
                    break
                token = response.get("NextContinuationToken")
            return keys
        listed = blob_storage_service.list_objects_with_prefix(full_prefix, max_keys=5000)
        keys = []
        for item in listed:
            if isinstance(item, tuple):
                keys.append(str(item[0]))
            elif isinstance(item, dict):
                keys.append(str(item.get("key") or item.get("Key") or ""))
            else:
                keys.append(str(item))
        return [key for key in keys if key]

    def _read_key(self, key: str) -> bytes:
        if self._s3 and self.bucket:
            response = self._s3.get_object(Bucket=self.bucket, Key=key)
            return response["Body"].read()
        return blob_storage_service.download_file_by_key(key)

    def manifest_prefixes(self, project_id: Optional[str] = None) -> List[str]:
        """Langfuse writes `{prefix}{project-id}/manifests/`. Also accept `{prefix}/manifests/`."""
        bases: List[str] = []
        if self.prefix:
            bases.append(self.prefix)
            if project_id and not self.prefix.endswith(project_id):
                bases.append(self._join(self.prefix, project_id))
        else:
            bases.append("")
            if project_id:
                bases.append(project_id)
        seen = set()
        prefixes = []
        for base in bases:
            path = self._join(base, "manifests") + "/"
            if path not in seen:
                seen.add(path)
                prefixes.append(path)
        return prefixes

    def list_manifests(self, project_id: Optional[str] = None) -> List[str]:
        keys: List[str] = []
        seen = set()
        for prefix in self.manifest_prefixes(project_id):
            for key in self._list_keys(prefix):
                if key.endswith(".json") and key not in seen:
                    seen.add(key)
                    keys.append(key)
        return sorted(keys)

    def load_manifest(self, key: str) -> Dict[str, Any]:
        return json.loads(self._read_key(key).decode("utf-8"))

    def iter_observation_rows(self, manifest: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
        files = manifest.get("files") or []
        for item in files:
            key = item.get("key") if isinstance(item, dict) else None
            table = str((item or {}).get("table") or "")
            if not key:
                continue
            if table and "observation" not in table.lower():
                continue
            try:
                rows = parse_export_rows(self._read_key(key), key)
            except Exception as exc:
                logger.warning("Failed to read Langfuse export {}: {}", key, exc)
                raise
            for row in rows:
                yield row

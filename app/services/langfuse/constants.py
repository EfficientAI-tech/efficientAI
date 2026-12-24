"""Shared Langfuse import constants."""

from uuid import UUID

LANGFUSE_SOURCE = "langfuse"
LANGFUSE_PLATFORM = "langfuse"
TRACE_UUID_NAMESPACE = UUID("6f2d3c1a-8b47-4e91-9c0a-2f7d5b8e1a44")

CLOUD_HOSTS = {
    "eu": "https://cloud.langfuse.com",
    "us": "https://us.cloud.langfuse.com",
    "jp": "https://jp.cloud.langfuse.com",
    "hipaa": "https://hipaa.cloud.langfuse.com",
}

DEFAULT_HOST = CLOUD_HOSTS["eu"]
V2_PAGE_LIMIT = 1000
V1_PAGE_LIMIT = 100
SAMPLE_PAGE_LIMIT = 20
BLOB_EXPORT_THRESHOLD = 10_000_000
IO_INLINE_LIMIT_BYTES = 256 * 1024
CLICKHOUSE_FLUSH_ROWS = 2000
CLICKHOUSE_FLUSH_ROWS_IO = 250
CLICKHOUSE_MEMORY_RETRY_MESSAGE = "ClickHouse is busy, retrying import"
LANGFUSE_IMPORT_GLOBAL_INFLIGHT_DEFAULT = 2


def clickhouse_flush_rows(*, include_io: bool) -> int:
    return CLICKHOUSE_FLUSH_ROWS_IO if include_io else CLICKHOUSE_FLUSH_ROWS

CORE_FIELDS = "core,basic,time,model,usage,metrics,trace_context"
IO_FIELDS = "io,metadata,prompt"
ALL_FIELDS = f"{CORE_FIELDS},{IO_FIELDS}"

PLAN_REQUESTS_PER_MINUTE = {
    "hobby": 30,
    "core": 100,
    "pro": 1000,
    "enterprise": 1000,
    "self_hosted": 1000,
}

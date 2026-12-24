"""Retryable Langfuse import errors."""

from __future__ import annotations

from app.services.langfuse.constants import CLICKHOUSE_MEMORY_RETRY_MESSAGE


class ClickHouseMemoryLimitError(Exception):
    """Raised when ClickHouse rejects a write because it is out of memory."""

    retry_after = 20

    def __init__(self, message: str = CLICKHOUSE_MEMORY_RETRY_MESSAGE):
        super().__init__(message)


def is_clickhouse_memory_limit(exc: BaseException) -> bool:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        code = getattr(current, "code", None)
        if code == 241 or str(code) == "241":
            return True
        text = str(current)
        if "MEMORY_LIMIT_EXCEEDED" in text or "Code: 241" in text or "code: 241" in text:
            return True
        current = current.__cause__ or current.__context__
    return False

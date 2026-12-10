"""USD/INR display FX rate (Frankfurter v2 with an ECB fallback, cached in Redis)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
import redis
from loguru import logger

from app.config import settings

_REDIS_KEY = "usage:fx:USD_INR"
_FRANKFURTER_URL = "https://api.frankfurter.dev/v2/rate/USD/INR"
# Second host for the ECB reference rate, only asked when Frankfurter gives no usable rate.
_ECB_FALLBACK_URL = "https://allratestoday.com/api/compat/frankfurter/latest?base=USD&symbols=INR"
_LIVE_SOURCES = frozenset({"frankfurter", "ecb-fallback"})
_DEFAULT_RATE = 95.0
_CACHE_TTL_SECONDS = 25 * 3600
_redis: redis.Redis | None = None


def _client() -> redis.Redis:
    global _redis
    if _redis is None:
        _redis = redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis


def _cache_payload(rate: float, as_of: datetime, source: str) -> dict[str, Any]:
    return {
        "base": "USD",
        "quote": "INR",
        "rate": rate,
        "as_of": as_of.astimezone(timezone.utc).isoformat(),
        "source": source,
    }


def _read_cached() -> Optional[dict[str, Any]]:
    try:
        raw = _client().get(_REDIS_KEY)
        if not raw:
            return None
        payload = json.loads(raw)
        if payload.get("source") not in _LIVE_SOURCES:
            return None
        if not isinstance(payload.get("rate"), (int, float)):
            return None
        return payload
    except (redis.RedisError, json.JSONDecodeError) as exc:
        logger.warning("USD/INR FX cache read failed: {}", exc)
        return None


def _write_cached(payload: dict[str, Any]) -> None:
    try:
        _client().set(_REDIS_KEY, json.dumps(payload), ex=_CACHE_TTL_SECONDS)
    except redis.RedisError as exc:
        logger.warning("USD/INR FX cache write failed: {}", exc)


def _parse_frankfurter_payload(data: Any) -> tuple[float, datetime]:
    if not isinstance(data, dict):
        raise ValueError(f"Frankfurter response is not an object: {type(data).__name__}")

    base = data.get("base")
    quote = data.get("quote")
    if base != "USD" or quote != "INR":
        raise ValueError(f"Unexpected Frankfurter pair: {base}/{quote}")

    rate_raw = data.get("rate")
    if not isinstance(rate_raw, (int, float)):
        raise ValueError(f"Frankfurter rate missing or invalid: {rate_raw!r}")

    rate = float(rate_raw)
    if rate <= 0:
        raise ValueError(f"Frankfurter rate must be positive: {rate}")

    date_raw = data.get("date")
    if not isinstance(date_raw, str) or not date_raw.strip():
        raise ValueError(f"Frankfurter date missing or invalid: {date_raw!r}")

    as_of = datetime.fromisoformat(date_raw).replace(tzinfo=timezone.utc)
    return rate, as_of


def _parse_ecb_fallback_payload(data: Any) -> tuple[float, datetime]:
    """Map the ``{base, date, rates: {INR: x}}`` shape onto the Frankfurter v2 parser."""
    if not isinstance(data, dict) or not isinstance(data.get("rates"), dict):
        raise ValueError("ECB fallback response has no rates object")
    return _parse_frankfurter_payload(
        {
            "base": data.get("base"),
            "quote": "INR",
            "rate": data["rates"].get("INR"),
            "date": data.get("date"),
        }
    )


def _fallback_payload(reason: str, *, response_body: Any = None) -> dict[str, Any]:
    logger.error(
        "USD/INR FX using hardcoded fallback rate {:.2f} — INR costs may be wrong. reason={} response={}",
        _DEFAULT_RATE,
        reason,
        response_body,
    )
    return _cache_payload(_DEFAULT_RATE, datetime.now(timezone.utc), "default")


def get_usd_inr_rate() -> dict[str, Any]:
    cached = _read_cached()
    if cached is not None:
        return cached
    return refresh_usd_inr_rate()


def _fetch_json(url: str) -> Any:
    with httpx.Client(timeout=15.0) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.json()


def refresh_usd_inr_rate() -> dict[str, Any]:
    reasons: list[str] = []
    data: Any = None
    for source, url, parse in (
        ("frankfurter", _FRANKFURTER_URL, _parse_frankfurter_payload),
        ("ecb-fallback", _ECB_FALLBACK_URL, _parse_ecb_fallback_payload),
    ):
        data = None
        try:
            data = _fetch_json(url)
            rate, as_of = parse(data)
        except Exception as exc:
            reasons.append(f"{source} failed: {exc}")
            logger.warning("USD/INR FX source {} failed: {}", source, exc)
            continue

        payload = _cache_payload(rate, as_of, source)
        _write_cached(payload)
        logger.info(
            "USD/INR FX refreshed from {}: rate={} as_of={}",
            source,
            rate,
            as_of.date().isoformat(),
        )
        return payload

    return _fallback_payload("; ".join(reasons), response_body=data)

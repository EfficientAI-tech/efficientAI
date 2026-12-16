from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services.usage import fx_rates


def test_parse_frankfurter_payload():
    rate, as_of = fx_rates._parse_frankfurter_payload(
        {"date": "2026-08-15", "base": "USD", "quote": "INR", "rate": 95.41}
    )
    assert rate == 95.41
    assert as_of == datetime(2026, 8, 15, tzinfo=timezone.utc)


def test_refresh_caches_live_rate():
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {
        "date": "2026-08-15",
        "base": "USD",
        "quote": "INR",
        "rate": 95.41,
    }

    with patch("httpx.Client") as client_cls:
        client_cls.return_value.__enter__.return_value.get.return_value = response
        with patch.object(fx_rates, "_write_cached") as write_cached:
            payload = fx_rates.refresh_usd_inr_rate()

    assert payload["rate"] == 95.41
    assert payload["source"] == "frankfurter"
    write_cached.assert_called_once()


def _bad_body_response():
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {"date": "2026-08-15", "base": "USD", "quote": "INR"}
    return response


@pytest.mark.parametrize(
    "frankfurter_result",
    [httpx.ConnectError("network down"), _bad_body_response()],
    ids=["unreachable", "bad-body"],
)
def test_refresh_uses_ecb_fallback_when_frankfurter_fails(frankfurter_result):
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {
        "amount": 1,
        "base": "USD",
        "date": "2026-08-14",
        "rates": {"INR": 95.32},
    }

    with patch("httpx.Client") as client_cls:
        get = client_cls.return_value.__enter__.return_value.get
        get.side_effect = [frankfurter_result, response]
        with patch.object(fx_rates, "_write_cached") as write_cached:
            payload = fx_rates.refresh_usd_inr_rate()

    assert [call.args[0] for call in get.call_args_list] == [
        fx_rates._FRANKFURTER_URL,
        fx_rates._ECB_FALLBACK_URL,
    ]
    assert payload["rate"] == 95.32
    assert payload["source"] == "ecb-fallback"
    assert payload["as_of"].startswith("2026-08-14")
    write_cached.assert_called_once_with(payload)


def test_read_cached_accepts_ecb_fallback_source():
    with patch.object(fx_rates, "_client") as redis_client:
        redis_client.return_value.get.return_value = (
            '{"rate": 95.32, "source": "ecb-fallback", "as_of": "2026-08-14T00:00:00+00:00"}'
        )
        cached = fx_rates._read_cached()

    assert cached is not None
    assert cached["rate"] == 95.32


def test_refresh_does_not_cache_fallback_on_http_error():
    with patch("httpx.Client") as client_cls:
        client_cls.return_value.__enter__.return_value.get.side_effect = httpx.ConnectError(
            "network down"
        )
        with patch.object(fx_rates, "_write_cached") as write_cached:
            payload = fx_rates.refresh_usd_inr_rate()

    assert payload["rate"] == fx_rates._DEFAULT_RATE
    assert payload["source"] == "default"
    write_cached.assert_not_called()


def test_refresh_does_not_cache_fallback_on_bad_payload():
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {"date": "2026-08-15", "base": "USD", "quote": "INR"}

    with patch("httpx.Client") as client_cls:
        client_cls.return_value.__enter__.return_value.get.return_value = response
        with patch.object(fx_rates, "_write_cached") as write_cached:
            payload = fx_rates.refresh_usd_inr_rate()

    assert payload["source"] == "default"
    write_cached.assert_not_called()


def test_read_cached_ignores_default_source():
    with patch.object(fx_rates, "_client") as redis_client:
        redis_client.return_value.get.return_value = (
            '{"rate": 83.0, "source": "default", "as_of": "2026-08-15T00:00:00+00:00"}'
        )
        assert fx_rates._read_cached() is None

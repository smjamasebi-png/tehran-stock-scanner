"""Regression tests for the exact-insCode market metadata cache."""
import json
from datetime import datetime, timedelta, timezone

from data.market3_metadata import _load_verified_cache


def _record(code, cached_at):
    return {
        "cached_at_utc": cached_at.isoformat(),
        "metadata": {
            "insCode": code,
            "cgrValCot": "F3",
            "cgrValCotTitle": None,
            "flowTitle": None,
            "flow": None,
        },
    }


def test_market_metadata_cache_rejects_future_timestamp(tmp_path):
    now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    path = tmp_path / "market3_metadata_cache.json"
    payload = {
        "schema_version": 1,
        "records": {
            "12345": _record("12345", now + timedelta(minutes=1)),
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")

    valid, expired, raw_count = _load_verified_cache(path, 14, now)

    assert valid == {}
    assert expired == 0
    assert raw_count == 1


def test_market_metadata_cache_accepts_only_fresh_exact_identity_records(tmp_path):
    now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    path = tmp_path / "market3_metadata_cache.json"
    payload = {
        "schema_version": 1,
        "records": {
            "12345": _record("12345", now - timedelta(days=2)),
            "99999": _record("12345", now - timedelta(days=1)),
            "77777": _record("77777", now - timedelta(days=15)),
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")

    valid, expired, raw_count = _load_verified_cache(path, 14, now)

    assert set(valid) == {"12345"}
    assert expired == 1
    assert raw_count == 3
    assert valid["12345"]["metadata"]["insCode"] == "12345"

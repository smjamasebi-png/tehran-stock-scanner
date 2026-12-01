import json

import pandas as pd
import pytest

import live_market_monitor as monitor


def test_load_candidates_deduplicates_and_limits(tmp_path):
    path = tmp_path / "scan_summary.json"
    path.write_text(json.dumps({
        "candidates": [
            {"symbol": "الف", "ins_code": "1"},
            {"symbol": "الف تکراری", "ins_code": "1"},
            {"symbol": "ب", "ins_code": "2"},
            {"symbol": "ج", "ins_code": "3"},
        ]
    }), encoding="utf-8")

    result = monitor.load_candidates(path, 2)

    assert [item["ins_code"] for item in result] == ["1", "2"]


def test_load_candidates_fails_closed_without_instrument_codes(tmp_path):
    path = tmp_path / "scan_summary.json"
    path.write_text(json.dumps({"candidates": [{"symbol": "بدون کد"}]}), encoding="utf-8")

    with pytest.raises(RuntimeError, match="No candidates"):
        monitor.load_candidates(path, 20)


def test_poll_once_saves_timestamped_live_snapshot_and_event(tmp_path, monkeypatch):
    candidates = [{
        "symbol": "ختراک",
        "ins_code": "123",
        "date": 20261201,
        "close": 100.0,
        "score": 82.0,
        "trade_plan": {
            "pullback_entry_status": "available",
            "pullback_entry_low": 98.0,
            "pullback_entry_high": 102.0,
            "breakout_trigger": 110.0,
        },
    }]
    market = pd.DataFrame([{
        "ins_code": "123",
        "last": 101.0,
        "close": 100.5,
        "open_price": 99.0,
        "previous_close": 98.0,
        "volume": 50000,
        "trades": 17,
        "marketwatch_price_status": "valid",
        "hEven": "132900",
    }])
    monkeypatch.setattr(monitor, "get_market_watch", lambda instrument_types: market)
    monkeypatch.setattr(monitor, "utc_now", lambda: "2026-12-01T10:00:00+00:00")

    snapshot = tmp_path / "live_market_snapshot.json"
    events = tmp_path / "live_market_events.jsonl"
    result = monitor.poll_once(candidates, snapshot, events)

    assert result["candidate_count"] == 1
    assert result["automatic_orders_submitted"] is False
    saved = json.loads(snapshot.read_text(encoding="utf-8"))
    quote = saved["candidates"][0]["live_quote"]
    assert quote["last_trade_price"] == 101.0
    assert quote["official_closing_price"] == 100.5
    assert saved["candidates"][0]["technical_reference_close"] == 100.0
    assert saved["candidates"][0]["live_execution_status"] == "inside_pullback_entry_zone_review_order_book"
    assert len(events.read_text(encoding="utf-8").splitlines()) == 1


def test_poll_once_does_not_make_missing_quotes_executable(tmp_path, monkeypatch):
    candidates = [{"symbol": "نماد", "ins_code": "404", "date": 20261201, "close": 100, "score": 70}]
    monkeypatch.setattr(monitor, "get_market_watch", lambda instrument_types: pd.DataFrame())

    result = monitor.poll_once(
        candidates,
        tmp_path / "live_market_snapshot.json",
        tmp_path / "live_market_events.jsonl",
    )

    status = result["candidates"][0]["live_execution_status"]
    assert status == "unavailable_no_live_quote"

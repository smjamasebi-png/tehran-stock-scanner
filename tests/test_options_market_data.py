from datetime import datetime
from zoneinfo import ZoneInfo
import requests
import options.market_data as market_data
from options.market_data import filter_target_underlyings, is_market_session, parse_option_rows, summarize_pairs

TEHRAN = ZoneInfo("Asia/Tehran")

def sample_row():
    return {"insCode_P":"1001","insCode_C":"1002","contractSize":1000,"uaInsCode":"2001","lval30_UA":"اهرم",
            "pClosing_UA":74000,"pDrCotVal_UA":74100,"strikePrice":75000,"endDate":"20261230",
            "qTotTran5J_C":20,"zTotTran_C":2,"pDrCotVal_C":2100,"pClosing_C":2050,
            "pMeDem_C":2000,"qTitMeDem_C":15,"pMeOf_C":2200,"qTitMeOf_C":12,"oP_C":100,
            "qTotTran5J_P":0,"zTotTran_P":0,"pDrCotVal_P":1,"pClosing_P":1,"pMeDem_P":0,
            "qTitMeDem_P":0,"pMeOf_P":0,"qTitMeOf_P":0,"oP_P":0}

def test_untraded_one_rial_placeholder_is_not_a_live_price():
    p = parse_option_rows([sample_row()], datetime(2026,12,4,10,0,tzinfo=TEHRAN))[0]
    assert p["call"]["last_rial"] == 2100 and p["call"]["bid_rial"] == 2000
    assert p["put"]["last_rial"] is None and p["put"]["close_rial"] is None and p["put"]["bid_rial"] is None
    assert p["underlying_last_rial"] is None
    assert p["underlying_spot_rial"] == 74000

def test_target_filter_and_summary():
    rows = [sample_row(), {**sample_row(), "lval30_UA":"شستا"}]
    parsed = parse_option_rows(rows, datetime(2026,12,4,10,0,tzinfo=TEHRAN))
    assert [p["underlying"] for p in filter_target_underlyings(parsed)] == ["اهرم"]
    assert summarize_pairs(parsed)["pair_count"] == 1

def test_market_session_clock_guard():
    assert is_market_session(datetime(2026,12,5,9,0,tzinfo=TEHRAN))
    assert not is_market_session(datetime(2026,12,5,12,30,tzinfo=TEHRAN))
    assert not is_market_session(datetime(2026,12,3,10,0,tzinfo=TEHRAN))


def test_underlying_last_is_used_only_when_underlying_traded_today():
    row = {**sample_row(), "qTotTran5J_UA": 1000, "zTotTran_UA": 12}
    p = parse_option_rows([row], datetime(2026,12,4,10,0,tzinfo=TEHRAN))[0]
    assert p["underlying_traded_today"] is True
    assert p["underlying_last_rial"] == 74100
    assert p["underlying_spot_rial"] == 74100
    assert p["quote_received_at"].startswith("2026-12-04T10:00:00")


def test_fetch_option_chain_retries_transient_connection_error(monkeypatch):
    calls = []
    class FakeResponse:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return [sample_row()]

    def fake_get(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) < 3:
            raise requests.exceptions.ConnectTimeout("temporary network issue")
        return FakeResponse()

    monkeypatch.setattr(market_data.requests, "get", fake_get)
    monkeypatch.setattr(market_data.time_module, "sleep", lambda _: None)
    pairs, source = market_data.fetch_option_chain(timeout=1, attempts=3)
    assert len(calls) == 3
    assert len(pairs) == 1
    assert source["http_status"] == 200


def test_fetch_option_chain_fails_after_bounded_retries(monkeypatch):
    calls = []
    def fake_get(*args, **kwargs):
        calls.append(kwargs)
        raise requests.exceptions.ConnectTimeout("still unavailable")

    monkeypatch.setattr(market_data.requests, "get", fake_get)
    monkeypatch.setattr(market_data.time_module, "sleep", lambda _: None)
    try:
        market_data.fetch_option_chain(timeout=1, attempts=3)
    except requests.exceptions.ConnectTimeout:
        pass
    else:
        raise AssertionError("expected bounded retry failure")
    assert len(calls) == 3

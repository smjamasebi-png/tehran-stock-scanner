import pytest

from data import market_data


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "closingPriceInfo": {
                "pDrCotVal": 846,
                "pClosing": 846,
                "dEven": 20261202,
            }
        }


def test_get_closing_price_info_uses_exact_instrument_endpoint(monkeypatch):
    captured = {}

    def fake_http_get(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return FakeResponse()

    monkeypatch.setattr(market_data, "_http_get", fake_http_get)
    result = market_data.get_closing_price_info("65883838195688438")

    assert result["pDrCotVal"] == 846
    assert result["pClosing"] == 846
    assert captured["url"].endswith(
        "/ClosingPrice/GetClosingPriceInfo/65883838195688438"
    )
    assert captured["kwargs"]["endpoint"] == "closing_price_info"


@pytest.mark.parametrize("bad_code", ["", "abc", "123 456", "12/34"])
def test_get_closing_price_info_rejects_invalid_instrument_code(bad_code):
    with pytest.raises(ValueError):
        market_data.get_closing_price_info(bad_code)


def test_get_closing_price_info_rejects_malformed_payload(monkeypatch):
    class MalformedResponse(FakeResponse):
        def json(self):
            return {"unexpected": {}}

    monkeypatch.setattr(
        market_data, "_http_get", lambda *args, **kwargs: MalformedResponse()
    )
    with pytest.raises(ValueError, match="closingPriceInfo"):
        market_data.get_closing_price_info("65883838195688438")


def _quote_item(date=20261202):
    return {"ins_code": "65883838195688438", "date": date}


def _instrument_info(code="65883838195688438"):
    return {"insCode": code}


def _quote_info(**overrides):
    info = {
        "pDrCotVal": 846,
        "pClosing": 846,
        "dEven": 20261202,
        "hEven": 120000,
        "priceMin": 800,
        "priceMax": 900,
        "instrumentState": {"cEtavalTitle": "مجاز"},
    }
    info.update(overrides)
    return info


def test_live_quote_requires_exact_instrument_identity():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        _quote_item(), _instrument_info("999999"), _quote_info()
    )
    assert result["live_quote_status"] == "identity_unverified"
    assert result["live_last"] is None


def test_live_quote_rejects_stale_session_date():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        _quote_item(), _instrument_info(), _quote_info(dEven=20261201)
    )
    assert result["live_quote_status"] == "stale_or_date_mismatch"
    assert result["live_last"] is None


def test_live_quote_accepts_exact_identity_date_and_valid_prices():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        _quote_item(), _instrument_info(), _quote_info()
    )
    assert result["live_quote_status"] == "valid"
    assert result["live_last"] == 846
    assert result["live_close"] == 846
    assert result["live_quote_date"] == 20261202
    assert result["live_market_state"] == "مجاز"



def test_live_quote_accepts_current_tehran_session_when_daily_history_is_previous_session():
    from scanner import validate_live_quote_snapshot

    item = {**_quote_item(20261202), "close": 845}
    result = validate_live_quote_snapshot(
        item,
        _instrument_info(),
        _quote_info(dEven=20261205, pDrCotVal=850, pClosing=850, hEven=93000),
        current_session_date=20261205,
    )
    assert result["live_quote_status"] == "valid"
    assert result["live_quote_session_mode"] == "current_session_intraday"
    assert result["live_quote_date"] == 20261205
    assert result["live_last"] == 850
    assert result["live_close"] == 850


def test_live_quote_requires_intraday_time_for_current_session():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        _quote_item(20261202),
        _instrument_info(),
        _quote_info(dEven=20261205, hEven=None),
        current_session_date=20261205,
    )
    assert result["live_quote_status"] == "incomplete"
    assert result["live_last"] is None
    assert "intraday time" in result["live_quote_error"]


def test_live_quote_rejects_noncurrent_newer_date():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        _quote_item(20261202),
        _instrument_info(),
        _quote_info(dEven=20261204),
        current_session_date=20261205,
    )
    assert result["live_quote_status"] == "stale_or_date_mismatch"
    assert result["live_last"] is None

def test_live_quote_rejects_price_outside_provider_limits():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        _quote_item(), _instrument_info(), _quote_info(pDrCotVal=950)
    )
    assert result["live_quote_status"] == "unavailable"
    assert result["live_last"] is None
    assert "price limits" in result["live_quote_error"]


def test_live_quote_marks_zero_last_as_incomplete_without_fabricating_price():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        _quote_item(), _instrument_info(), _quote_info(pDrCotVal=0)
    )
    assert result["live_quote_status"] == "incomplete"
    assert result["live_last"] is None


def test_live_quote_rejects_close_mismatch_with_daily_history():
    from scanner import validate_live_quote_snapshot

    result = validate_live_quote_snapshot(
        {**_quote_item(), "close": 845}, _instrument_info(), _quote_info()
    )
    assert result["live_quote_status"] == "close_mismatch"
    assert result["live_last"] is None
    assert "does not match daily-history close" in result["live_quote_error"]

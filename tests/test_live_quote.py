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

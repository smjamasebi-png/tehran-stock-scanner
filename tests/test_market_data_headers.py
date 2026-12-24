from data import market_data


def test_tsetmc_requests_include_browser_compatibility_headers():
    headers = market_data.HEADERS
    assert "Chrome/" in headers["User-Agent"]
    assert headers["Accept"].startswith("application/json")
    assert headers["Referer"] == "https://www.tsetmc.com/"
    assert headers["Origin"] == "https://www.tsetmc.com"
    assert "fa-IR" in headers["Accept-Language"]
    assert headers["Accept-Encoding"] == "identity"

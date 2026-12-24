from scripts.probe_tindex_provider import inspect_provider


def test_tindex_probe_skips_without_secret():
    result = inspect_provider("", get_json=lambda *args: (_ for _ in ()).throw(AssertionError()))
    assert result["status"] == "skipped_missing_secret"
    assert result["credentials_logged"] is False


def test_tindex_probe_separates_authentication_from_stock_route_and_checks_ohlc():
    calls = []

    def fake_get(path, token):
        calls.append((path, token))
        if path == "/api/public/categories":
            return 200, {"success": True, "data": [{"slug": "stock-energy"}]}, None
        if path in ("/api/public/boards/market", "/api/public/indicators/by-category/stock-energy"):
            return 200, {"success": True, "data": {"rows": [{"slug": "TEDPIX"}]}}, None
        if path.startswith("/api/public/stocks/by-category/"):
            return 200, {
                "success": True,
                "data": [{"slug": "stock-12345", "ticker": "نماد", "ins_code": "12345"}],
                "meta": {"total": 1644, "page": 1, "per_page": 5, "last_page": 329},
            }, None
        return 200, {
            "success": True,
            "data": {
                "count": 3,
                "t": [1, 1, 1],
                "o": [100, 101, 102],
                "h": [110, 111, 112],
                "l": [90, 91, 92],
                "c": [105, 106, 107],
                "partial": [False, False, True],
                "unit": "تومان",
                "source": "تیندکس",
            },
        }, None

    result = inspect_provider("secret-token-never-log", get_json=fake_get)

    assert result["status"] == "universe_and_history_sample_ok"
    assert result["requests_made"] == 5
    assert result["market_board"]["success"] is True
    assert result["stock_energy_indicators"]["rows"] == 1
    assert result["authentication_check"]["success"] is True
    assert result["universe"]["meta"]["total"] == 1644
    assert result["universe"]["sample_ins_code_present"] is True
    assert result["sample_history"]["all_ohlc_series_present"] is True
    assert result["sample_history"]["ohlc_lengths_equal"] is True
    assert calls[0] == ("/api/public/categories", "secret-token-never-log")
    assert "secret-token-never-log" not in str(result)


def test_tindex_probe_reports_valid_token_but_unavailable_stock_route():
    def fake_get(path, token):
        if path == "/api/public/categories":
            return 200, {"success": True, "data": []}, None
        if path in ("/api/public/boards/market", "/api/public/indicators/by-category/stock-energy"):
            return 200, {"success": True, "data": {"rows": []}}, None
        return 410, {"success": False, "message": "Endpoint retired"}, None

    result = inspect_provider("token", get_json=fake_get)
    assert result["status"] == "token_valid_stock_route_unavailable"
    assert result["authentication_check"]["success"] is True
    assert result["universe"]["http_status"] == 410
    assert result["universe"]["response_message"] == "Endpoint retired"
    assert result["sample_history"]["status"] == "not_attempted"
    assert result["requests_made"] == 4


def test_tindex_probe_fails_closed_when_authentication_fails():
    result = inspect_provider(
        "token",
        get_json=lambda *args: (401, {"success": False}, None),
    )
    assert result["status"] == "authentication_not_verified"
    assert result["sample_history"]["status"] == "not_attempted"
    assert result["requests_made"] == 4

from scripts.probe_tindex_provider import inspect_provider


def test_tindex_probe_skips_without_secret():
    result = inspect_provider("", get_json=lambda *args: (_ for _ in ()).throw(AssertionError()))
    assert result["status"] == "skipped_missing_secret"
    assert result["credentials_logged"] is False


def test_tindex_probe_uses_slug_and_checks_daily_ohlc_schema():
    calls = []

    def fake_get(path, token):
        calls.append((path, token))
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
    assert result["requests_made"] == 2
    assert result["universe"]["meta"]["total"] == 1644
    assert result["universe"]["sample_ins_code_present"] is True
    assert result["sample_history"]["all_ohlc_series_present"] is True
    assert result["sample_history"]["ohlc_lengths_equal"] is True
    assert calls[0][1] == "secret-token-never-log"
    assert "secret-token-never-log" not in str(result)


def test_tindex_probe_fails_closed_when_universe_endpoint_fails():
    result = inspect_provider(
        "token",
        get_json=lambda *args: (401, {"success": False}, None),
    )
    assert result["status"] == "provider_not_qualified"
    assert result["sample_history"]["status"] == "not_attempted"
    assert result["requests_made"] == 1

from urllib.parse import parse_qs, urlparse

from scripts.probe_market_routes import CDN


def test_marketwatch_probe_matches_production_query_parameters():
    query = parse_qs(urlparse(CDN).query, keep_blank_values=True)
    assert query["market"] == ["0"]
    assert query["industrialGroup"] == [""]
    assert [query[f"paperTypes[{index}]"] for index in range(9)] == [
        [str(index + 1)] for index in range(9)
    ]
    assert "industrialGroup" not in "".join(query.get("industrialGroup", []))
    assert query["showTraded"] == ["false"]
    assert query["withBestLimits"] == ["false"]
    assert query["hEven"] == ["0"]
    assert query["RefID"] == ["0"]


def test_probe_captures_dns_tcp_and_tls_timings_on_curl_timeout(monkeypatch):
    import subprocess

    from scripts.probe_market_routes import bounded_probe

    completed = subprocess.CompletedProcess(
        args=["curl"],
        returncode=28,
        stdout=(
            b"\n__META__000\thttps://example.test/\t\t203.0.113.10"
            b"\t0.012\t10.000\t0.000"
        ),
        stderr=b"curl: (28) Connection timed out",
    )
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: completed)

    result = bounded_probe("example", "https://example.test/", "json")

    assert result["curl_exit_code"] == 28
    assert result["http_status"] == 0
    assert result["remote_ip"] == "203.0.113.10"
    assert result["dns_seconds"] == 0.012
    assert result["tcp_connect_seconds"] == 10.0
    assert result["tls_handshake_seconds"] == 0.0
    assert result["error_type"] == "CurlError"


def test_route_summary_reports_actual_runner_os(monkeypatch, capsys):
    import json
    import platform

    import scripts.probe_market_routes as probe

    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(probe, "bounded_probe", lambda *args: {
        "name": args[0], "http_status": 200, "rows": 1
    })
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    assert probe.main() == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["runner"] == "windows"


def test_route_targets_include_non_market_connectivity_controls():
    from scripts.probe_market_routes import TARGETS

    targets = {name: (url, expected) for name, url, expected in TARGETS}
    assert targets["github_api_control"][0] == "https://api.github.com/"
    assert targets["tsetmc_web_control"][0] == "https://www.tsetmc.com/"
    assert all("control" in name for name in ("github_api_control", "tsetmc_web_control"))


def test_probe_targets_include_official_tsetmc_rest_api_documentation_only():
    from scripts.probe_market_routes import TARGETS

    targets = {name: url for name, url, _ in TARGETS}
    assert targets["tsetmc_rest_api_docs"] == "https://api.tsetmc.com/docs/"
    assert targets["tsetmc_rest_api_openapi"] == "https://api.tsetmc.com/swagger/v1/swagger.json"
    assert targets["tsetmc_rest_api_openapi_root"] == "https://api.tsetmc.com/openapi.json"


def test_probe_targets_include_third_party_candidate_as_diagnostic_only():
    from scripts.probe_market_routes import TARGETS

    targets = {name: (url, expected) for name, url, expected in TARGETS}
    assert targets["majidapi_stocks_candidate"] == (
        "https://api.majidapi.ir/bourse?action=stocks", "json"
    )
    assert targets["majidapi_last_trading_day_candidate"] == (
        "https://api.majidapi.ir/bourse?action=lastTradingDay", "json"
    )


def test_tindex_is_only_a_no_credential_connectivity_control():
    from scripts.probe_market_routes import TARGETS

    targets = {name: (url, expected) for name, url, expected in TARGETS}
    assert targets["tindex_api_control"] == (
        "https://tindex.app/api/public/categories", "json"
    )



def test_connectivity_class_distinguishes_market_data_transport_from_auth():
    from scripts.probe_market_routes import classify_connectivity

    assert classify_connectivity(0, 28) == "transport_unreachable"
    assert classify_connectivity(401, 0) == "http_reachable_auth_required"
    assert classify_connectivity(403, 0) == "http_reachable_access_denied"
    assert classify_connectivity(200, 0) == "http_reachable_success"
    assert classify_connectivity(503, 0) == "http_reachable_server_error"


def test_route_diagnostics_are_scheduled_before_during_and_after_tehran_sessions():
    from pathlib import Path

    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/source-diagnostics.yml").read_text(
        encoding="utf-8"
    )
    assert "schedule:" in workflow
    assert "- cron: '15 5 * * 0-3,6'" in workflow
    assert "- cron: '30 7 * * 0-3,6'" in workflow
    assert "- cron: '45 10 * * 0-3,6'" in workflow
    assert "workflow_dispatch:" in workflow


def test_legacy_historical_routes_are_diagnostic_only():
    from scripts.probe_market_routes import TARGETS

    targets = {name: (url, expected) for name, url, expected in TARGETS}
    assert targets["tsetmc_legacy_http_marketwatch_diagnostic_only"] == (
        "http://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0", "legacy"
    )
    assert targets["tsetmc_legacy_http_history_diagnostic_only"] == (
        "http://old.tsetmc.com/tsev2/data/InstTradeHistory.aspx?i=46348559193224090&Top=100&A=0",
        "delimited",
    )
    assert targets["tsetmc_members_chart_history_diagnostic_only"] == (
        "https://members.tsetmc.com/tsev2/chart/data/Financial.aspx?i=46348559193224090&t=ph&a=0",
        "delimited",
    )


def test_legacy_csv_probe_shape_counts_nonempty_records():
    from scripts.probe_market_routes import inspect_shape

    payload = b"20261221,100,200" + bytes([10]) + b"20261220,90,110" + bytes([10])
    result = inspect_shape(payload, "delimited")
    assert result["shape"] == "legacy_delimited_text"
    assert result["record_count_hint"] == 2
    assert result["has_delimiter"] is True


def test_diagnostic_only_route_role_is_not_production_market_data(monkeypatch):
    import subprocess

    from scripts.probe_market_routes import bounded_probe

    completed = subprocess.CompletedProcess(
        args=["curl"], returncode=0,
        stdout=(b"ok" + bytes([10]) + b"__META__200" + bytes([9]) +
                b"http://example.test/" + bytes([9]) + b"text/plain" + bytes([9]) +
                b"203.0.113.1" + bytes([9]) + b"0.01" + bytes([9]) + b"0.02" + bytes([9]) + b"0.00"),
        stderr=b"",
    )
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: completed)
    result = bounded_probe("legacy_diagnostic_only", "http://example.test/", "legacy")
    assert result["role"] == "diagnostic_only"
    assert result["http_status"] == 200



def test_probe_targets_include_free_historical_data_portals_as_diagnostic_only():
    from scripts.probe_market_routes import TARGETS

    targets = {name: (url, expected) for name, url, expected in TARGETS}
    assert targets["tse_tehran_database_portal"] == (
        "https://www.tse.ir/tsedb/main-page", "legacy"
    )
    assert targets["fzta_market_data_landing"] == (
        "https://fzta.trade/market-data", "legacy"
    )
    assert targets["fzta_data_download_portal"] == (
        "https://fzta.trade/data", "legacy"
    )


def test_probe_includes_historical_request_and_transport_variants():
    from scripts.probe_market_routes import TARGETS

    targets = {name: url for name, url, _ in TARGETS}
    assert targets["tsetmc_cdn_marketwatch_no_query"] == (
        "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"
    )
    assert targets["tsetmc_cdn_marketwatch_ipv4"].startswith(
        "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch?"
    )
    assert targets["tsetmc_cdn_marketwatch_http1"].startswith(
        "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch?"
    )
    assert targets["tsetmc_legacy_marketwatch_ipv4"] == (
        "https://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0"
    )


def test_transport_variants_add_only_their_explicit_curl_flag(monkeypatch):
    import subprocess

    from scripts.probe_market_routes import bounded_probe

    captured = []
    completed = subprocess.CompletedProcess(
        args=["curl"], returncode=28, stdout=b"", stderr=b"timeout"
    )
    monkeypatch.setattr(
        subprocess, "run",
        lambda command, **kwargs: (captured.append(command) or completed),
    )

    bounded_probe("sample_ipv4", "https://example.test/", "legacy")
    bounded_probe("sample_http1", "https://example.test/", "legacy")

    assert "-4" in captured[0]
    assert "--http1.1" in captured[1]


def test_probe_includes_legacy_full_market_excel_export():
    from scripts.probe_market_routes import TARGETS

    targets = {name: (url, expected) for name, url, expected in TARGETS}
    assert targets["tsetmc_legacy_marketwatch_plus_excel"] == (
        "https://old.tsetmc.com/tsev2/excel/MarketWatchPlus.aspx?d=0",
        "legacy",
    )


def test_probe_includes_http_port_80_transport_checks():
    from scripts.probe_market_routes import TARGETS

    targets = {name: url for name, url, _ in TARGETS}
    assert targets["tsetmc_cdn_marketwatch_http_port80"].startswith("http://cdn.tsetmc.com/")
    assert targets["tsetmc_legacy_marketwatch_http_port80"].startswith("http://old.tsetmc.com/")



def test_browser_header_parity_probe_targets_same_production_marketwatch_url():
    from scripts.probe_market_routes import CDN, TARGETS

    targets = {name: url for name, url, _ in TARGETS}
    assert targets["tsetmc_cdn_marketwatch_browser_headers"] == CDN


def test_browser_header_parity_probe_adds_browser_headers(monkeypatch):
    import subprocess

    from scripts.probe_market_routes import bounded_probe

    captured = []
    completed = subprocess.CompletedProcess(
        args=["curl"], returncode=28, stdout=b"", stderr=b"timeout"
    )
    monkeypatch.setattr(
        subprocess, "run",
        lambda command, **kwargs: (captured.append(command) or completed),
    )

    bounded_probe(
        "tsetmc_cdn_marketwatch_browser_headers",
        "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch",
        "json",
    )

    command = captured[0]
    assert "Referer: https://www.tsetmc.com/" in command
    assert "Origin: https://www.tsetmc.com" in command
    assert any(value.startswith("User-Agent: Mozilla/5.0") for value in command)
    assert any(value.startswith("Accept-Language: fa-IR") for value in command)

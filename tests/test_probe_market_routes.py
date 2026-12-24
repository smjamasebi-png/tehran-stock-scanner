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

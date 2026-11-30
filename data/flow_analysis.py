"""Conservative TSETMC individual/institutional investor-flow normalization."""
from __future__ import annotations

import math


def _pick(row: dict, *names):
    normalized = {str(k).replace("_", "").lower(): v for k, v in row.items()}
    for name in names:
        key = name.replace("_", "").lower()
        if key in normalized:
            return normalized[key]
    return None


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) and result >= 0 else None


def summarize_client_type(row: dict | None) -> dict:
    """Summarize one instrument's client-type snapshot; missing fields stay missing."""
    if not isinstance(row, dict):
        return {"status": "unavailable", "reason": "No client-type record."}
    fields = {
        "individual_buy_volume": _number(_pick(row, "buy_I_Volume", "buyIVolume")),
        "individual_sell_volume": _number(_pick(row, "sell_I_Volume", "sellIVolume")),
        "legal_buy_volume": _number(_pick(row, "buy_N_Volume", "buyNVolume")),
        "legal_sell_volume": _number(_pick(row, "sell_N_Volume", "sellNVolume")),
        "individual_buy_count": _number(_pick(row, "buy_CountI", "buy_I_Count", "buyCountI")),
        "individual_sell_count": _number(_pick(row, "sell_CountI", "sell_I_Count", "sellCountI")),
        "legal_buy_count": _number(_pick(row, "buy_CountN", "buy_N_Count", "buyCountN")),
        "legal_sell_count": _number(_pick(row, "sell_CountN", "sell_N_Count", "sellCountN")),
    }
    volume_keys = ("individual_buy_volume", "individual_sell_volume", "legal_buy_volume", "legal_sell_volume")
    if any(fields[k] is None for k in volume_keys):
        return {"status": "incomplete", "metrics": fields, "reason": "Required investor-volume fields are missing or invalid."}
    individual_net = fields["individual_buy_volume"] - fields["individual_sell_volume"]
    legal_net = fields["legal_buy_volume"] - fields["legal_sell_volume"]
    total_buy = fields["individual_buy_volume"] + fields["legal_buy_volume"]
    total_sell = fields["individual_sell_volume"] + fields["legal_sell_volume"]
    result = {
        "status": "available",
        "metrics": fields,
        "individual_net_volume": individual_net,
        "legal_net_volume": legal_net,
        "total_buy_volume": total_buy,
        "total_sell_volume": total_sell,
        "individual_net_share_of_total_volume_pct": (
            round(100 * individual_net / (total_buy + total_sell), 3)
            if total_buy + total_sell > 0 else None
        ),
        "individual_buy_power_ratio": None,
        "data_scope": "TSETMC client-type snapshot; not a historical cumulative flow series.",
    }
    buy_count, sell_count = fields["individual_buy_count"], fields["individual_sell_count"]
    if buy_count and sell_count and fields["individual_buy_volume"] is not None and fields["individual_sell_volume"] is not None and fields["individual_sell_volume"] > 0:
        result["individual_buy_power_ratio"] = round(
            (fields["individual_buy_volume"] / buy_count) /
            (fields["individual_sell_volume"] / sell_count), 4
        )
    return result


def index_client_type_rows(rows) -> dict:
    """Index bulk client-type records by instrument code."""
    if rows is None:
        return {}
    if not isinstance(rows, (list, tuple)):
        raise TypeError("client-type rows must be a list or tuple")
    indexed = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = _pick(row, "insCode", "ins_code", "instrumentCode")
        if code is not None:
            indexed[str(code).strip()] = row
    return indexed

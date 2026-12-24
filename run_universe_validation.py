"""Independent current-universe technical-score validation.

This diagnostic evaluates the same bullish technical score across every
regular common stock in the latest scanner snapshot, rather than only the
latest top-150 shortlist. It is still survivorship-biased: historical
point-in-time constituents are not reconstructed by this job.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import pandas as pd

from data.backtest_validation import chronological_holdout_validation
from data.historical_analysis import apply_inferred_price_adjustments
from data.indicators import calculate_indicators
from data.market_data import get_corporate_action_events, get_daily_history
from data.scoring import add_volume_average, score_latest_signal
from data.universe_snapshot import audit_universe_history_archive
from data.winner_feature_research import (
    technical_feature_columns,
    summarize_winner_feature_associations,
)

REPORT_DIR = Path("reports")
REQUIRED_HISTORY_COLUMNS = ("date", "open", "high", "low", "close", "volume")
DEFAULT_HORIZONS = (5, 10, 20, 60, 120)


def prepare_validation_history(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Normalize daily OHLCV and exclude structurally invalid bars."""
    if raw is None or raw.empty:
        return pd.DataFrame(), {"input_rows": 0, "usable_rows": 0}
    data = raw.copy()
    missing = [column for column in REQUIRED_HISTORY_COLUMNS if column not in data.columns]
    if missing:
        return pd.DataFrame(), {
            "input_rows": int(len(data)), "usable_rows": 0,
            "status": "missing_columns", "missing_columns": missing,
        }
    for column in REQUIRED_HISTORY_COLUMNS:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    input_rows = int(len(data))
    data = data.dropna(subset=list(REQUIRED_HISTORY_COLUMNS))
    structurally_valid = data[
        (data["date"] > 0)
        & (data["open"] > 0)
        & (data["high"] > 0)
        & (data["low"] > 0)
        & (data["close"] > 0)
        & (data["volume"] > 0)
        & (data["high"] >= data["low"])
        & data["open"].between(data["low"], data["high"])
    ].copy()
    # A valid OHLC candle must contain its close as well as its open.
    # Previously close-out-of-range rows were counted but still retained,
    # allowing malformed provider bars into indicators and forward returns.
    close_in_range = structurally_valid["close"].between(
        structurally_valid["low"], structurally_valid["high"]
    )
    close_outside_range = int((~close_in_range).sum())
    data = structurally_valid.loc[close_in_range].copy()
    data = (
        data.sort_values("date")
        .drop_duplicates("date", keep="last")
        .reset_index(drop=True)
    )
    return data, {
        "input_rows": input_rows,
        "usable_rows": int(len(data)),
        "close_outside_high_low_rows": close_outside_range,
        "status": "usable" if not data.empty else "no_usable_rows",
    }


def _event_regime_ranges(data: pd.DataFrame, corporate_events: dict | None) -> list[tuple[int, int]]:
    """Partition history at every known price/share/reference event boundary.

    The boundaries are used only to batch calculations. Each segment's feature
    frame is still cut off at that segment's final session, and the adjustment
    primitive independently filters events after that cutoff.
    """
    if data.empty:
        return []
    event_bundle = corporate_events if isinstance(corporate_events, dict) else {}
    price_rows = event_bundle.get("price_adjustments", []) or []
    share_rows = event_bundle.get("share_changes", []) or []
    official_dates: set[int] = set()
    price_dates: set[int] = set()

    def positive(value):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) and number > 0 else None

    for row in price_rows:
        if not isinstance(row, dict):
            continue
        try:
            event_date = int(row.get("dEven"))
        except (TypeError, ValueError, OverflowError):
            continue
        adjusted = positive(row.get("pClosing"))
        unadjusted = positive(row.get("pClosingNotAdjusted"))
        ratio = adjusted / unadjusted if adjusted and unadjusted else None
        if ratio is not None and 0.2 <= ratio <= 5.0:
            official_dates.add(event_date)
            price_dates.add(event_date)

    seen_share_events = set()
    for row in share_rows:
        if not isinstance(row, dict):
            continue
        try:
            event_date = int(row.get("dEven"))
        except (TypeError, ValueError, OverflowError):
            continue
        old_shares = positive(row.get("numberOfShareOld"))
        new_shares = positive(row.get("numberOfShareNew"))
        ratio = old_shares / new_shares if old_shares and new_shares else None
        key = (event_date, old_shares, new_shares)
        if key in seen_share_events or ratio is None or not 0.2 <= ratio <= 5.0:
            continue
        seen_share_events.add(key)
        if any(abs(event_date - price_date) <= 7 for price_date in price_dates):
            continue
        official_dates.add(event_date)

    # Reproduce the conservative reference-price break trigger used by the
    # adjustment function. A later reference break creates a new regime but
    # cannot affect a predictor frame ending before that date.
    if "price_yesterday" in data.columns and "close" in data.columns:
        reference = pd.to_numeric(data["price_yesterday"], errors="coerce")
        close = pd.to_numeric(data["close"], errors="coerce")
        for index in range(1, len(data)):
            previous_close = close.iloc[index - 1]
            current_reference = reference.iloc[index]
            if pd.isna(previous_close) or pd.isna(current_reference):
                continue
            if previous_close <= 0 or current_reference <= 0:
                continue
            ratio = float(current_reference / previous_close)
            if abs(ratio - 1.0) <= 0.005 or ratio < 0.2 or ratio > 5.0:
                continue
            event_date = int(data.iloc[index]["date"])
            if any(abs(event_date - source_date) <= 7 for source_date in official_dates):
                continue
            official_dates.add(event_date)

    dates = pd.to_numeric(data["date"], errors="coerce")
    positions = sorted({
        int(dates.searchsorted(event_date, side="left"))
        for event_date in official_dates
    })
    starts = [0] + [position for position in positions if 0 < position < len(data)]
    starts = sorted(set(starts))
    return [
        (start, (starts[index + 1] - 1) if index + 1 < len(starts) else len(data) - 1)
        for index, start in enumerate(starts)
    ]


def score_symbol_history(
    history: pd.DataFrame,
    symbol: str,
    ins_code: str,
    *,
    min_history: int = 120,
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    round_trip_cost_bps: float = 100.0,
    corporate_events: dict | None = None,
    max_event_regimes: int = 40,
) -> tuple[list[dict], dict]:
    """Score signals with as-of predictors and a separate realized-outcome path.

    Event dates divide the history into eras. For each era, only its own
    prefix is adjusted using events known by the era's final session. Trailing
    indicators are causal within that prefix, and only signal rows inside the
    era are scored. Forward returns use a separate fully realized adjusted
    series so corporate actions between entry and exit are reflected in P&L.
    """
    data, audit = prepare_validation_history(history)
    if len(data) < min_history + max(horizons):
        audit["status"] = "insufficient_history"
        audit["minimum_required_rows"] = int(min_history + max(horizons))
        return [], audit

    regimes = _event_regime_ranges(data, corporate_events)
    audit["predictor_event_regime_count"] = len(regimes)
    audit["predictor_adjustment_mode"] = "event_regime_asof_prefixes"
    audit["predictor_temporal_scope"] = "events_and_observations_known_through_each_signal_date"
    if len(regimes) > max_event_regimes:
        audit.update({
            "status": "too_many_event_regimes",
            "maximum_event_regimes": int(max_event_regimes),
            "event_regime_limit_exceeded": True,
        })
        return [], audit

    # Realized outcomes are adjusted independently from predictor features.
    # Events after an exit multiply both entry and exit prices by the same
    # factor and therefore cancel in the return ratio; events between entry
    # and exit correctly place both prices on a comparable basis.
    try:
        outcome_data, outcome_adjustment_audit = apply_inferred_price_adjustments(
            data, corporate_events
        )
    except Exception as exc:
        audit.update({
            "status": "outcome_adjustment_error",
            "error": f"{type(exc).__name__}: {exc}",
        })
        return [], audit
    if len(outcome_data) != len(data) or not outcome_data["date"].reset_index(drop=True).equals(
        data["date"].reset_index(drop=True)
    ):
        audit["status"] = "outcome_history_alignment_error"
        return [], audit

    rows: list[dict] = []
    skipped_scores = 0
    indicator_passes = 0
    for regime_start, regime_end in regimes:
        regime_end_date = int(data.iloc[regime_end]["date"])
        predictor_prefix = data.iloc[:regime_end + 1].copy().reset_index(drop=True)
        try:
            adjusted_prefix, predictor_adjustment_audit = apply_inferred_price_adjustments(
                predictor_prefix, corporate_events, as_of_date=regime_end_date
            )
            indicators = add_volume_average(calculate_indicators(adjusted_prefix))
            indicator_passes += 1
        except Exception as exc:
            audit.update({
                "status": "predictor_indicator_error",
                "error": f"{type(exc).__name__}: {exc}",
                "failed_regime_end_date": regime_end_date,
            })
            return [], audit

        first_signal = max(min_history - 1, regime_start)
        last_signal = min(regime_end, len(data) - max(horizons) - 1)
        for signal_idx in range(first_signal, last_signal + 1):
            signal_row = indicators.iloc[[signal_idx]]
            try:
                score = score_latest_signal(signal_row)
            except (ValueError, KeyError, IndexError, TypeError, ZeroDivisionError):
                skipped_scores += 1
                continue
            if not score.get("ready") or score.get("score") is None:
                skipped_scores += 1
                continue

            entry_idx = signal_idx + 1
            entry_open = float(outcome_data.iloc[entry_idx]["open"])
            if not math.isfinite(entry_open) or entry_open <= 0:
                continue
            signal_date = int(data.iloc[signal_idx]["date"])
            entry_date = int(data.iloc[entry_idx]["date"])
            technical_score = float(score["score"])
            family_scores = score.get("family_scores") or {}
            family_score_values = {}
            for family in ("trend", "momentum", "participation", "trend_strength"):
                family_item = family_scores.get(family) or {}
                family_value = family_item.get("score") if isinstance(family_item, dict) else None
                try:
                    family_value = float(family_value)
                    if not math.isfinite(family_value):
                        family_value = None
                except (TypeError, ValueError, OverflowError):
                    family_value = None
                family_score_values[f"family_{family}_score"] = family_value

            for horizon in horizons:
                exit_idx = entry_idx + int(horizon) - 1
                if exit_idx >= len(outcome_data):
                    continue
                exit_close = float(outcome_data.iloc[exit_idx]["close"])
                if not math.isfinite(exit_close) or exit_close <= 0:
                    continue
                gross_return = (exit_close / entry_open - 1.0) * 100.0
                net_return = gross_return - float(round_trip_cost_bps) / 100.0
                rows.append({
                    "symbol": str(symbol),
                    "ins_code": str(ins_code),
                    "signal_date": signal_date,
                    "entry_date": entry_date,
                    "exit_date": int(data.iloc[exit_idx]["date"]),
                    "horizon_sessions": int(horizon),
                    "entry_open": entry_open,
                    "exit_close": exit_close,
                    "technical_score": technical_score,
                    "composite_score": technical_score,
                    "net_return_pct": round(net_return, 6),
                    "round_trip_cost_bps": float(round_trip_cost_bps),
                    "score_coverage_pct": float(score.get("available_points", 0)),
                    "predictor_as_of_date": signal_date,
                    "predictor_regime_end_date": regime_end_date,
                    **family_score_values,
                    **technical_feature_columns(score),
                })

    audit.update({
        "status": "completed",
        "scored_signal_dates": int(len({row["signal_date"] for row in rows})),
        "trade_observations": int(len(rows)),
        "skipped_or_unready_scores": int(skipped_scores),
        "indicator_calculation_passes": int(indicator_passes),
        "outcome_adjustment_status": outcome_adjustment_audit.get("status"),
        "outcome_adjustment_verification_status": outcome_adjustment_audit.get(
            "adjustment_verification_status", "unavailable"
        ),
        "outcome_adjustment_event_count": outcome_adjustment_audit.get("event_count", 0),
        "outcome_temporal_scope": "realized_corporate_actions_applied_for_forward_return_accounting",
        "score_under_test": "technical_score",
        "lookahead_policy": "as-of event-regime predictor prefixes; causal trailing indicators; next-session open; separately adjusted realized outcomes",
    })
    return rows, audit

def summarize_market_filter_payloads(
    payloads: dict[int, list[dict]],
    source_metadata: dict[int, dict] | None = None,
) -> dict:
    """Compare requested MarketWatch filters at both stock-code and full-payload level."""
    summaries = {}
    code_sets = {}
    payload_hashes = {}
    codes_by_type = {}

    def normalize_ins_code(value):
        if value is None or pd.isna(value):
            return None
        # Preserve long TSETMC insCodes as strings before any float cast;
        # IEEE-754 floats cannot exactly represent all 17-18 digit IDs.
        text = str(value).strip()
        if text.isdigit():
            return text
        try:
            numeric = float(value)
            if math.isfinite(numeric) and numeric.is_integer():
                return str(int(numeric))
        except (TypeError, ValueError, OverflowError):
            pass
        return None

    for market_filter, rows in payloads.items():
        frame = pd.DataFrame(rows or [], dtype=object)
        if frame.empty:
            summaries[str(market_filter)] = {
                "status": "empty", "row_count": 0, "common_stock_rows": 0,
                "unique_common_stock_codes": 0, "flow_distribution": {},
                "instrument_type_distribution": {}, "unique_codes_by_instrument_type": {},
                "full_payload_sha256": hashlib.sha256(b"").hexdigest(),
            }
            code_sets[market_filter] = set()
            payload_hashes[market_filter] = hashlib.sha256(b"").hexdigest()
            codes_by_type[market_filter] = {}
            continue

        yval_column = "yVal" if "yVal" in frame.columns else "yval" if "yval" in frame.columns else None
        if yval_column is None or "insCode" not in frame.columns:
            summaries[str(market_filter)] = {
                "status": "invalid_schema", "row_count": int(len(frame)),
                "common_stock_rows": 0, "unique_common_stock_codes": 0,
                "flow_distribution": {}, "instrument_type_distribution": {},
                "unique_codes_by_instrument_type": {},
            }
            code_sets[market_filter] = set()
            codes_by_type[market_filter] = {}
            continue

        # Hash sorted complete rows so payload order does not create false differences.
        row_signatures = sorted(
            json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
            for row in rows if isinstance(row, dict)
        )
        payload_hash = hashlib.sha256("\n".join(row_signatures).encode("utf-8")).hexdigest()
        payload_hashes[market_filter] = payload_hash

        yval = pd.to_numeric(frame[yval_column], errors="coerce")
        common = frame.loc[yval.eq(300)].copy()
        common_codes = {
            code for code in common["insCode"].map(normalize_ins_code).tolist()
            if code is not None
        }
        type_distribution = {
            str(key): int(value)
            for key, value in yval.value_counts(dropna=False).items()
        }
        typed_codes = {}
        for type_value in sorted(yval.dropna().unique().tolist()):
            subset = frame.loc[yval.eq(type_value), "insCode"]
            typed_codes[str(int(type_value))] = len({
                code for code in subset.map(normalize_ins_code).tolist() if code is not None
            })
        flow_distribution = (
            common["flow"].astype(str).value_counts(dropna=False).to_dict()
            if "flow" in common.columns else {}
        )
        summaries[str(market_filter)] = {
            "status": "available",
            "row_count": int(len(frame)),
            "full_payload_sha256": payload_hash,
            "common_stock_rows": int(len(common)),
            "unique_common_stock_codes": int(len(common_codes)),
            "duplicate_common_stock_codes": int(len(common) - len(common_codes)),
            "instrument_type_distribution": type_distribution,
            "unique_codes_by_instrument_type": typed_codes,
            "flow_distribution": {str(k): int(v) for k, v in flow_distribution.items()},
            "market_group_distribution": (
                common["cgrValCot"].astype(str).value_counts(dropna=False).to_dict()
                if "cgrValCot" in common.columns else {}
            ),
        }
        code_sets[market_filter] = common_codes
        codes_by_type[market_filter] = typed_codes

    baseline = code_sets.get(0, set())
    extras = {
        str(market): sorted(codes - baseline)
        for market, codes in code_sets.items() if market != 0
    }
    union_codes = set().union(*code_sets.values()) if code_sets else set()
    requested_filters = (0, 1, 2, 4)
    all_requested_filters_available = all(
        summaries.get(str(market), {}).get("status") == "available"
        for market in requested_filters
    )
    all_requested_filters_identical = (
        all_requested_filters_available
        and all(code_sets.get(market) == code_sets.get(0) for market in requested_filters[1:])
    )
    all_requested_payloads_identical = (
        all_requested_filters_available
        and all(payload_hashes.get(market) == payload_hashes.get(0) for market in requested_filters[1:])
    )
    if not all_requested_filters_available:
        comparison_semantics = "incomplete_filter_coverage"
        interpretation = (
            "One or more requested market filters did not return a valid payload; "
            "do not conclude full-market coverage."
        )
    elif all_requested_filters_identical:
        comparison_semantics = "inconclusive_identical_code_sets"
        if all_requested_payloads_identical:
            interpretation = (
                "All requested filters returned byte-content-equivalent normalized row payloads "
                "and identical common-stock code sets. The audit cannot establish that the "
                "market parameter is honored or that other markets are covered; verify endpoint "
                "semantics before claiming full-market coverage."
            )
        else:
            interpretation = (
                "All requested filters returned identical common-stock code sets, but their "
                "full payloads differ. Inspect instrument-type distributions and payload hashes; "
                "these differences do not prove additional regular common-stock coverage."
            )
    else:
        comparison_semantics = "distinct_code_sets_observed"
        interpretation = (
            "Distinct common-stock code sets were observed across requested filters; "
            "the union is diagnostic only and no extra instruments are silently "
            "merged into the production universe."
        )
    return {
        "status": "complete" if all_requested_filters_available else "partial",
        "all_requested_filters_available": all_requested_filters_available,
        "all_requested_filters_identical_common_stock_sets": all_requested_filters_identical,
        "all_requested_full_payloads_identical": all_requested_payloads_identical,
        "market_filter_comparison_semantics": comparison_semantics,
        "filters": summaries,
        "source_metadata": {
            str(key): value for key, value in (source_metadata or {}).items()
        },
        "market_specific_codes_missing_from_market_zero": {
            market: {"count": len(codes), "sample": codes[:30], "codes": codes}
            for market, codes in extras.items()
        },
        "union_unique_common_stock_codes": int(len(union_codes)),
        "market_zero_unique_common_stock_codes": int(len(baseline)),
        "market_zero_common_stock_codes": sorted(baseline),
        "union_additional_vs_market_zero": int(len(union_codes - baseline)),
        "interpretation": interpretation,
    }


def fetch_market_filter_audit() -> dict:
    """Probe market=0,1,2,4 using the same CDN/mirror and paper-type filters."""
    from data.market_data import BASE_URL, MIRROR_BASE_URL, _http_get

    payloads: dict[int, list[dict]] = {}
    source_metadata: dict[int, dict] = {}
    errors = []
    for market_filter in (0, 1, 2, 4):
        params = {
            "market": market_filter,
            "industrialGroup": "",
            **{f"paperTypes[{index}]": index + 1 for index in range(9)},
            "showTraded": "false",
            "withBestLimits": "false",
            "hEven": 0,
            "RefID": 0,
        }
        rows = None
        for source_name, base_url in (
            ("cdn.tsetmc.com", BASE_URL),
            ("cdn10.tsetmc.com", MIRROR_BASE_URL),
        ):
            try:
                response = _http_get(
                    f"{base_url}/ClosingPrice/GetMarketWatch",
                    params=params,
                    timeout=(8, 15),
                    endpoint=f"market_filter_audit_{market_filter}_{source_name}",
                )
                response.raise_for_status()
                payload = response.json()
                candidate = payload.get("marketwatch", []) if isinstance(payload, dict) else []
                if isinstance(candidate, list) and candidate:
                    rows = candidate
                    source_metadata[market_filter] = {
                        "requested_market_parameter": market_filter,
                        "source": source_name,
                        "http_status": int(response.status_code),
                        "response_url": str(getattr(response, "url", "") or ""),
                        "row_count": len(candidate),
                    }
                    break
            except Exception as exc:
                errors.append({
                    "market_filter": market_filter,
                    "source": source_name,
                    "error": f"{type(exc).__name__}: {exc}",
                })
        if rows is not None:
            payloads[market_filter] = rows
    summary = summarize_market_filter_payloads(payloads, source_metadata=source_metadata)
    requested = [0, 1, 2, 4]
    summary["status"] = "complete" if all(key in payloads for key in requested) else "partial"
    summary["missing_filters"] = [key for key in requested if key not in payloads]
    summary["errors"] = errors
    summary["filters_requested"] = requested
    return summary


def evaluate_technical_score_governance(validation: dict) -> dict:
    """Apply predeclared research thresholds; never approve entry on survivor data."""
    required_horizons = DEFAULT_HORIZONS
    thresholds = {
        "minimum_observations_per_horizon": 500,
        "minimum_symbols_per_horizon": 100,
        "minimum_cross_sectional_dates": 30,
        "minimum_mean_daily_spearman": 0.02,
        "minimum_positive_day_fraction": 0.55,
        "minimum_top_minus_bottom_net_return_spread_pct": 0.0,
    }
    summary = validation.get("summary", []) or []
    test_rows = {
        int(row.get("horizon_sessions")): row
        for row in summary
        if row.get("partition") == "test" and row.get("horizon_sessions") is not None
    }
    audit = validation.get("audit", {}) or {}
    reasons = []
    if not audit.get("embargo_verified", False):
        reasons.append("chronological_exit_date_embargo_not_verified")

    horizon_results = []
    for horizon in required_horizons:
        row = test_rows.get(horizon)
        failures = []
        if row is None:
            failures.append("missing_test_horizon")
            row = {}
        observations = int(row.get("observations") or 0)
        symbols = int(row.get("symbols") or 0)
        dates = int(row.get("cross_sectional_dates") or 0)
        spearman = row.get("cross_sectional_technical_spearman_mean")
        positive_fraction = row.get("cross_sectional_technical_positive_day_fraction")
        spread = row.get("cross_sectional_top_bottom_return_spread_pct")
        try:
            spearman = float(spearman)
        except (TypeError, ValueError):
            spearman = None
        try:
            positive_fraction = float(positive_fraction)
        except (TypeError, ValueError):
            positive_fraction = None
        try:
            spread = float(spread)
        except (TypeError, ValueError):
            spread = None

        if observations < thresholds["minimum_observations_per_horizon"]:
            failures.append("insufficient_observations")
        if symbols < thresholds["minimum_symbols_per_horizon"]:
            failures.append("insufficient_symbol_coverage")
        if dates < thresholds["minimum_cross_sectional_dates"]:
            failures.append("insufficient_cross_sectional_dates")
        if spearman is None or not math.isfinite(spearman) or spearman < thresholds["minimum_mean_daily_spearman"]:
            failures.append("rank_information_coefficient_below_threshold")
        if positive_fraction is None or not math.isfinite(positive_fraction) or positive_fraction < thresholds["minimum_positive_day_fraction"]:
            failures.append("positive_day_fraction_below_threshold")
        if spread is None or not math.isfinite(spread) or spread <= thresholds["minimum_top_minus_bottom_net_return_spread_pct"]:
            failures.append("top_bottom_return_spread_not_positive")

        horizon_results.append({
            "horizon_sessions": horizon,
            "observations": observations,
            "symbols": symbols,
            "cross_sectional_dates": dates,
            "mean_daily_spearman": spearman,
            "positive_day_fraction": positive_fraction,
            "top_minus_bottom_net_return_spread_pct": spread,
            "passed": not failures,
            "failures": failures,
        })
        reasons.extend(f"h{horizon}:{failure}" for failure in failures)

    directional_pass = (
        len(horizon_results) == len(required_horizons)
        and all(row["passed"] for row in horizon_results)
        and not reasons
    )
    return {
        "directional_validation_status": "passed" if directional_pass else "failed_closed",
        "entry_review_eligible": False,
        "entry_review_block_reason": (
            "point_in_time_universe_required"
            if directional_pass else "technical_score_validation_failed"
        ),
        "point_in_time_universe_available": False,
        "survivorship_bias_present": True,
        "required_horizons_sessions": list(required_horizons),
        "thresholds": thresholds,
        "horizon_results": horizon_results,
        "failure_reasons": reasons,
        "policy_note": (
            "All five holdout horizons (1w, 1-2w, 1m, 3m, 6m) must pass the predeclared cross-sectional thresholds. "
            "Even a directional pass cannot enable entry review while validation uses current constituents "
            "rather than a reconstructed point-in-time universe."
        ),
    }


def run_universe_validation(
    *,
    lookback: int = 500,
    min_history: int = 120,
    round_trip_cost_bps: float = 100.0,
    max_symbols: int = 0,
) -> dict:
    universe_path = REPORT_DIR / "regular_common_stocks.csv"
    if not universe_path.is_file():
        raise FileNotFoundError(
            "regular_common_stocks.csv is required; refusing to substitute the top shortlist."
        )
    universe = pd.read_csv(universe_path, dtype={"symbol": "string", "ins_code": "string"})
    if not {"symbol", "ins_code"}.issubset(universe.columns):
        raise ValueError("regular_common_stocks.csv must contain symbol and ins_code")
    universe = universe.dropna(subset=["symbol", "ins_code"]).copy()
    universe["ins_code"] = universe["ins_code"].astype(str).str.strip()
    universe["symbol"] = universe["symbol"].astype(str).str.strip()
    universe = universe[
        universe["ins_code"].str.fullmatch(r"\d+")
        & universe["symbol"].ne("")
    ].drop_duplicates("ins_code", keep="first")
    if max_symbols > 0:
        universe = universe.head(max_symbols)
    instruments = universe[["symbol", "ins_code"]].to_dict("records")

    try:
        corporate_snapshot = get_corporate_action_events()
    except Exception as exc:
        corporate_snapshot = {
            "status": "unavailable",
            "events_by_ins_code": {},
            "errors": [f"{type(exc).__name__}: {exc}"],
        }
    event_index = corporate_snapshot.get("events_by_ins_code", {}) or {}
    market_filter_audit = fetch_market_filter_audit()

    all_rows: list[dict] = []
    instrument_audits: list[dict] = []
    errors: list[dict] = []
    started = time.perf_counter()
    for index, item in enumerate(instruments, start=1):
        symbol, code = item["symbol"], item["ins_code"]
        try:
            raw = get_daily_history(code, pause=0, preserve_invalid=True)
            if raw is None or raw.empty:
                instrument_audits.append({
                    "symbol": symbol, "ins_code": code, "status": "missing_history",
                    "input_rows": 0,
                })
                continue
            raw = raw.tail(lookback).reset_index(drop=True)
            rows, history_audit = score_symbol_history(
                raw, symbol, code,
                min_history=min_history,
                round_trip_cost_bps=round_trip_cost_bps,
                corporate_events=event_index.get(code, {}),
            )
            all_rows.extend(rows)
            instrument_audits.append({
                "symbol": symbol,
                "ins_code": code,
                **history_audit,
                "adjustment_status": history_audit.get("outcome_adjustment_status"),
                "adjustment_verification_status": history_audit.get(
                    "outcome_adjustment_verification_status", "unavailable"
                ),
                "adjustment_event_count": history_audit.get("outcome_adjustment_event_count", 0),
                "predictor_event_regime_count": history_audit.get("predictor_event_regime_count", 0),
                "predictor_temporal_scope": history_audit.get("predictor_temporal_scope"),
            })
        except Exception as exc:
            errors.append({
                "symbol": symbol,
                "ins_code": code,
                "error": f"{type(exc).__name__}: {exc}",
            })
            instrument_audits.append({
                "symbol": symbol, "ins_code": code, "status": "error",
            })
        if index % 20 == 0 or index == len(instruments):
            print(
                "UNIVERSE_VALIDATION_PROGRESS: "
                + json.dumps({
                    "processed": index,
                    "total": len(instruments),
                    "trade_observations": len(all_rows),
                    "errors": len(errors),
                    "elapsed_seconds": round(time.perf_counter() - started, 1),
                }, ensure_ascii=False),
                flush=True,
            )

    trades = pd.DataFrame(all_rows)
    if trades.empty:
        validation = {
            "status": "no_valid_observations",
            "summary": [], "score_buckets": [],
            "audit": {"input_rows": 0, "embargo_verified": False},
        }
    else:
        validation = chronological_holdout_validation(trades)

    validation_audit = validation.get("audit") or {}
    winner_feature_research = summarize_winner_feature_associations(
        trades,
        test_start_signal_date=validation_audit.get("split_signal_date"),
        universe_description=(
            "all regular common stocks in the latest MarketWatch snapshot; "
            "only score-ready observations; current constituents, not point-in-time constituents"
        ),
        required_horizons=DEFAULT_HORIZONS,
    )

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    trades_path = REPORT_DIR / "technical_universe_validation_trades.csv"
    summary_path = REPORT_DIR / "technical_universe_validation_summary.csv"
    buckets_path = REPORT_DIR / "technical_universe_validation_buckets.csv"
    audits_path = REPORT_DIR / "technical_universe_validation_instrument_audit.csv"
    report_path = REPORT_DIR / "technical_universe_validation.json"
    market_filter_path = REPORT_DIR / "market_filter_audit.json"
    winner_features_path = REPORT_DIR / "technical_universe_winner_feature_research.json"
    winner_features_csv_path = REPORT_DIR / "technical_universe_winner_feature_research.csv"

    market_filter_path.write_text(
        json.dumps(market_filter_audit, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    winner_features_path.write_text(
        json.dumps(winner_feature_research, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    pd.DataFrame(winner_feature_research.get("rows", [])).to_csv(
        winner_features_csv_path, index=False, encoding="utf-8-sig"
    )
    trades.to_csv(trades_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(validation.get("summary", [])).to_csv(
        summary_path, index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(validation.get("score_buckets", [])).to_csv(
        buckets_path, index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(instrument_audits).to_csv(
        audits_path, index=False, encoding="utf-8-sig"
    )

    completed = sum(row.get("status") == "completed" for row in instrument_audits)
    report = {
        "status": validation.get("status"),
        "score_under_test": "bullish_technical_strength_score",
        "universe_source": universe_path.name,
        "universe_scope": "all regular common stocks in the latest MarketWatch snapshot",
        "universe_count": len(instruments),
        "instruments_with_completed_history": int(completed),
        "instruments_with_errors": len(errors),
        "trade_observations": int(len(trades)),
        "unique_signal_dates": int(trades["signal_date"].nunique()) if not trades.empty else 0,
        "holdout_validation": validation,
        "winner_feature_research": winner_feature_research,
        "score_governance": evaluate_technical_score_governance(validation),
        "market_filter_audit": market_filter_audit,
        "corporate_action_feed_status": corporate_snapshot.get("status", "unavailable"),
        "corporate_action_adjustments": "provider events/reference-price inference; unverified, not exchange-certified",
        "point_in_time_universe": False,
        "point_in_time_archive_audit": audit_universe_history_archive(REPORT_DIR / "universe_history"),
        "survivorship_bias": "present: current constituents are tested historically; delisted/past constituents are not reconstructed",
        "shortlist_selection_bias": "reduced: all regular current common stocks are included, not only the top-150 shortlist",
        "errors": errors,
        "instrument_audit_file": audits_path.name,
        "files": {
            "trades": trades_path.name,
            "summary": summary_path.name,
            "buckets": buckets_path.name,
            "instrument_audit": audits_path.name,
            "market_filter_audit": market_filter_path.name,
            "winner_feature_research": winner_features_path.name,
            "winner_feature_research_csv": winner_features_csv_path.name,
            "report": report_path.name,
        },
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "interpretation": (
            "Independent full-current-universe diagnostic only. It does not establish a point-in-time unbiased backtest, "
            "probability calibration, or strategy profitability. Keep entry review disabled unless separate governance passes."
        ),
    }
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    print(
        "TECHNICAL_UNIVERSE_VALIDATION: "
        + json.dumps({
            "status": report["status"],
            "universe_count": report["universe_count"],
            "completed": report["instruments_with_completed_history"],
            "observations": report["trade_observations"],
            "winner_feature_research_status": winner_feature_research.get("status"),
            "winner_feature_sufficient_pairs": (
                winner_feature_research.get("audit", {}).get("sufficient_feature_horizon_pairs", 0)
            ),
            "holdout": validation.get("summary", []),
            "point_in_time_universe": False,
            "survivorship_bias": "present",
        }, ensure_ascii=False),
        flush=True,
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lookback", type=int, default=500)
    parser.add_argument("--min-history", type=int, default=120)
    parser.add_argument("--cost-bps", type=float, default=100.0)
    parser.add_argument("--max-symbols", type=int, default=0,
                        help="Test-only cap; zero means every regular common stock.")
    args = parser.parse_args()
    if args.lookback < args.min_history + max(DEFAULT_HORIZONS):
        raise SystemExit("lookback must exceed min-history plus the maximum horizon")
    if args.max_symbols < 0:
        raise SystemExit("max-symbols cannot be negative")
    if not math.isfinite(args.cost_bps) or args.cost_bps < 0:
        raise SystemExit("cost-bps must be finite and non-negative")
    run_universe_validation(
        lookback=args.lookback,
        min_history=args.min_history,
        round_trip_cost_bps=args.cost_bps,
        max_symbols=args.max_symbols,
    )


if __name__ == "__main__":
    main()

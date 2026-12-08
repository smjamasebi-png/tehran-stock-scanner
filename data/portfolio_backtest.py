"""Long-only portfolio simulation for Tehran stock backtest research.

This is a conservative, shortlist-based portfolio approximation. It accepts
bullish cash-equity signals only, prevents overlapping positions in a symbol,
and enforces capital, risk, holding-count, sector and ADV position caps.
It does not model intraday order-book queues, price-limit priority or a
point-in-time full-market universe.
"""
from __future__ import annotations

import math
from collections import Counter

import pandas as pd


REQUIRED_TRADE_COLUMNS = {
    "instrument_type", "direction", "entry_date", "exit_date",
    "entry_open", "staged_exit_date", "staged_exit_status",
    "staged_stop_price", "liquidity_adjusted_gross_return_pct",
    "round_trip_cost_bps", "liquidity_status",
    "liquidity_reference_position_shares", "symbol", "ins_code",
    "horizon_sessions",
}


def _positive(value) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError):
        return None


def _date_int(value) -> int | None:
    try:
        number = int(float(value))
        return number if number > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _equity(cash: float, positions: dict, date: int, close_by_code: dict) -> tuple[float, float]:
    market_value = 0.0
    for code, position in positions.items():
        close = close_by_code.get(code, {}).get(date)
        if close is not None and _positive(close):
            position["last_close"] = float(close)
        mark = _positive(position.get("last_close")) or position["entry_price"]
        remaining_shares = position.get("remaining_shares", position["shares"])
        market_value += remaining_shares * mark
    return cash + market_value, market_value


def simulate_long_only_portfolio(
    trades: pd.DataFrame,
    price_history: dict[str, pd.DataFrame],
    industry_by_ins_code: dict[str, str] | None = None,
    benchmark_history: dict[str, pd.DataFrame] | None = None,
    *,
    starting_capital: float = 100_000_000.0,
    max_positions: int = 5,
    max_position_pct: float = 0.20,
    risk_per_trade_pct: float = 0.01,
    sector_cap_pct: float = 0.40,
) -> dict:
    """Simulate separate 5/10/20-session long-only portfolios.

    Position shares are the minimum of risk-budget sizing, max-position sizing,
    available cash and the existing 1%-of-ADV reference size. Returns use the
    staged OHLC exit return after the existing liquidity audit, less configured
    round-trip costs. The 1%-ADV reference is a size cap, not queue modelling.
    """
    if not math.isfinite(float(starting_capital)) or starting_capital <= 0:
        raise ValueError("starting_capital must be finite and positive")
    if not isinstance(max_positions, int) or max_positions < 1:
        raise ValueError("max_positions must be a positive integer")
    for name, value in (
        ("max_position_pct", max_position_pct),
        ("risk_per_trade_pct", risk_per_trade_pct),
        ("sector_cap_pct", sector_cap_pct),
    ):
        if not math.isfinite(float(value)) or not 0 < float(value) <= 1:
            raise ValueError(f"{name} must be in (0, 1]")

    if trades is None or trades.empty or not REQUIRED_TRADE_COLUMNS.issubset(trades.columns):
        return {
            "status": "missing_trades_or_columns",
            "summary": [],
            "equity_curves": [],
            "trades": [],
            "audit": {"input_rows": 0 if trades is None else int(len(trades))},
        }

    data = trades.copy()
    for col in (
        "entry_date", "staged_exit_date", "entry_open",
        "liquidity_adjusted_gross_return_pct", "round_trip_cost_bps",
        "staged_stop_price", "liquidity_reference_position_shares",
        "horizon_sessions",
    ):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data["ins_code"] = data["ins_code"].astype("string").str.strip()
    data["symbol"] = data["symbol"].astype("string").str.strip()
    data["instrument_type"] = data["instrument_type"].astype("string").str.lower()
    data["direction"] = data["direction"].astype("string").str.lower()
    if "signal_confidence" not in data:
        data["signal_confidence"] = 0.0
    data["signal_confidence"] = pd.to_numeric(data["signal_confidence"], errors="coerce").fillna(0.0)

    # This project models cash-equity purchases. Bearish signals remain useful
    # diagnostics but are never treated as executable short positions.
    eligible = data[
        data["instrument_type"].eq("stock")
        & data["direction"].eq("bullish")
        & data["entry_date"].gt(0)
        & data["staged_exit_date"].gt(data["entry_date"])
        & data["entry_open"].gt(0)
        & data["liquidity_adjusted_gross_return_pct"].notna()
        & data["round_trip_cost_bps"].ge(0)
        & data["staged_stop_price"].gt(0)
        & data["staged_exit_status"].astype("string").eq("completed")
        & data["liquidity_status"].astype("string").eq("audited")
        & data["liquidity_reference_position_shares"].gt(0)
        & data["ins_code"].notna()
        & data["symbol"].notna()
    ].copy()

    industries = {
        str(code).strip(): str(sector).strip()
        for code, sector in (industry_by_ins_code or {}).items()
        if str(code).strip() and str(sector).strip() and str(sector).lower() != "nan"
    }
    eligible["sector"] = eligible["ins_code"].map(industries).fillna("unknown")
    # Keep one highest-confidence signal per symbol/entry date/horizon.
    eligible = eligible.sort_values(
        ["entry_date", "signal_confidence", "symbol"],
        ascending=[True, False, True],
        kind="stable",
    ).drop_duplicates(
        ["ins_code", "entry_date", "horizon_sessions"], keep="first"
    )

    close_by_code = {}
    calendar = set()
    for code, history in (price_history or {}).items():
        if history is None or history.empty or not {"date", "close"}.issubset(history.columns):
            continue
        frame = history[["date", "close"]].copy()
        frame["date"] = pd.to_numeric(frame["date"], errors="coerce")
        frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
        frame = frame.dropna(subset=["date", "close"])
        frame = frame[(frame["date"] > 0) & (frame["close"] > 0)]
        frame["date"] = frame["date"].astype(int)
        frame = frame.sort_values("date").drop_duplicates("date", keep="last")
        close_by_code[str(code).strip()] = dict(zip(frame["date"], frame["close"].astype(float)))
        calendar.update(frame["date"].tolist())

    summary_rows, curve_rows, closed_rows = [], [], []
    audit = {
        "currency_unit": "IRR (rial); 10 rial = 1 toman",
        "starting_capital": float(starting_capital),
        "input_rows": int(len(trades)),
        "eligible_bullish_stock_rows_before_dedup": int(len(data[
            data["instrument_type"].eq("stock") & data["direction"].eq("bullish")
        ])),
        "eligible_rows_after_dedup": int(len(eligible)),
        "bearish_rows_excluded_from_cash_portfolio": int(len(data[
            data["direction"].eq("bearish")
        ])),
        "non_stock_rows_excluded": int(len(data[
            ~data["instrument_type"].eq("stock")
        ])),
        "missing_sector_rows": int(eligible["sector"].eq("unknown").sum()),
        "execution_model": (
            "bullish cash-equity signals only; next-session open entry; dated "
            "liquidity-capped staged fills are replayed as cash flows when the "
            "absolute daily share-capacity contract is present; full round-trip "
            "cost reserve is charged at entry; unfilled residual receives entry "
            "principal only at terminal exit; legacy aggregate-return fallback "
            "is retained; no intraday queue or price-limit fill simulation"
        ),
        "universe_warning": (
            "Current shortlist only; subject to current-selection and survivorship bias."
        ),
        "benchmark_instruments_available": sorted((benchmark_history or {}).keys()),
    }

    for horizon in sorted(eligible["horizon_sessions"].dropna().astype(int).unique()):
        candidates = eligible[eligible["horizon_sessions"].eq(horizon)].copy()
        if candidates.empty:
            continue
        dates = set(calendar)
        dates.update(candidates["entry_date"].astype(int).tolist())
        dates.update(candidates["staged_exit_date"].astype(int).tolist())
        for schedule in candidates.get(
            "liquidity_adjusted_staged_fills", pd.Series(dtype=object)
        ):
            if isinstance(schedule, list):
                dates.update(
                    fill_date for fill in schedule
                    if isinstance(fill, dict)
                    for fill_date in [_date_int(fill.get("date"))]
                    if fill_date is not None
                )
        dates = sorted(dates)
        by_entry = {
            int(date): group.to_dict("records")
            for date, group in candidates.groupby("entry_date", sort=True)
        }

        cash = float(starting_capital)
        positions = {}
        closed = []
        curve = []
        skipped = Counter()
        max_open = 0
        turnover_notional = 0.0
        sector_exposure_peak = {}
        daily_capacity_remaining = {}

        for date in dates:
            # Mark open positions using the adjusted daily close.
            _equity(cash, positions, date, close_by_code)

            # Replay actual staged fills on their own dates. Daily capacity is
            # shared by all stages for the same symbol/session, and is applied
            # to the portfolio's actual share count (not the reference size).
            for code, position in list(positions.items()):
                schedule = position.get("staged_fill_schedule")
                if schedule is not None:
                    for fill in schedule:
                        if _date_int(fill.get("date")) != date:
                            continue
                        price = _positive(fill.get("price"))
                        if price is None:
                            continue
                        capacity_key = (code, date)
                        if capacity_key not in daily_capacity_remaining:
                            daily_capacity_remaining[capacity_key] = max(
                                0.0, float(fill.get("daily_capacity_shares", 0.0) or 0.0)
                            )
                        planned_weight = max(
                            0.0, float(fill.get("planned_weight", 0.0) or 0.0)
                        )
                        planned_shares = position["shares"] * planned_weight
                        filled_shares = min(
                            planned_shares,
                            daily_capacity_remaining[capacity_key],
                            position["remaining_shares"],
                        )
                        if filled_shares <= 0:
                            continue
                        proceeds = filled_shares * price
                        cash += proceeds
                        position["remaining_shares"] -= filled_shares
                        position["realized_exit_proceeds"] += proceeds
                        position["filled_exit_shares"] += filled_shares
                        daily_capacity_remaining[capacity_key] -= filled_shares
                        turnover_notional += proceeds

                if int(position["exit_date"]) != date:
                    continue
                if schedule is not None:
                    # Unfilled shares are conservatively released at entry price:
                    # no profit or loss is credited for an unfilled exit order.
                    residual_shares = max(0.0, position["remaining_shares"])
                    residual_value = residual_shares * position["entry_price"]
                    cash += residual_value
                    position["remaining_shares"] = 0.0
                    exit_value = position["realized_exit_proceeds"] + residual_value
                    net_pnl = exit_value - position["notional"] - position["cost_reserve"]
                    net_return = (
                        net_pnl / position["notional"] * 100.0
                        if position["notional"] > 0 else 0.0
                    )
                    turnover_notional += position["notional"]
                else:
                    net_return = float(position["net_return_pct"])
                    exit_value = position["notional"] * (1.0 + net_return / 100.0)
                    cash += exit_value
                    net_pnl = exit_value - position["notional"]
                    turnover_notional += position["notional"] + exit_value
                row = {
                    **position,
                    "actual_exit_date": date,
                    "exit_value": round(exit_value, 2),
                    "net_pnl": round(net_pnl, 2),
                    "net_return_pct": round(net_return, 4),
                    "status": "closed",
                }
                closed.append(row)
                del positions[code]

            for candidate in by_entry.get(date, []):
                code = str(candidate["ins_code"]).strip()
                if code in positions:
                    skipped["symbol_already_open"] += 1
                    continue
                if len(positions) >= max_positions:
                    skipped["max_positions_reached"] += 1
                    continue
                entry = _positive(candidate.get("entry_open"))
                stop = _positive(candidate.get("staged_stop_price"))
                adv_shares = _positive(candidate.get("liquidity_reference_position_shares"))
                if not entry or not stop or not adv_shares or stop >= entry:
                    skipped["invalid_entry_stop_or_liquidity_cap"] += 1
                    continue
                equity, _ = _equity(cash, positions, date, close_by_code)
                risk_per_share = entry - stop
                risk_budget = equity * risk_per_trade_pct
                risk_shares = risk_budget / risk_per_share
                position_cap_shares = equity * max_position_pct / entry
                schedule = candidate.get("liquidity_adjusted_staged_fills")
                has_staged_contract = (
                    isinstance(schedule, list)
                    and bool(schedule)
                    and all(
                        isinstance(fill, dict)
                        and _date_int(fill.get("date")) is not None
                        and "daily_capacity_shares" in fill
                        for fill in schedule
                    )
                )
                cost_rate = float(candidate["round_trip_cost_bps"]) / 10000.0
                cash_shares = cash / (entry * (1.0 + cost_rate)) if has_staged_contract else cash / entry
                sector = str(candidate.get("sector") or "unknown")
                sector_value = sum(
                    p.get("remaining_shares", p["shares"]) * (_positive(p.get("last_close")) or p["entry_price"])
                    for p in positions.values() if p["sector"] == sector
                )
                sector_capacity = max(0.0, equity * sector_cap_pct - sector_value) / entry
                shares = min(risk_shares, position_cap_shares, cash_shares, adv_shares, sector_capacity)
                if not math.isfinite(shares) or shares <= 0:
                    skipped["capital_or_sector_cap"] += 1
                    continue
                notional = shares * entry
                if notional < 1:
                    skipped["position_too_small"] += 1
                    continue
                cost_reserve = notional * cost_rate if has_staged_contract else 0.0
                cash -= notional + cost_reserve
                raw_net_return = (
                    float(candidate["liquidity_adjusted_gross_return_pct"])
                    - float(candidate["round_trip_cost_bps"]) / 100.0
                )
                net_return = max(-100.0, raw_net_return)
                positions[code] = {
                    "symbol": str(candidate["symbol"]),
                    "ins_code": code,
                    "sector": sector,
                    "horizon_sessions": int(horizon),
                    "entry_date": date,
                    "exit_date": int(candidate["staged_exit_date"]),
                    "entry_price": entry,
                    "shares": float(shares),
                    "remaining_shares": float(shares),
                    "notional": float(notional),
                    "net_return_pct": net_return,
                    "staged_fill_schedule": schedule if has_staged_contract else None,
                    "cost_reserve": float(cost_reserve),
                    "realized_exit_proceeds": 0.0,
                    "filled_exit_shares": 0.0,
                    "net_return_floor_applied": bool(raw_net_return < -100.0),
                    "risk_per_share": float(risk_per_share),
                    "risk_budget": float(risk_budget),
                    "last_close": entry,
                    "signal_confidence": float(candidate.get("signal_confidence", 0.0) or 0.0),
                }
                max_open = max(max_open, len(positions))

            equity, market_value = _equity(cash, positions, date, close_by_code)
            gross_exposure = market_value / equity if equity > 0 else 0.0
            sector_values = {}
            for position in positions.values():
                sector_values[position["sector"]] = sector_values.get(position["sector"], 0.0) + (
                    position.get("remaining_shares", position["shares"]) * (position.get("last_close") or position["entry_price"])
                )
            for sector, value in sector_values.items():
                sector_exposure_peak[sector] = max(
                    sector_exposure_peak.get(sector, 0.0),
                    value / equity if equity > 0 else 0.0,
                )
            curve.append({
                "date": date,
                "cash": round(cash, 2),
                "market_value": round(market_value, 2),
                "equity": round(equity, 2),
                "open_positions": len(positions),
                "gross_exposure_pct": round(gross_exposure * 100, 4),
            })

        # Any still-open positions are marked but not credited as realized returns.
        if positions:
            for code, position in positions.items():
                closed.append({
                    **position,
                    "actual_exit_date": None,
                    "exit_value": None,
                    "net_pnl": None,
                    "status": "open_at_end",
                })
        curve_frame = pd.DataFrame(curve)
        if not curve_frame.empty:
            peak = curve_frame["equity"].cummax()
            curve_frame["drawdown_pct"] = (
                (curve_frame["equity"] / peak - 1.0) * 100.0
            ).round(4)
            first_date = pd.to_datetime(str(int(curve_frame.iloc[0]["date"])), format="%Y%m%d", errors="coerce")
            last_date = pd.to_datetime(str(int(curve_frame.iloc[-1]["date"])), format="%Y%m%d", errors="coerce")
            days = (last_date - first_date).days if pd.notna(first_date) and pd.notna(last_date) else 0
            final_equity = float(curve_frame.iloc[-1]["equity"])
            total_return = (final_equity / starting_capital - 1.0) * 100.0
            cagr = (
                ((final_equity / starting_capital) ** (365.25 / days) - 1.0) * 100.0
                if days > 0 and final_equity > 0 else None
            )
            max_drawdown = float(curve_frame["drawdown_pct"].min())
            avg_exposure = float(curve_frame["gross_exposure_pct"].mean())
        else:
            total_return = cagr = max_drawdown = avg_exposure = None
            final_equity = starting_capital

        benchmark_metrics = {}
        if not curve_frame.empty:
            portfolio_dates = curve_frame[["date"]].copy()
            portfolio_dates["date"] = pd.to_numeric(portfolio_dates["date"], errors="coerce")
            for benchmark_name, benchmark_frame in (benchmark_history or {}).items():
                if (
                    benchmark_frame is None or benchmark_frame.empty
                    or not {"date", "close"}.issubset(benchmark_frame.columns)
                ):
                    benchmark_metrics[benchmark_name] = {"status": "unavailable"}
                    continue
                bench = benchmark_frame[["date", "close"]].copy()
                bench["date"] = pd.to_numeric(bench["date"], errors="coerce")
                bench["close"] = pd.to_numeric(bench["close"], errors="coerce")
                bench = bench.dropna(subset=["date", "close"])
                bench = bench[(bench["date"] > 0) & (bench["close"] > 0)]
                bench["date"] = bench["date"].astype(int)
                bench = bench.sort_values("date").drop_duplicates("date", keep="last")
                if bench.empty:
                    benchmark_metrics[benchmark_name] = {"status": "unavailable"}
                    continue
                aligned = pd.merge_asof(
                    portfolio_dates.sort_values("date"),
                    bench.sort_values("date"),
                    on="date",
                    direction="backward",
                )
                base_close = pd.to_numeric(
                    pd.Series([aligned["close"].iloc[0]]), errors="coerce"
                ).iloc[0]
                if pd.isna(base_close) or base_close <= 0 or aligned["close"].isna().any():
                    benchmark_metrics[benchmark_name] = {
                        "status": "unavailable",
                        "reason": "no_complete_point_in_time_date_alignment",
                    }
                    continue
                benchmark_equity = (
                    pd.to_numeric(aligned["close"], errors="coerce") / float(base_close)
                    * float(starting_capital)
                )
                benchmark_peak = benchmark_equity.cummax()
                benchmark_drawdown = (benchmark_equity / benchmark_peak - 1.0) * 100.0
                bench_final = float(benchmark_equity.iloc[-1])
                bench_total_return = (bench_final / starting_capital - 1.0) * 100.0
                bench_cagr = (
                    ((bench_final / starting_capital) ** (365.25 / days) - 1.0) * 100.0
                    if days > 0 and bench_final > 0 else None
                )
                benchmark_metrics[benchmark_name] = {
                    "status": "available",
                    "total_return_pct": round(bench_total_return, 4),
                    "cagr_pct": round(bench_cagr, 4) if bench_cagr is not None else None,
                    "max_drawdown_pct": round(float(benchmark_drawdown.min()), 4),
                    "final_equity": round(bench_final, 2),
                }
                curve_frame[f"{benchmark_name}_equity"] = benchmark_equity.round(2)
                curve_frame[f"{benchmark_name}_drawdown_pct"] = benchmark_drawdown.round(4)

        realized = [row for row in closed if row["status"] == "closed"]
        returns = [row["net_return_pct"] for row in realized]
        pnls = [float(row["net_pnl"]) for row in realized]
        gains = sum(value for value in pnls if value > 0)
        losses = abs(sum(value for value in pnls if value < 0))
        avg_equity = float(curve_frame["equity"].mean()) if not curve_frame.empty else starting_capital
        summary_rows.append({
            "horizon_sessions": int(horizon),
            "starting_capital": round(starting_capital, 2),
            "final_equity_marked": round(final_equity, 2),
            "total_return_pct": round(total_return, 4) if total_return is not None else None,
            "cagr_pct": round(cagr, 4) if cagr is not None else None,
            "max_drawdown_pct": round(max_drawdown, 4) if max_drawdown is not None else None,
            "closed_positions": len(realized),
            "open_at_end": sum(row["status"] == "open_at_end" for row in closed),
            "win_rate_pct": round(sum(value > 0 for value in pnls) / len(pnls) * 100, 2) if pnls else None,
            "mean_trade_net_return_pct": round(sum(returns) / len(returns), 4) if returns else None,
            "profit_factor": round(gains / losses, 4) if losses > 0 else (None if not gains else "inf"),
            "turnover_pct_of_average_equity": round(turnover_notional / avg_equity * 100, 4) if avg_equity > 0 else None,
            "average_gross_exposure_pct": round(avg_exposure, 4) if avg_exposure is not None else None,
            "max_simultaneous_positions": max_open,
            "peak_sector_exposure_pct": round(max(sector_exposure_peak.values()) * 100, 4) if sector_exposure_peak else 0.0,
            "skipped_candidates": int(sum(skipped.values())),
            "skip_reasons": dict(skipped),
            "benchmark_status": (
                "available" if benchmark_metrics.get("tedpix", {}).get("status") == "available"
                else "unavailable"
            ),
            "tedpix_total_return_pct": benchmark_metrics.get("tedpix", {}).get("total_return_pct"),
            "tedpix_cagr_pct": benchmark_metrics.get("tedpix", {}).get("cagr_pct"),
            "tedpix_max_drawdown_pct": benchmark_metrics.get("tedpix", {}).get("max_drawdown_pct"),
            "excess_return_vs_tedpix_pct": (
                round(total_return - benchmark_metrics["tedpix"]["total_return_pct"], 4)
                if total_return is not None and benchmark_metrics.get("tedpix", {}).get("status") == "available"
                else None
            ),
            "equal_weighted_total_return_pct": benchmark_metrics.get("equal_weighted", {}).get("total_return_pct"),
            "equal_weighted_cagr_pct": benchmark_metrics.get("equal_weighted", {}).get("cagr_pct"),
            "equal_weighted_max_drawdown_pct": benchmark_metrics.get("equal_weighted", {}).get("max_drawdown_pct"),
            "excess_return_vs_equal_weighted_pct": (
                round(total_return - benchmark_metrics["equal_weighted"]["total_return_pct"], 4)
                if total_return is not None and benchmark_metrics.get("equal_weighted", {}).get("status") == "available"
                else None
            ),
            "benchmark_metrics": benchmark_metrics,
            "limitations": (
                "Daily close mark-to-market; dated staged cash flows used only when "
                "absolute daily share-capacity records are present; round-trip costs "
                "reserved at entry; unfilled residual receives entry-price principal "
                "at terminal exit; no price-limit queue simulation; current-shortlist bias."
            ),
        })
        if not curve_frame.empty:
            # The output combines separate 5/10/20-session simulations. Keep the
            # horizon on every row so downstream charts cannot mix the curves.
            curve_frame["horizon_sessions"] = int(horizon)
            curve_rows.extend(curve_frame.to_dict(orient="records"))
        else:
            curve_rows.extend({**row, "horizon_sessions": int(horizon)} for row in curve)
        closed_rows.extend({**row, "horizon_sessions": int(horizon)} for row in closed)

    return {
        "status": "completed" if summary_rows else "no_eligible_bullish_trades",
        "summary": summary_rows,
        "equity_curves": curve_rows,
        "trades": closed_rows,
        "audit": audit,
    }

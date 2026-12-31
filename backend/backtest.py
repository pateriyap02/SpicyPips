"""Causal daily-signal analysis and explicit hypothetical trade accounting."""

from __future__ import annotations

import calendar
from collections import defaultdict
import datetime as dt
import math
import statistics
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

import breakout_algo as algo
from trade_management import BREAKEVEN_RULE_VERSION, ORIGINAL_TARGET_STOP_RULE_VERSION, ENTRY_CAPPED_STOP_RULE_VERSION, halfway_trigger, managed_bar


class AnalysisSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(default=1, ge=1, le=1_000_000, strict=True)
    fee_bps: float = Field(default=0, ge=0, le=1000, allow_inf_nan=False)
    slippage_bps: float = Field(default=0, ge=0, le=1000, allow_inf_nan=False)
    position_mode: Literal["independent_signals", "one_position"] = "independent_signals"
    same_bar_policy: Literal["stop_first", "target_first"] = "stop_first"
    strategy: dict[str, Any] = Field(default_factory=dict)

    @field_validator("strategy")
    @classmethod
    def validate_strategy(cls, overrides):
        defaults = vars(algo.StrategyConfig())
        if overrides.keys() - defaults.keys():
            raise ValueError("Unknown strategy setting.")
        for key, value in overrides.items():
            default = defaults[key]
            if isinstance(default, bool):
                if type(value) is not bool:
                    raise ValueError("Boolean strategy settings must be true or false.")
            elif isinstance(default, int):
                if type(value) is not int or not 0 <= value <= 500:
                    raise ValueError("Integer strategy settings must be between zero and 500.")
            elif isinstance(default, float):
                if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 100:
                    raise ValueError("Invalid numerical strategy setting.")
            elif not isinstance(value, str):
                raise ValueError("Invalid strategy setting.")
        if overrides.get("trend_anchors", defaults["trend_anchors"]) > 30:
            raise ValueError("At most 30 trend anchors are supported.")
        try:
            algo.StrategyConfig(**overrides).validate()
        except algo.AlgoError as exc:
            raise ValueError("Invalid strategy settings.") from exc
        return overrides


class BacktestRequest(AnalysisSettings):
    symbol: str = Field(min_length=1, max_length=32, pattern=r"^[A-Z0-9&._-]+$")
    years: Literal[1, 2, 3, 5] = 2

    @field_validator("symbol", mode="before")
    @classmethod
    def normalize_symbol(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


def analysis_dates(years: int, current: dt.datetime | None = None):
    end = algo.completed_date(None, dt.time(15, 45), current=current)
    start = end.replace(year=end.year - years,
                        day=min(end.day, calendar.monthrange(end.year - years, end.month)[1]))
    return start, end


def warmup_bars(cfg: algo.StrategyConfig):
    return cfg.reference_lookback + max(cfg.atr_period, cfg.comparison_period) + 2 * cfg.swing_bars + cfg.min_touch_gap


def history_start(start: dt.date, cfg: algo.StrategyConfig):
    # Extra calendar allowance covers weekends/holidays. Actual warm-up is
    # checked against returned bars; a recent listing never gets invented data.
    return start - dt.timedelta(days=math.ceil(warmup_bars(cfg) * 7 / 5) + 90)


def all_signals(bars, instrument, cfg, start, end):
    engine = algo.Strategy(bars, float(instrument["tick_size"]), cfg)
    signals = []
    for i in range(warmup_bars(cfg), len(bars)):
        if not start <= bars[i].date <= end:
            continue
        for setup in engine.setups(i):
            signal = algo.make_signal(engine, instrument, i, setup, include_outcome=False)
            if signal is not None:
                signals.append((i, signal))
                break  # Existing strategy priority: one actionable setup per candle.
    return signals


def simulate_trade(bars, index, signal, request, tick, *, management_rule_version=BREAKEVEN_RULE_VERSION):
    stop = float(signal.get("initial_stop_loss", signal["Stop loss"]))
    target = float(signal.get("initial_target_price", signal["Target price"]))
    enabled = request.strategy.get("breakeven_at_half_target", True)
    shift_enabled = request.strategy.get("target_shift_after_first_target", False)
    signal_extension = signal.get("extension_target_price")
    trade = {"symbol": request.symbol, "signal_date": signal["signal_date"],
             "scenario": signal["scenario"], "signal_price": float(signal["Entry price"]),
             "stop_loss": stop, "target": target, "effective_target": target,
             "signal_reward_risk": signal["risk_reward"],
             "quantity": request.quantity, "status": "pending", "skip_reason": None,
             "entry_date": None, "entry_price": None, "exit_date": None, "exit_price": None,
             "exit_reason": None, "ambiguous": False, "overlaps_prior_trade": False,
             "planned_reward_risk": None, "risk_amount": None, "gross_pnl": None,
             "fees": None, "net_pnl": None, "realized_r": None, "net_r": None,
             "return_pct": None, "holding_sessions": None, "holding_days": None,
             "mark_date": None, "mark_price": None, "unrealized_gross_pnl": None,
             "initial_stop_loss": stop, "effective_stop_loss": stop,
             "breakeven_enabled": enabled, "breakeven_trigger_price": None,
             "breakeven_activated": False, "breakeven_activated_date": None,
             "breakeven_activation_at_open": False, "target_shift_enabled": shift_enabled,
             "target_shift_activated": False, "target_shift_activated_date": None,
             "target_shift_activation_at_open": False, "extension_target": None,
             "original_target_stop_activated": False,
             "original_target_exit_activated": False,
             "stop_adjustments": [],
             "management_rule_version": management_rule_version,
             "signal": {k: v for k, v in signal.items()
                        if k not in {"instrument_token", "observed_outcome", "outcome_date"}}}
    next_index = next((j for j in range(index + 1, len(bars)) if bars[j].volume > 0), None)
    if next_index is None:
        return trade, None, None
    entry = algo.round_tick(bars[next_index].open * (1 + request.slippage_bps / 10000), tick, upwards=True)
    if not stop < entry < target:
        trade.update(status="skipped", skip_reason="next_open_outside_stop_target")
        return trade, next_index, None
    risk = (entry - stop) * request.quantity
    candidate = float(signal_extension) if signal_extension is not None else None
    if candidate is None or candidate <= target:
        candidate = entry + 2 * (entry - stop)
    extension_target = algo.round_tick(candidate, tick, upwards=True) if shift_enabled and candidate > target else None
    trade.update(status="open", entry_date=bars[next_index].date.isoformat(), entry_price=entry,
                 planned_reward_risk=(target - entry) / (entry - stop), risk_amount=risk)
    trade["extension_target"] = extension_target
    trigger = halfway_trigger(entry, target, tick) if enabled else None
    trade["breakeven_trigger_price"] = trigger
    for j in range(next_index, len(bars)):
        c = bars[j]
        if c.volume <= 0:
            continue
        outcome = managed_bar(c, entry, stop, target, trigger,
                              armed=trade["breakeven_activated"], policy=request.same_bar_policy,
                              extension_target=extension_target,
                              target_shift_armed=trade["target_shift_activated"],
                              protect_original_target=management_rule_version == ORIGINAL_TARGET_STOP_RULE_VERSION,
                              original_target_return_exit=management_rule_version in {BREAKEVEN_RULE_VERSION, ENTRY_CAPPED_STOP_RULE_VERSION},
                              extension_trigger_fraction=.8 if management_rule_version == BREAKEVEN_RULE_VERSION else 1,
                              original_target_reached=trade['original_target_exit_activated'])
        trade["ambiguous"] |= outcome["ambiguous"]
        trade["effective_stop_loss"] = outcome["effective_stop_loss"]
        trade["effective_target"] = outcome["effective_target"]
        trade["original_target_stop_activated"] = outcome["original_target_stop_activated"]
        trade["original_target_exit_activated"] = outcome["original_target_exit_activated"]
        trade['target_shift_trigger_price'] = outcome['target_shift_trigger_price']
        trade["stop_adjustments"].extend({**change, "date": c.date.isoformat(),
            "ambiguous": outcome["ambiguous"]} for change in outcome["stop_adjustments"])
        if outcome["activated_now"]:
            trade.update(breakeven_activated=True, breakeven_activated_date=c.date.isoformat(),
                         breakeven_activation_at_open=outcome["activation_at_open"])
        if outcome["target_shift_activated_now"]:
            trade.update(target_shift_activated=True,
                         target_shift_activated_date=c.date.isoformat(),
                         target_shift_activation_at_open=outcome["target_shift_at_open"])
        if outcome["exit_price"] is None:
            continue
        raw_exit, reason = outcome["exit_price"], outcome["exit_reason"]
        exit_price = max(tick, algo.round_tick(raw_exit * (1 - request.slippage_bps / 10000), tick))
        gross = (exit_price - entry) * request.quantity
        fees = (entry + exit_price) * request.quantity * request.fee_bps / 10000
        trade.update(status="closed", exit_date=c.date.isoformat(), exit_price=exit_price,
                     exit_reason=reason, gross_pnl=gross, fees=fees,
                     net_pnl=gross - fees, realized_r=gross / risk, net_r=(gross - fees) / risk,
                     return_pct=(gross - fees) / (entry * request.quantity) * 100,
                     holding_sessions=j - next_index + 1,
                     holding_days=(c.date - bars[next_index].date).days)
        return trade, next_index, j
    mark = bars[-1]
    trade.update(mark_date=mark.date.isoformat(), mark_price=mark.close,
                 unrealized_gross_pnl=(mark.close - entry) * request.quantity,
                 holding_sessions=len(bars) - next_index,
                 holding_days=(mark.date - bars[next_index].date).days)
    return trade, next_index, len(bars) - 1


def average(values):
    return statistics.mean(values) if values else None


def realized_curve(trades):
    by_date = defaultdict(float)
    for trade in trades:
        if trade["status"] == "closed":
            by_date[trade["exit_date"]] += trade["net_pnl"]
    cumulative = peak = 0.0
    curve = []
    for date, pnl in sorted(by_date.items()):
        cumulative += pnl
        peak = max(peak, cumulative)
        curve.append({"date": date, "net_pnl": pnl, "cumulative_net_pnl": cumulative,
                      "drawdown": peak - cumulative})
    return curve


def metrics(trades):
    closed = [t for t in trades if t["status"] == "closed"]
    entered = [t for t in trades if t["status"] in {"closed", "open"}]
    wins = [t["net_pnl"] for t in closed if t["net_pnl"] > 1e-9]
    losses = [-t["net_pnl"] for t in closed if t["net_pnl"] < -1e-9]
    profit, loss = sum(wins), sum(losses)
    avg_win, avg_loss = average(wins), average(losses)
    curve = realized_curve(trades)
    return {"signals": len(trades), "entered_trades": len(entered), "closed_trades": len(closed),
            "open_trades": sum(t["status"] == "open" for t in trades),
            "pending_signals": sum(t["status"] == "pending" for t in trades),
            "skipped_signals": sum(t["status"] == "skipped" for t in trades),
            "winning_trades": len(wins), "losing_trades": len(losses),
            "breakeven_trades": len(closed) - len(wins) - len(losses),
            "breakeven_stop_exits": sum("breakeven" in (t.get("exit_reason") or "") for t in closed),
            "breakeven_stop_activations": sum(bool(t.get("breakeven_activated")) for t in entered),
            "target_shift_activations": sum(bool(t.get("target_shift_activated")) for t in entered),
            "original_target_stop_exits": sum("original_target_" in (t.get("exit_reason") or "") for t in closed),
            "win_rate_pct": 100 * len(wins) / len(closed) if closed else None,
            "win_loss_count_ratio": len(wins) / len(losses) if losses else None,
            "gross_pnl": sum(t["gross_pnl"] for t in closed),
            "fees": sum(t["fees"] for t in closed), "net_pnl": sum(t["net_pnl"] for t in closed),
            "gross_profit": profit, "gross_loss": loss,
            "profit_factor": profit / loss if loss else None,
            "average_win": avg_win, "average_loss": avg_loss,
            "payoff_ratio": avg_win / avg_loss if avg_win is not None and avg_loss else None,
            "average_signal_reward_risk": average([t["signal_reward_risk"] for t in trades]),
            "average_planned_reward_risk": average([t["planned_reward_risk"] for t in entered]),
            "expectancy_net_r": average([t["net_r"] for t in closed]),
            "total_net_r": sum(t["net_r"] for t in closed),
            "average_trade_return_pct": average([t["return_pct"] for t in closed]),
            "average_holding_sessions": average([t["holding_sessions"] for t in closed]),
            "maximum_realized_drawdown": max((p["drawdown"] for p in curve), default=0),
            "best_trade_net_pnl": max((t["net_pnl"] for t in closed), default=None),
            "worst_trade_net_pnl": min((t["net_pnl"] for t in closed), default=None),
            "ambiguous_closed_trades": sum(t["ambiguous"] for t in closed),
            "overlapping_trades": sum(t["overlaps_prior_trade"] for t in entered),
            "unrealized_gross_pnl": sum(t["unrealized_gross_pnl"] for t in trades if t["status"] == "open")}


def grouped_metrics(trades, key):
    groups = defaultdict(list)
    for trade in trades:
        value = key(trade)
        if value is not None:
            groups[value].append(trade)
    return {name: metrics(rows) for name, rows in sorted(groups.items())}


def rounded(value):
    if isinstance(value, float):
        return round(value, 6) if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return value


def analyze(bars, instrument, request, start, end, *, signals=None,
            management_rule_version=BREAKEVEN_RULE_VERSION):
    # Truncate even when a caller provides a cache containing later prices.
    bars = [b for b in bars if b.date <= end]
    cfg = algo.StrategyConfig(**request.strategy)
    signals = all_signals(bars, instrument, cfg, start, end) if signals is None else [(i, s) for i, s in signals if start <= bars[i].date <= end]
    trades = []
    occupied_until = -1
    for index, signal in signals:
        trade, entry_index, exit_index = simulate_trade(bars, index, signal, request, float(instrument["tick_size"]),
                                                     management_rule_version=management_rule_version)
        if trade["status"] in {"closed", "open"}:
            if entry_index <= occupied_until:
                if request.position_mode == "one_position":
                    trade.update(status="skipped", skip_reason="prior_position_open")
                    for key in ("entry_date", "entry_price", "exit_date", "exit_price", "exit_reason",
                                "planned_reward_risk", "risk_amount", "gross_pnl", "fees", "net_pnl",
                                "realized_r", "net_r", "return_pct", "holding_sessions", "holding_days",
                                "mark_date", "mark_price", "unrealized_gross_pnl"):
                        trade[key] = None
                    trade.update(ambiguous=False, effective_stop_loss=trade["initial_stop_loss"],
                                 effective_target=trade["target"], extension_target=None,
                                 breakeven_trigger_price=None, breakeven_activated=False,
                                 breakeven_activated_date=None, breakeven_activation_at_open=False,
                                 target_shift_activated=False, target_shift_activated_date=None,
                                 target_shift_activation_at_open=False,
                                 original_target_stop_activated=False,
                                 original_target_exit_activated=False,
                                 stop_adjustments=[])
                else:
                    trade["overlaps_prior_trade"] = True
            if trade["status"] in {"closed", "open"}:
                occupied_until = max(occupied_until, exit_index)
        trades.append(trade)
    eligible = [b for i, b in enumerate(bars) if i >= warmup_bars(cfg) and start <= b.date <= end]
    warnings = []
    if not eligible or eligible[0].date > start + dt.timedelta(days=7):
        warnings.append("Early history does not have enough indicator warm-up; analysis begins at the first eligible candle.")
    if request.fee_bps == 0 and request.slippage_bps == 0:
        warnings.append("Fees and slippage are zero; reported results do not estimate real trading costs.")
    return rounded({"management_rule_version": management_rule_version, "target_extension_trigger_fraction": .8 if management_rule_version == BREAKEVEN_RULE_VERSION else 1, "symbol": request.symbol, "company_name": instrument.get("company_name", ""),
        "period": {"years": request.years, "from": start.isoformat(), "through": end.isoformat(),
                   "history_from": bars[0].date.isoformat() if bars else None,
                   "history_through": bars[-1].date.isoformat() if bars else None,
                   "first_eligible_session": eligible[0].date.isoformat() if eligible else None,
                   "eligible_sessions": len(eligible), "downloaded_candles": len(bars),
                   "required_warmup_bars": warmup_bars(cfg)},
        "settings": {"strategy": vars(cfg), "execution": request.model_dump(exclude={"symbol", "years", "strategy"})},
        "assumptions": ["Long-only daily strategy; one preferred setup per stock per signal candle, using the existing setup priority.",
            "Signals use only data available at that completed close. Entry is the next traded session open, adjusted for slippage.",
            ("At 50% of the actual entry-to-target distance, move stop to the actual entry price; the original risk basis stays fixed." if cfg.breakeven_at_half_target else "The halfway break-even adjustment is disabled."),
            (("At 80% of the original entry-to-target distance, extend to the next resistance identified at signal time, or 2R from entry if none exists." if management_rule_version == BREAKEVEN_RULE_VERSION else "When the first target is reached, extend to the next eligible resistance or 2R.") if cfg.target_shift_after_first_target else "Target shifting is disabled; the first target closes the trade."),
            ("On target extension, enable a separate return-to-original-target exit. The stop stays at the initial level or at entry only when the halfway break-even rule activates; it never rises above entry. Only after the original target is reached, exit on a return to that level before the extended target; gaps fill at the open, then fees and adverse slippage apply. Initial risk and planned reward/risk stay fixed." if management_rule_version == BREAKEVEN_RULE_VERSION else "Saved legacy management rules: target extension does not move the stop to the original target."),
            "Skip entries outside the initial stop and target. No forced exit at the analysis end.",
            "Break-even is before fees and adverse fill adjustments. Gaps below the moved stop can still lose money.",
            "Stops gap-fill at the open; targets receive no positive gap improvement. Exit slippage is adverse on all fills.",
            "Compare open-low-high-close and open-high-low-close paths for daily trigger/stop/target order. Different outcomes use the requested adverse/favorable same-bar policy and remain flagged, without using future prices.",
            "Fixed share quantity; fee_bps applies separately to entry and exit notional. Fees are an estimate, not a broker tax calculation.",
            "Independent signals may overlap. Results are trade statistics, not capital-constrained or compounded portfolio returns.",
            "Open and pending trades are excluded from closed-trade metrics. Drawdown uses daily realized P&L only, not mark-to-market equity.",
            "Uses the current shortlisted instrument and Kite prices as supplied; no historical index membership, delisted stocks, dividends, or separate corporate-action adjustments.",
            "Monthly and yearly metrics group closed trades by exit date; setup metrics include open and skipped signals.",
            "Undefined ratios (including profit factor with no losses) are null, never infinity."],
        "warnings": warnings, "summary": metrics(trades),
        "by_setup": grouped_metrics(trades, lambda t: t["scenario"]),
        "by_month": grouped_metrics(trades, lambda t: t["exit_date"][:7] if t["status"] == "closed" else None),
        "by_year": grouped_metrics(trades, lambda t: t["exit_date"][:4] if t["status"] == "closed" else None),
        "realized_pnl_curve": realized_curve(trades), "trades": trades})

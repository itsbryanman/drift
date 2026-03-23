import json
import logging
import numpy as np
from datetime import datetime
from engine.kelly import kelly_criterion
from intelligence.ai_probability import _heuristic_estimate
from db.database import (
    get_resolved_markets,
    insert_signal,
    insert_backtest_result,
    insert_backtest_summary,
    clear_backtest_data,
    set_resolved_markets_pre_resolution_price,
)
from config import BACKTEST_BANKROLL, MIN_MISPRICING_SCORE

logger = logging.getLogger(__name__)

BASELINE_MARKET_PROB = 0.50


def _resolve_outcome(market: dict) -> str | None:
    """
    Determine the resolved outcome of a market.
    Returns 'YES' if the first outcome (index 0) won, 'NO' if the second (index 1) won.
    """
    outcome = market.get("resolution_outcome") or market.get("outcome")
    if not outcome:
        return None

    outcome_prices = market.get("outcome_prices") or market.get("outcomePrices", "[]")
    if isinstance(outcome_prices, str):
        try:
            prices = json.loads(outcome_prices)
        except (json.JSONDecodeError, TypeError):
            prices = []
    else:
        prices = outcome_prices

    if prices and len(prices) >= 2:
        try:
            p0 = float(prices[0])
            p1 = float(prices[1])
            if p0 >= 0.99 and p1 <= 0.01:
                return "YES"
            if p0 <= 0.01 and p1 >= 0.99:
                return "NO"
        except (TypeError, ValueError):
            pass

    outcome_lower = str(outcome).strip().lower()
    if outcome_lower in ("yes", "true"):
        return "YES"
    if outcome_lower in ("no", "false"):
        return "NO"
    return None


async def run_backtest(max_markets: int = 200) -> dict:
    """
    Run an AI-only backtest on resolved markets.

    The baseline assumes an uninformative prior of 0.50 for every resolved market.
    Signals fire when the heuristic AI estimate differs from that 0.50 baseline by at
    least MIN_MISPRICING_SCORE. Smart-money flow remains a live-mode confirmation layer
    and is not required for this offline backtest.
    """
    logger.info("=" * 60)
    logger.info("STARTING AI-ONLY BACKTEST")
    logger.info("=" * 60)

    await clear_backtest_data()
    await set_resolved_markets_pre_resolution_price(BASELINE_MARKET_PROB)

    markets = await get_resolved_markets(limit=max_markets)
    logger.info(f"Loaded {len(markets)} resolved markets")

    if not markets:
        logger.error("No resolved markets found. Run seed_data.py first.")
        return {}

    bankroll = BACKTEST_BANKROLL
    cumulative_pnl = 0.0
    results = []
    pnl_series = []
    peak_bankroll = bankroll

    signals_generated = 0
    correct_signals = 0
    total_pnl = 0.0
    edges = []

    for i, market in enumerate(markets):
        question = market.get("question", "")
        condition_id = market.get("condition_id", "")
        resolved_outcome = _resolve_outcome(market)

        if not resolved_outcome:
            continue

        market_prob = BASELINE_MARKET_PROB
        ai_estimate = _heuristic_estimate(question, market_prob, condition_id)
        ai_prob = ai_estimate["ai_probability"]
        mispricing = ai_estimate["mispricing_score"]

        if abs(mispricing) < MIN_MISPRICING_SCORE:
            continue

        direction = "YES" if mispricing > 0 else "NO"
        kelly_size = (
            kelly_criterion(ai_prob, market_prob)
            if direction == "YES"
            else kelly_criterion(1 - ai_prob, 1 - market_prob)
        )

        if kelly_size <= 0:
            continue

        signals_generated += 1

        signal = {
            "condition_id": condition_id,
            "market_question": question,
            "signal_direction": direction,
            "ai_mispricing": round(mispricing, 4),
            "flow_conviction": 0.0,
            "combined_score": round(abs(mispricing), 4),
            "kelly_size": round(kelly_size, 6),
        }
        await insert_signal(signal)

        entry_price = market_prob if direction == "YES" else 1 - market_prob
        correct = direction == resolved_outcome
        exit_price = 1.0 if correct else 0.0
        position_size = kelly_size * bankroll
        pnl = (exit_price - entry_price) * position_size

        cumulative_pnl += pnl
        bankroll += pnl
        total_pnl += pnl
        peak_bankroll = max(peak_bankroll, bankroll)

        if correct:
            correct_signals += 1
            edges.append(abs(mispricing))

        pnl_series.append(cumulative_pnl)

        result = {
            "condition_id": condition_id,
            "market_question": question,
            "signal_direction": direction,
            "entry_price": round(entry_price, 4),
            "exit_price": exit_price,
            "kelly_size": round(kelly_size, 6),
            "pnl": round(pnl, 2),
            "cumulative_pnl": round(cumulative_pnl, 2),
            "resolved_outcome": resolved_outcome,
            "correct": correct,
        }
        await insert_backtest_result(result)
        results.append(result)

        logger.info(
            f"[{i+1}/{len(markets)}] {question[:60]}... | {direction} | "
            f"{'WIN' if correct else 'LOSS'} | PnL: ${pnl:+.2f}"
        )

    if signals_generated == 0:
        logger.warning("No signals were generated during backtest")
        summary = {
            "total_signals": 0,
            "correct_signals": 0,
            "hit_rate": 0.0,
            "total_pnl": 0.0,
            "roi_pct": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown": 0.0,
            "avg_edge": 0.0,
        }
    else:
        hit_rate = correct_signals / signals_generated
        roi_pct = (total_pnl / BACKTEST_BANKROLL) * 100

        returns = []
        for result in results:
            if result["kelly_size"] > 0:
                returns.append(result["pnl"] / (result["kelly_size"] * BACKTEST_BANKROLL))

        sharpe = (
            (np.mean(returns) / np.std(returns)) * np.sqrt(len(returns))
            if len(returns) > 1 and np.std(returns) > 0
            else 0.0
        )

        max_dd = 0.0
        peak = 0.0
        for pnl_value in pnl_series:
            peak = max(peak, pnl_value)
            max_dd = max(max_dd, peak - pnl_value)

        avg_edge = np.mean(edges) if edges else 0.0

        summary = {
            "total_signals": signals_generated,
            "correct_signals": correct_signals,
            "hit_rate": round(hit_rate, 4),
            "total_pnl": round(total_pnl, 2),
            "roi_pct": round(roi_pct, 2),
            "sharpe_ratio": round(float(sharpe), 4),
            "max_drawdown": round((max_dd / BACKTEST_BANKROLL) * 100, 2),
            "avg_edge": round(float(avg_edge), 4),
            "final_bankroll": round(bankroll, 2),
        }

    await insert_backtest_summary(summary)

    logger.info("=" * 60)
    logger.info("AI-ONLY BACKTEST COMPLETE")
    logger.info("=" * 60)
    logger.info(f"Markets analyzed: {len(markets)}")
    logger.info(f"Signals generated: {summary['total_signals']}")
    logger.info(f"Correct: {summary['correct_signals']}")
    logger.info(f"Hit rate: {summary.get('hit_rate', 0):.1%}")
    logger.info(f"Total PnL: ${summary['total_pnl']:+,.2f}")
    logger.info(f"ROI: {summary['roi_pct']:+.1f}%")
    logger.info(f"Sharpe ratio: {summary['sharpe_ratio']:.2f}")
    logger.info(f"Max drawdown: {summary['max_drawdown']:.1f}%")

    return {
        "summary": summary,
        "trades": results,
        "config": {
            "mode": "ai_only_baseline",
            "initial_bankroll": BACKTEST_BANKROLL,
            "baseline_market_probability": BASELINE_MARKET_PROB,
            "min_mispricing_score": MIN_MISPRICING_SCORE,
        },
        "run_at": datetime.now().isoformat(),
    }

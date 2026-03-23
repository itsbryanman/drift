import json
import logging
from datetime import datetime, timedelta
from intelligence.ai_probability import estimate_probability
from intelligence.smart_money import compute_flow_signal, compute_flow_signal_from_trades
from engine.kelly import kelly_criterion
from db.database import insert_signal, get_smart_wallets
from config import MIN_MISPRICING_SCORE, MIN_FLOW_CONVICTION

logger = logging.getLogger(__name__)


def _extract_market_probability(market: dict) -> float:
    try:
        pre_resolution_price = market.get("pre_resolution_price")
        if pre_resolution_price is not None:
            price = float(pre_resolution_price)
            return max(0.01, min(0.99, price))
    except (TypeError, ValueError):
        pass

    outcome_prices = market.get("outcome_prices") or market.get("outcomePrices", "[]")
    if isinstance(outcome_prices, str):
        try:
            prices = json.loads(outcome_prices)
        except (json.JSONDecodeError, TypeError):
            prices = []
    else:
        prices = outcome_prices

    if prices and len(prices) >= 1:
        try:
            return float(prices[0])
        except (TypeError, ValueError):
            pass

    return 0.5


def _reference_date_for_market(market: dict) -> str | None:
    end_date = market.get("end_date") or market.get("endDate")
    if not end_date or not (market.get("resolved") or market.get("closed")):
        return None

    try:
        end_dt = datetime.fromisoformat(str(end_date).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None

    return (end_dt - timedelta(days=7)).strftime("%Y-%m-%d")


async def generate_signal(market: dict, smart_wallets: list = None, use_trades: bool = False) -> dict | None:
    """
    Generate a trading signal for a single market by fusing AI estimate + smart money flow.

    Args:
        market: Market dict with condition_id, question, description, outcome_prices, etc.
        smart_wallets: Pre-fetched list of smart wallet dicts (optimization to avoid re-fetching)
        use_trades: If True, use trade-based flow (for backtest on resolved markets)

    Returns:
        Signal dict if convergence criteria met, None otherwise.
    """
    condition_id = market.get("condition_id") or market.get("conditionId", "")
    question = market.get("question", "")
    description = market.get("description", "")
    end_date = market.get("end_date") or market.get("endDate")

    market_prob = _extract_market_probability(market)

    if market_prob <= 0.01 or market_prob >= 0.99:
        return None  # Skip markets with extreme odds (already resolved in practice)

    # Step 1: AI probability estimation
    ai_estimate = await estimate_probability(
        market_question=question,
        market_description=description,
        current_odds=market_prob,
        condition_id=condition_id,
        reference_date=_reference_date_for_market(market),
    )

    ai_prob = ai_estimate["ai_probability"]
    mispricing = ai_estimate["mispricing_score"]  # Signed: positive = YES underpriced

    # Step 2: Smart money flow
    if use_trades:
        flow = await compute_flow_signal_from_trades(condition_id, smart_wallets)
    else:
        flow = await compute_flow_signal(condition_id, smart_wallets)

    flow_direction = flow["direction"]
    flow_conviction = flow["conviction"]

    # Step 3: Check convergence
    abs_mispricing = abs(mispricing)

    if abs_mispricing < MIN_MISPRICING_SCORE:
        logger.debug(f"Skip {question[:40]}: mispricing {abs_mispricing:.3f} < {MIN_MISPRICING_SCORE}")
        return None

    if flow_conviction < MIN_FLOW_CONVICTION:
        logger.debug(f"Skip {question[:40]}: flow conviction {flow_conviction:.3f} < {MIN_FLOW_CONVICTION}")
        return None

    # Determine AI direction
    ai_direction = "YES" if mispricing > 0 else "NO"

    # Check if AI and smart money agree
    if flow_direction == "NONE":
        logger.debug(f"Skip {question[:40]}: no smart money flow")
        return None

    if ai_direction != flow_direction:
        logger.debug(f"Skip {question[:40]}: AI says {ai_direction}, flow says {flow_direction}")
        return None

    # CONVERGENCE! Both signals agree.
    signal_direction = ai_direction
    combined_score = (abs_mispricing * 0.5) + (flow_conviction * 0.5)

    # Kelly sizing
    if signal_direction == "YES":
        kelly_size = kelly_criterion(ai_prob, market_prob)
    else:
        kelly_size = kelly_criterion(1 - ai_prob, 1 - market_prob)

    signal = {
        "condition_id": condition_id,
        "market_question": question,
        "signal_direction": signal_direction,
        "ai_probability": ai_prob,
        "market_probability": market_prob,
        "ai_mispricing": round(mispricing, 4),
        "flow_conviction": flow_conviction,
        "flow_wallet_count": flow["wallet_count"],
        "combined_score": round(combined_score, 4),
        "kelly_size": round(kelly_size, 6),
        "reasoning": ai_estimate.get("reasoning", ""),
    }

    await insert_signal(signal)

    logger.info(
        f"SIGNAL: {signal_direction} on '{question[:50]}' | "
        f"mispricing={mispricing:+.3f} | flow={flow_conviction:.3f} | "
        f"combined={combined_score:.3f} | kelly={kelly_size:.4f}"
    )

    return signal


async def generate_all_signals(markets: list, smart_wallets: list = None, use_trades: bool = False) -> list:
    """
    Generate signals for a list of markets.
    Returns sorted list of signals by combined_score descending.
    """
    if smart_wallets is None:
        smart_wallets = await get_smart_wallets()

    signals = []
    for i, market in enumerate(markets):
        question = market.get("question", "unknown")
        logger.info(f"[{i+1}/{len(markets)}] Processing: {question[:60]}...")

        try:
            signal = await generate_signal(market, smart_wallets, use_trades)
            if signal:
                signals.append(signal)
        except Exception as e:
            logger.error(f"Error generating signal for {question[:40]}: {e}")
            continue

    signals.sort(key=lambda s: s["combined_score"], reverse=True)
    logger.info(f"Generated {len(signals)} signals from {len(markets)} markets")
    return signals

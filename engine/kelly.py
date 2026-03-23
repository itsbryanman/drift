from config import KELLY_FRACTION


def kelly_criterion(estimated_prob: float, market_odds: float, kelly_fraction: float = KELLY_FRACTION) -> float:
    """
    Compute fractional Kelly criterion bet size.

    Args:
        estimated_prob: Our estimated probability of the event (0-1)
        market_odds: Current market price / implied probability (0-1)
        kelly_fraction: Fraction of full Kelly to use (default 0.25 for conservative sizing)

    Returns:
        Recommended position size as fraction of bankroll (0 to 0.15)
    """
    if market_odds <= 0 or market_odds >= 1:
        return 0.0

    if estimated_prob <= 0 or estimated_prob >= 1:
        return 0.0

    # Net odds received: if market says 0.60, buying YES at 0.60
    # means you get 1/0.60 - 1 = 0.667 net return if you win
    b = (1.0 / market_odds) - 1.0

    if b <= 0:
        return 0.0

    # Full Kelly: f = (p * (b + 1) - 1) / b
    f = (estimated_prob * (b + 1) - 1) / b

    # Apply fractional Kelly
    f = f * kelly_fraction

    # Clamp to [0, 0.15] — never more than 15% of bankroll
    f = max(0.0, min(0.15, f))

    return round(f, 6)


def compute_edge(estimated_prob: float, market_odds: float) -> float:
    """
    Compute the expected edge (expected value per dollar risked).

    Edge = estimated_prob * payout - 1
    Where payout = 1 / market_odds
    """
    if market_odds <= 0 or market_odds >= 1:
        return 0.0

    payout = 1.0 / market_odds
    edge = estimated_prob * payout - 1.0
    return round(edge, 6)

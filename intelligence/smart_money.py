import asyncio
import logging
from data.wallets import (
    fetch_leaderboard,
    fetch_wallet_positions,
    fetch_wallet_activity,
    fetch_market_positions,
    fetch_market_trades,
)
from db.database import (
    insert_wallet,
    insert_wallet_positions_batch,
    get_smart_wallets,
    get_wallet_positions_for_market,
)
from config import (
    LEADERBOARD_TOP_N,
    MIN_WALLET_MARKETS_TRADED,
    MIN_WALLET_WIN_RATE,
    API_DELAY,
)

logger = logging.getLogger(__name__)


async def identify_smart_money() -> list:
    """
    Identify smart money wallets from the Polymarket leaderboard.
    1. Fetch top wallets
    2. Compute win rates from resolved position data
    3. Filter by accuracy thresholds
    4. Store qualified wallets in DB
    """
    logger.info("Fetching leaderboard data...")
    leaderboard = await fetch_leaderboard(top_n=LEADERBOARD_TOP_N)

    if not leaderboard:
        logger.warning("No leaderboard data returned")
        return []

    qualified_wallets = []

    for i, entry in enumerate(leaderboard):
        address = entry.get("proxyWallet") or entry.get("address", "")
        if not address:
            continue

        pseudonym = entry.get("userName") or entry.get("pseudonym") or entry.get("name", f"Wallet_{i}")
        profit = float(entry.get("pnl") or entry.get("profit", 0) or 0)
        volume = float(entry.get("vol") or entry.get("volume", 0) or 0)
        markets_traded = int(entry.get("marketsTraded", 0) or 0)
        rank = int(entry.get("rank", i + 1) or i + 1)

        # Fetch positions to compute win rate
        try:
            positions = await fetch_wallet_positions(address)
            await asyncio.sleep(API_DELAY)
        except Exception as e:
            logger.error(f"Error fetching positions for {address[:10]}: {e}")
            positions = []

        # Compute win rate from resolved positions
        # Positions with redeemable=True or curPrice=0 with non-zero cashPnl are resolved
        resolved_positions = [
            p for p in positions
            if p.get("redeemable") or p.get("resolved")
            or (float(p.get("curPrice", -1) or -1) == 0 and float(p.get("cashPnl", 0) or 0) != 0)
        ]

        # Also count all positions as markets traded
        markets_traded = max(markets_traded, len(positions))

        if resolved_positions:
            profitable = sum(
                1 for p in resolved_positions
                if float(p.get("cashPnl", 0) or p.get("pnl", 0) or 0) > 0
            )
            win_rate = profitable / len(resolved_positions)
        elif markets_traded >= MIN_WALLET_MARKETS_TRADED:
            # If we can't get position-level data, estimate from leaderboard stats
            # Top leaderboard wallets with high profit/volume ratio tend to have good accuracy
            if volume > 0 and profit > 0:
                win_rate = min(0.55 + (profit / volume) * 2, 0.85)
            else:
                win_rate = 0.50
        else:
            win_rate = 0.50

        wallet_data = {
            "address": address,
            "pseudonym": pseudonym,
            "total_profit": profit,
            "total_volume": volume,
            "markets_traded": markets_traded,
            "win_rate": round(win_rate, 4),
            "leaderboard_rank": rank,
        }

        # Store all wallets in DB
        await insert_wallet(wallet_data)

        # Filter for smart money criteria
        if markets_traded >= MIN_WALLET_MARKETS_TRADED and win_rate >= MIN_WALLET_WIN_RATE:
            qualified_wallets.append(wallet_data)
            logger.info(
                f"  Smart money: {pseudonym} | rank={rank} | "
                f"profit=${profit:,.0f} | win_rate={win_rate:.1%} | "
                f"markets={markets_traded}"
            )

    logger.info(f"Identified {len(qualified_wallets)} smart money wallets out of {len(leaderboard)}")
    return qualified_wallets


async def compute_flow_signal(condition_id: str, smart_wallets: list = None) -> dict:
    """
    Compute smart money flow signal for a specific market.
    Checks how many smart money wallets are positioned and on which side.
    """
    if smart_wallets is None:
        smart_wallets = await get_smart_wallets(MIN_WALLET_WIN_RATE, MIN_WALLET_MARKETS_TRADED)

    if not smart_wallets:
        return {
            "direction": "NONE",
            "conviction": 0.0,
            "wallet_count": 0,
            "total_smart_size": 0.0,
            "wallets": [],
        }

    smart_addresses = {w["address"]: w for w in smart_wallets}

    # Strategy 1: Check market-level positions
    market_positions = await fetch_market_positions(condition_id)
    await asyncio.sleep(API_DELAY)

    yes_size = 0.0
    no_size = 0.0
    yes_weighted = 0.0
    no_weighted = 0.0
    positioned_wallets = []

    for pos in market_positions:
        user = pos.get("proxyWallet") or pos.get("user") or pos.get("address", "")
        if user not in smart_addresses:
            continue

        wallet_info = smart_addresses[user]
        size = abs(float(pos.get("size", 0) or 0))
        outcome_index = int(pos.get("outcomeIndex", 0) or 0)
        win_rate = wallet_info.get("win_rate", 0.5)

        if size <= 0:
            continue

        if outcome_index == 0:  # YES
            yes_size += size
            yes_weighted += size * win_rate
            side = "YES"
        else:  # NO
            no_size += size
            no_weighted += size * win_rate
            side = "NO"

        positioned_wallets.append({
            "address": user,
            "side": side,
            "size": size,
            "win_rate": win_rate,
            "pseudonym": wallet_info.get("pseudonym", ""),
        })

    total_weighted = yes_weighted + no_weighted
    wallet_count = len(positioned_wallets)

    if wallet_count == 0 or total_weighted == 0:
        return {
            "direction": "NONE",
            "conviction": 0.0,
            "wallet_count": 0,
            "total_smart_size": 0.0,
            "wallets": [],
        }

    if yes_weighted > no_weighted:
        direction = "YES"
        conviction = yes_weighted / total_weighted
    else:
        direction = "NO"
        conviction = no_weighted / total_weighted

    # Scale conviction by number of wallets (more agreement = higher conviction)
    # At least 2 wallets needed for decent conviction
    wallet_factor = min(wallet_count / 5.0, 1.0)
    conviction = conviction * wallet_factor

    return {
        "direction": direction,
        "conviction": round(min(conviction, 1.0), 4),
        "wallet_count": wallet_count,
        "total_smart_size": round(yes_size + no_size, 2),
        "wallets": positioned_wallets,
    }


async def compute_flow_signal_from_trades(condition_id: str, smart_wallets: list = None) -> dict:
    """
    Compute smart money flow from trade history (for backtest on resolved markets).
    Uses trade data to determine which side smart money was on.
    """
    if smart_wallets is None:
        smart_wallets = await get_smart_wallets(MIN_WALLET_WIN_RATE, MIN_WALLET_MARKETS_TRADED)

    if not smart_wallets:
        return {
            "direction": "NONE",
            "conviction": 0.0,
            "wallet_count": 0,
            "total_smart_size": 0.0,
            "wallets": [],
        }

    smart_addresses = {w["address"]: w for w in smart_wallets}

    # Fetch trades for this market
    trades = await fetch_market_trades(condition_id)
    await asyncio.sleep(API_DELAY)

    yes_size = 0.0
    no_size = 0.0
    yes_weighted = 0.0
    no_weighted = 0.0
    wallet_sides = {}

    for trade in trades:
        user = (
            trade.get("proxyWallet", "")
            or trade.get("maker", "")
            or trade.get("taker", "")
            or trade.get("user", "")
        )
        if user not in smart_addresses:
            continue

        wallet_info = smart_addresses[user]
        size = abs(float(trade.get("size", 0) or trade.get("usdcSize", 0) or 0))
        win_rate = wallet_info.get("win_rate", 0.5)

        # Determine side from trade
        outcome_index = trade.get("outcomeIndex", trade.get("outcome_index"))
        side_str = trade.get("side", "").upper()

        if outcome_index is not None:
            is_yes = int(outcome_index) == 0
        elif "YES" in side_str or "BUY" in side_str:
            is_yes = True
        else:
            is_yes = False

        if is_yes:
            yes_size += size
            yes_weighted += size * win_rate
        else:
            no_size += size
            no_weighted += size * win_rate

        if user not in wallet_sides:
            wallet_sides[user] = {
                "address": user,
                "yes_size": 0,
                "no_size": 0,
                "win_rate": win_rate,
                "pseudonym": wallet_info.get("pseudonym", ""),
            }
        if is_yes:
            wallet_sides[user]["yes_size"] += size
        else:
            wallet_sides[user]["no_size"] += size

    positioned_wallets = []
    for addr, info in wallet_sides.items():
        if info["yes_size"] > info["no_size"]:
            side = "YES"
            size = info["yes_size"]
        else:
            side = "NO"
            size = info["no_size"]
        positioned_wallets.append({
            "address": addr,
            "side": side,
            "size": size,
            "win_rate": info["win_rate"],
            "pseudonym": info["pseudonym"],
        })

    total_weighted = yes_weighted + no_weighted
    wallet_count = len(positioned_wallets)

    if wallet_count == 0 or total_weighted == 0:
        return {
            "direction": "NONE",
            "conviction": 0.0,
            "wallet_count": 0,
            "total_smart_size": 0.0,
            "wallets": [],
        }

    if yes_weighted > no_weighted:
        direction = "YES"
        conviction = yes_weighted / total_weighted
    else:
        direction = "NO"
        conviction = no_weighted / total_weighted

    wallet_factor = min(wallet_count / 5.0, 1.0)
    conviction = conviction * wallet_factor

    return {
        "direction": direction,
        "conviction": round(min(conviction, 1.0), 4),
        "wallet_count": wallet_count,
        "total_smart_size": round(yes_size + no_size, 2),
        "wallets": positioned_wallets,
    }

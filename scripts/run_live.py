#!/usr/bin/env python3
"""Run live signal generation and start the dashboard server."""

import asyncio
import sys
import os
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.database import init_db, get_active_markets
from data.markets import fetch_active_markets
from intelligence.smart_money import identify_smart_money
from engine.signals import generate_all_signals

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


async def run_signal_generation():
    """Run signal generation on active markets."""
    logger.info("=" * 50)
    logger.info("DRIFT — Live Signal Generation")
    logger.info("=" * 50)

    await init_db()

    # Refresh active markets
    logger.info("\n[1/3] Fetching active markets...")
    markets = await fetch_active_markets(limit=100)
    logger.info(f"Loaded {len(markets)} active markets")

    # Refresh smart money wallets
    logger.info("\n[2/3] Identifying smart money wallets...")
    smart_wallets = await identify_smart_money()
    logger.info(f"Found {len(smart_wallets)} smart money wallets")

    # Generate signals
    logger.info("\n[3/3] Generating signals...")
    active_db = await get_active_markets(limit=100)
    signals = await generate_all_signals(active_db, smart_wallets, use_trades=False)

    # Print opportunity table
    print("\n" + "=" * 100)
    print("LIVE SIGNAL TABLE")
    print("=" * 100)
    print(f"{'Market':<50} {'Dir':>4} {'AI%':>6} {'Mkt%':>6} {'Edge':>7} {'Flow':>6} {'Score':>6} {'Kelly':>7}")
    print("-" * 100)

    for s in signals:
        question = s["market_question"][:48]
        print(
            f"{question:<50} {s['signal_direction']:>4} "
            f"{s['ai_probability']:>5.1%} {s['market_probability']:>5.1%} "
            f"{s['ai_mispricing']:>+6.1%} {s['flow_conviction']:>5.3f} "
            f"{s['combined_score']:>5.3f} {s['kelly_size']:>6.4f}"
        )

    if not signals:
        print("  No convergent signals found at this time.")

    print("=" * 100)
    print(f"Total signals: {len(signals)}")

    return signals


async def main():
    # First run signal generation
    await run_signal_generation()

    # Then start the API server
    logger.info("\nStarting API server...")
    import uvicorn
    from api.server import app

    config = uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info")
    server = uvicorn.Server(config)
    await server.serve()


if __name__ == "__main__":
    asyncio.run(main())

#!/usr/bin/env python3
"""Seed the database with market data and smart money wallet info."""

import asyncio
import sys
import os
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.database import init_db, insert_markets_batch
from data.markets import fetch_resolved_markets, fetch_active_markets
from intelligence.smart_money import identify_smart_money

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


async def main():
    logger.info("=" * 50)
    logger.info("DRIFT — Data Seeding")
    logger.info("=" * 50)

    # Step 1: Initialize database
    logger.info("\n[1/4] Initializing database...")
    await init_db()
    logger.info("Database initialized.")

    # Step 2: Fetch resolved markets (for backtest)
    logger.info("\n[2/4] Fetching resolved markets...")
    resolved = await fetch_resolved_markets(limit=500)
    logger.info(f"Fetched {len(resolved)} resolved markets")

    # Store in DB
    await insert_markets_batch(resolved)
    logger.info(f"Stored {len(resolved)} resolved markets in DB")

    # Step 3: Fetch active markets
    logger.info("\n[3/4] Fetching active markets...")
    active = await fetch_active_markets(limit=200)
    logger.info(f"Fetched {len(active)} active markets")

    await insert_markets_batch(active)
    logger.info(f"Stored {len(active)} active markets in DB")

    # Step 4: Identify smart money wallets
    logger.info("\n[4/4] Identifying smart money wallets...")
    smart_wallets = await identify_smart_money()
    logger.info(f"Identified {len(smart_wallets)} qualified smart money wallets")

    # Summary
    logger.info("\n" + "=" * 50)
    logger.info("SEEDING COMPLETE")
    logger.info("=" * 50)
    logger.info(f"  Resolved markets: {len(resolved)}")
    logger.info(f"  Active markets:   {len(active)}")
    logger.info(f"  Smart wallets:    {len(smart_wallets)}")
    logger.info("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())

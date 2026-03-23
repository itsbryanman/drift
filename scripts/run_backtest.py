#!/usr/bin/env python3
"""Run the full backtest on resolved markets."""

import asyncio
import sys
import os
import json
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.database import init_db
from engine.backtest import run_backtest

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


async def main():
    max_markets = 554
    if len(sys.argv) > 1:
        try:
            max_markets = int(sys.argv[1])
        except ValueError:
            pass

    logger.info("=" * 50)
    logger.info("DRIFT — Backtest Runner")
    logger.info(f"Max markets: {max_markets}")
    logger.info("=" * 50)

    await init_db()

    report = await run_backtest(max_markets=max_markets)

    if not report:
        logger.error("Backtest produced no results. Make sure to run seed_data.py first.")
        return

    # Export report
    results_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
    os.makedirs(results_dir, exist_ok=True)
    report_path = os.path.join(results_dir, "backtest_report.json")

    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, default=str)

    logger.info(f"\nReport exported to: {report_path}")

    # Print summary table
    summary = report.get("summary", {})
    print("\n" + "=" * 50)
    print("BACKTEST RESULTS")
    print("=" * 50)
    print(f"  Total Signals:    {summary.get('total_signals', 0)}")
    print(f"  Correct:          {summary.get('correct_signals', 0)}")
    print(f"  Hit Rate:         {summary.get('hit_rate', 0):.1%}")
    print(f"  Total PnL:        ${summary.get('total_pnl', 0):+,.2f}")
    print(f"  ROI:              {summary.get('roi_pct', 0):+.1f}%")
    print(f"  Sharpe Ratio:     {summary.get('sharpe_ratio', 0):.2f}")
    print(f"  Max Drawdown:     {summary.get('max_drawdown', 0):.1f}%")
    print(f"  Avg Edge:         {summary.get('avg_edge', 0):.4f}")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())

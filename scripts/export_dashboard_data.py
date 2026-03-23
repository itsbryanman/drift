#!/usr/bin/env python3
"""Export backtest results and signals as static JSON for the dashboard."""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.database import (
    get_backtest_summary,
    get_backtest_results,
    get_signals,
    get_tracked_wallets,
)


async def main():
    output_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "dashboard",
        "data",
    )
    os.makedirs(output_dir, exist_ok=True)

    summary = await get_backtest_summary()
    trades = await get_backtest_results()
    signals = await get_signals(limit=1000)
    wallets = await get_tracked_wallets()

    with open(os.path.join(output_dir, "backtest_summary.json"), "w") as f:
        json.dump(summary or {}, f, indent=2, default=str)

    with open(os.path.join(output_dir, "backtest_trades.json"), "w") as f:
        json.dump(trades or [], f, indent=2, default=str)

    with open(os.path.join(output_dir, "signals.json"), "w") as f:
        json.dump(signals or [], f, indent=2, default=str)

    with open(os.path.join(output_dir, "wallets.json"), "w") as f:
        json.dump(wallets or [], f, indent=2, default=str)

    print(
        f"Exported {len(trades or [])} trades, {len(signals or [])} signals, "
        f"{len(wallets or [])} wallets to {output_dir}"
    )


if __name__ == "__main__":
    asyncio.run(main())

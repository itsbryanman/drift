import json
import os
import sqlite3
from config import DB_PATH

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def _connect():
    db = sqlite3.connect(DB_PATH, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def _ensure_column(db, table: str, column: str, definition: str):
    columns = db.execute(f"PRAGMA table_info({table})").fetchall()
    existing = {col[1] for col in columns}
    if column not in existing:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


MARKET_UPSERT_SQL = """INSERT INTO markets
    (id, condition_id, question, slug, description, outcome_prices,
     clob_token_ids, volume, liquidity, closed, resolved,
     resolution_outcome, pre_resolution_price, start_date, end_date)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(condition_id) DO UPDATE SET
        id = excluded.id,
        question = excluded.question,
        slug = excluded.slug,
        description = excluded.description,
        outcome_prices = excluded.outcome_prices,
        clob_token_ids = excluded.clob_token_ids,
        volume = excluded.volume,
        liquidity = excluded.liquidity,
        closed = excluded.closed,
        resolved = excluded.resolved,
        resolution_outcome = excluded.resolution_outcome,
        pre_resolution_price = COALESCE(excluded.pre_resolution_price, markets.pre_resolution_price),
        start_date = excluded.start_date,
        end_date = excluded.end_date
"""


async def _run_write(fn):
    return fn()


async def _run_fetchall(query: str, params=()):
    with _connect() as db:
        cursor = db.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]


async def _run_fetchone(query: str, params=()):
    with _connect() as db:
        cursor = db.execute(query, params)
        row = cursor.fetchone()
        return dict(row) if row else None


async def init_db():
    """Create tables from schema.sql."""
    with open(SCHEMA_PATH) as f:
        schema = f.read()

    with sqlite3.connect(DB_PATH, timeout=30) as db:
        db.executescript(schema)
        _ensure_column(db, "markets", "pre_resolution_price", "REAL")
        db.commit()


async def get_db():
    """Return a raw sqlite3 connection for one-off scripts."""
    return _connect()


async def insert_market(market: dict):
    def _insert():
        with _connect() as db:
            db.execute(
                MARKET_UPSERT_SQL,
                (
                    market.get("id"),
                    market.get("conditionId") or market.get("condition_id"),
                    market.get("question"),
                    market.get("slug"),
                    market.get("description", ""),
                    market.get("outcomePrices") if isinstance(market.get("outcomePrices"), str)
                        else json.dumps(market.get("outcomePrices", "[]")),
                    market.get("clobTokenIds") if isinstance(market.get("clobTokenIds"), str)
                        else json.dumps(market.get("clobTokenIds", "[]")),
                    float(market.get("volume", 0) or 0),
                    float(market.get("liquidity", 0) or 0),
                    1 if market.get("closed") else 0,
                    1 if market.get("resolved") else 0,
                    market.get("outcome") or market.get("resolution_outcome"),
                    market.get("pre_resolution_price"),
                    market.get("startDate") or market.get("start_date"),
                    market.get("endDate") or market.get("end_date"),
                ),
            )
            db.commit()

    await _run_write(_insert)


async def insert_markets_batch(markets: list):
    def _insert():
        with _connect() as db:
            for market in markets:
                db.execute(
                    MARKET_UPSERT_SQL,
                    (
                        market.get("id"),
                        market.get("conditionId") or market.get("condition_id"),
                        market.get("question"),
                        market.get("slug"),
                        market.get("description", ""),
                        market.get("outcomePrices") if isinstance(market.get("outcomePrices"), str)
                            else json.dumps(market.get("outcomePrices", "[]")),
                        market.get("clobTokenIds") if isinstance(market.get("clobTokenIds"), str)
                            else json.dumps(market.get("clobTokenIds", "[]")),
                        float(market.get("volume", 0) or 0),
                        float(market.get("liquidity", 0) or 0),
                        1 if market.get("closed") else 0,
                        1 if market.get("resolved") else 0,
                        market.get("outcome") or market.get("resolution_outcome"),
                        market.get("pre_resolution_price"),
                        market.get("startDate") or market.get("start_date"),
                        market.get("endDate") or market.get("end_date"),
                    ),
                )
            db.commit()

    await _run_write(_insert)


async def insert_wallet(wallet: dict):
    def _insert():
        with _connect() as db:
            db.execute(
                """INSERT OR REPLACE INTO wallets
                (address, pseudonym, total_profit, total_volume, markets_traded,
                 win_rate, leaderboard_rank)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    wallet.get("address") or wallet.get("proxyWallet"),
                    wallet.get("pseudonym") or wallet.get("name"),
                    float(wallet.get("total_profit") or wallet.get("profit", 0) or 0),
                    float(wallet.get("total_volume") or wallet.get("volume", 0) or 0),
                    int(wallet.get("markets_traded") or wallet.get("marketsTraded", 0) or 0),
                    float(wallet.get("win_rate", 0) or 0),
                    int(wallet.get("leaderboard_rank") or wallet.get("rank", 0) or 0),
                ),
            )
            db.commit()

    await _run_write(_insert)


async def insert_wallet_position(position: dict):
    def _insert():
        with _connect() as db:
            db.execute(
                """INSERT INTO wallet_positions
                (wallet_address, condition_id, outcome_index, side, size, avg_price, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    position.get("wallet_address"),
                    position.get("condition_id") or position.get("conditionId"),
                    position.get("outcome_index") or position.get("outcomeIndex", 0),
                    position.get("side"),
                    float(position.get("size", 0) or 0),
                    float(position.get("avg_price") or position.get("avgPrice", 0) or 0),
                    position.get("timestamp"),
                ),
            )
            db.commit()

    await _run_write(_insert)


async def insert_wallet_positions_batch(positions: list):
    def _insert():
        with _connect() as db:
            for position in positions:
                db.execute(
                    """INSERT INTO wallet_positions
                    (wallet_address, condition_id, outcome_index, side, size, avg_price, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        position.get("wallet_address"),
                        position.get("condition_id") or position.get("conditionId"),
                        position.get("outcome_index") or position.get("outcomeIndex", 0),
                        position.get("side"),
                        float(position.get("size", 0) or 0),
                        float(position.get("avg_price") or position.get("avgPrice", 0) or 0),
                        position.get("timestamp"),
                    ),
                )
            db.commit()

    await _run_write(_insert)


async def insert_ai_estimate(estimate: dict):
    def _insert():
        with _connect() as db:
            db.execute(
                """INSERT INTO ai_estimates
                (condition_id, market_question, ai_probability, market_probability,
                 mispricing_score, reasoning)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    estimate["condition_id"],
                    estimate.get("market_question", ""),
                    estimate["ai_probability"],
                    estimate["market_probability"],
                    estimate["mispricing_score"],
                    estimate.get("reasoning", ""),
                ),
            )
            db.commit()

    await _run_write(_insert)


async def insert_signal(signal: dict):
    def _insert():
        with _connect() as db:
            db.execute(
                """INSERT INTO signals
                (condition_id, market_question, signal_direction, ai_mispricing,
                 flow_conviction, combined_score, kelly_size)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    signal["condition_id"],
                    signal.get("market_question", ""),
                    signal["signal_direction"],
                    signal["ai_mispricing"],
                    signal["flow_conviction"],
                    signal["combined_score"],
                    signal["kelly_size"],
                ),
            )
            db.commit()

    await _run_write(_insert)


async def insert_backtest_result(result: dict):
    def _insert():
        with _connect() as db:
            db.execute(
                """INSERT INTO backtest_results
                (condition_id, market_question, signal_direction, entry_price,
                 exit_price, kelly_size, pnl, cumulative_pnl, resolved_outcome, correct)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    result["condition_id"],
                    result.get("market_question", ""),
                    result["signal_direction"],
                    result["entry_price"],
                    result["exit_price"],
                    result["kelly_size"],
                    result["pnl"],
                    result["cumulative_pnl"],
                    result["resolved_outcome"],
                    1 if result["correct"] else 0,
                ),
            )
            db.commit()

    await _run_write(_insert)


async def insert_backtest_summary(summary: dict):
    def _insert():
        with _connect() as db:
            db.execute(
                """INSERT INTO backtest_summary
                (total_signals, correct_signals, hit_rate, total_pnl, roi_pct,
                 sharpe_ratio, max_drawdown, avg_edge)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    summary["total_signals"],
                    summary["correct_signals"],
                    summary["hit_rate"],
                    summary["total_pnl"],
                    summary["roi_pct"],
                    summary["sharpe_ratio"],
                    summary["max_drawdown"],
                    summary["avg_edge"],
                ),
            )
            db.commit()

    await _run_write(_insert)


async def get_resolved_markets(limit=500):
    markets = await _run_fetchall(
        """SELECT * FROM markets WHERE resolved = 1 AND resolution_outcome IS NOT NULL
        ORDER BY volume DESC"""
    )
    return markets[:limit]


async def get_active_markets(limit=200):
    return await _run_fetchall(
        "SELECT * FROM markets WHERE closed = 0 ORDER BY volume DESC LIMIT ?",
        (limit,),
    )


async def get_tracked_wallets():
    return await _run_fetchall("SELECT * FROM wallets ORDER BY total_profit DESC")


async def get_smart_wallets(min_win_rate=0.60, min_markets=20):
    return await _run_fetchall(
        """SELECT * FROM wallets
        WHERE win_rate >= ? AND markets_traded >= ?
        ORDER BY total_profit DESC""",
        (min_win_rate, min_markets),
    )


async def get_wallet_positions_for_market(condition_id: str):
    return await _run_fetchall(
        "SELECT * FROM wallet_positions WHERE condition_id = ?",
        (condition_id,),
    )


async def get_signals(limit=100):
    return await _run_fetchall(
        "SELECT * FROM signals ORDER BY combined_score DESC LIMIT ?",
        (limit,),
    )


async def get_backtest_results():
    return await _run_fetchall("SELECT * FROM backtest_results ORDER BY id ASC")


async def get_backtest_summary():
    return await _run_fetchone("SELECT * FROM backtest_summary ORDER BY id DESC LIMIT 1")


async def clear_backtest_data():
    def _clear():
        with _connect() as db:
            db.execute("DELETE FROM backtest_results")
            db.execute("DELETE FROM backtest_summary")
            db.execute("DELETE FROM signals")
            db.execute("DELETE FROM ai_estimates")
            db.commit()

    await _run_write(_clear)


async def update_market_pre_resolution_price(condition_id: str, price: float):
    def _update():
        with _connect() as db:
            db.execute(
                "UPDATE markets SET pre_resolution_price = ? WHERE condition_id = ?",
                (float(price), condition_id),
            )
            db.commit()

    await _run_write(_update)


async def set_resolved_markets_pre_resolution_price(price: float = 0.5):
    def _update():
        with _connect() as db:
            db.execute(
                "UPDATE markets SET pre_resolution_price = ? WHERE resolved = 1",
                (float(price),),
            )
            db.commit()

    await _run_write(_update)

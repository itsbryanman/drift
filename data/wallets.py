import httpx
import json
import os
import asyncio
import logging
import subprocess
from urllib.parse import urlencode
from config import DATA_API, API_DELAY, CACHE_DIR

logger = logging.getLogger(__name__)

os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_path(name: str) -> str:
    return os.path.join(CACHE_DIR, f"{name}.json")


def _load_cache(name: str):
    path = _cache_path(name)
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def _save_cache(name: str, data):
    path = _cache_path(name)
    with open(path, "w") as f:
        json.dump(data, f)


def _curl_json(url: str, params: dict | None = None):
    full_url = f"{url}?{urlencode(params)}" if params else url
    result = subprocess.run(
        ["curl", "-sS", full_url],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


async def _get_json(url: str, params: dict | None = None):
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.warning(f"httpx GET failed for {url}: {e}; falling back to curl")
        return _curl_json(url, params)


async def fetch_leaderboard(top_n: int = 50, window: str = "all", sort_by: str = "profit") -> list:
    """Fetch top traders from Polymarket leaderboard."""
    cache_key = f"leaderboard_{window}_{sort_by}_{top_n}"
    cached = _load_cache(cache_key)
    if cached:
        logger.info(f"Loaded {len(cached)} wallets from leaderboard cache")
        return cached

    try:
        data = await _get_json(
            f"{DATA_API}/v1/leaderboard",
            {
                "window": window,
                "sortBy": sort_by,
                "limit": top_n,
            },
        )
        if isinstance(data, list):
            wallets = data
        elif isinstance(data, dict):
            wallets = data.get("leaderboard", data.get("data", []))
        else:
            wallets = []

        _save_cache(cache_key, wallets)
        logger.info(f"Fetched {len(wallets)} wallets from leaderboard")
        return wallets
    except Exception as e:
        logger.error(f"Error fetching leaderboard: {e}")
        return []


async def fetch_wallet_positions(wallet_address: str, market: str = None) -> list:
    """Fetch current positions for a wallet."""
    cache_key = f"positions_{wallet_address[:10]}"
    if market:
        cache_key += f"_{market[:10]}"

    cached = _load_cache(cache_key)
    if cached is not None:
        return cached

    params = {"user": wallet_address}
    if market:
        params["market"] = market

    try:
        data = await _get_json(f"{DATA_API}/positions", params=params)
        positions = data if isinstance(data, list) else data.get("positions", data.get("data", []))
        _save_cache(cache_key, positions)
        return positions
    except Exception as e:
        logger.error(f"Error fetching positions for {wallet_address[:10]}...: {e}")
        return []


async def fetch_wallet_activity(wallet_address: str, start_date: str = None) -> list:
    """Fetch trade history for a wallet."""
    cache_key = f"activity_{wallet_address[:10]}"

    cached = _load_cache(cache_key)
    if cached is not None:
        return cached

    params = {"user": wallet_address}
    if start_date:
        params["startDate"] = start_date

    try:
        data = await _get_json(f"{DATA_API}/activity", params=params)
        activity = data if isinstance(data, list) else data.get("activity", data.get("data", []))
        _save_cache(cache_key, activity)
        return activity
    except Exception as e:
        logger.error(f"Error fetching activity for {wallet_address[:10]}...: {e}")
        return []


async def fetch_market_positions(condition_id: str) -> list:
    """Fetch all positions on a specific market."""
    cache_key = f"market_positions_{condition_id[:10]}"

    cached = _load_cache(cache_key)
    if cached is not None:
        return cached

    try:
        data = await _get_json(
            f"{DATA_API}/positions",
            params={"market": condition_id},
        )
        positions = data if isinstance(data, list) else data.get("positions", data.get("data", []))
        _save_cache(cache_key, positions)
        return positions
    except Exception as e:
        logger.error(f"Error fetching market positions for {condition_id[:10]}...: {e}")
        return []


async def fetch_market_trades(condition_id: str) -> list:
    """Fetch all trades on a specific market."""
    cache_key = f"market_trades_{condition_id[:10]}"

    cached = _load_cache(cache_key)
    if cached is not None:
        return cached

    try:
        data = await _get_json(
            f"{DATA_API}/trades",
            params={"market": condition_id},
        )
        trades = data if isinstance(data, list) else data.get("data", data.get("trades", []))
        _save_cache(cache_key, trades)
        return trades
    except Exception as e:
        logger.error(f"Error fetching trades for {condition_id[:10]}...: {e}")
        return []

import httpx
import json
import os
import asyncio
import logging
import subprocess
from datetime import datetime
from urllib.parse import urlencode
from config import GAMMA_API, CLOB_API, API_DELAY, CACHE_DIR

logger = logging.getLogger(__name__)

os.makedirs(CACHE_DIR, exist_ok=True)

_RESOLVED_MARKET_INDEX = None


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


def _coerce_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clamp_probability(value):
    price = _coerce_float(value)
    if price is None:
        return None
    return max(0.01, min(0.99, price))


def _parse_iso_datetime(value: str):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _load_resolved_market_index():
    global _RESOLVED_MARKET_INDEX
    if _RESOLVED_MARKET_INDEX is None:
        cached = _load_cache("resolved_markets") or []
        _RESOLVED_MARKET_INDEX = {
            market.get("conditionId"): market
            for market in cached
            if market.get("conditionId")
        }
    return _RESOLVED_MARKET_INDEX


def get_cached_resolved_market(condition_id: str) -> dict | None:
    if not condition_id:
        return None
    return _load_resolved_market_index().get(condition_id)


def _extract_token_ids(market: dict) -> list:
    token_ids = market.get("clobTokenIds") or market.get("clob_token_ids") or "[]"
    if isinstance(token_ids, str):
        try:
            token_ids = json.loads(token_ids)
        except (json.JSONDecodeError, TypeError):
            token_ids = []
    return token_ids if isinstance(token_ids, list) else []


def _pick_mid_lifecycle_price(points: list, start_date: str = None, end_date: str = None) -> float | None:
    normalized = []
    for point in points or []:
        timestamp = point.get("t", point.get("timestamp"))
        price = point.get("p", point.get("price"))
        price = _clamp_probability(price)
        if timestamp is None or price is None:
            continue
        timestamp = _coerce_float(timestamp)
        if timestamp is None:
            continue
        if timestamp > 10_000_000_000:
            timestamp /= 1000.0
        normalized.append((timestamp, price))

    if not normalized:
        return None

    normalized.sort(key=lambda item: item[0])
    start_dt = _parse_iso_datetime(start_date)
    end_dt = _parse_iso_datetime(end_date)

    if start_dt and end_dt and end_dt > start_dt:
        target_ts = start_dt.timestamp() + ((end_dt.timestamp() - start_dt.timestamp()) * 0.65)
        earlier = [item for item in normalized if item[0] <= target_ts]
        if earlier:
            return earlier[-1][1]
        return min(normalized, key=lambda item: abs(item[0] - target_ts))[1]

    target_index = max(0, min(len(normalized) - 1, int(len(normalized) * 0.65)))
    return normalized[target_index][1]


def derive_pre_resolution_price_from_snapshot(market: dict) -> float | None:
    last_trade_price = _coerce_float(market.get("lastTradePrice"))
    one_day_change = _coerce_float(market.get("oneDayPriceChange"))
    if last_trade_price is None or one_day_change is None:
        return None
    return _clamp_probability(last_trade_price - one_day_change)


def _extract_yes_trade_points(trades: list, market: dict) -> list:
    token_ids = _extract_token_ids(market)
    yes_token_id = str(token_ids[0]) if token_ids else None
    yes_points = []

    for trade in trades or []:
        is_yes = False
        outcome_index = trade.get("outcomeIndex", trade.get("outcome_index"))
        if outcome_index is not None:
            try:
                is_yes = int(outcome_index) == 0
            except (TypeError, ValueError):
                is_yes = False
        elif yes_token_id:
            is_yes = str(trade.get("asset", "")) == yes_token_id

        if not is_yes:
            continue

        yes_points.append(
            {
                "timestamp": trade.get("timestamp"),
                "price": trade.get("price"),
            }
        )

    return yes_points


def parse_market(m: dict) -> dict:
    """Normalize a raw Gamma API market response."""
    outcome_prices = m.get("outcomePrices", "[]")
    if isinstance(outcome_prices, str):
        try:
            outcome_prices = json.loads(outcome_prices)
        except (json.JSONDecodeError, TypeError):
            outcome_prices = []

    clob_token_ids = m.get("clobTokenIds", "[]")
    if isinstance(clob_token_ids, str):
        try:
            clob_token_ids = json.loads(clob_token_ids)
        except (json.JSONDecodeError, TypeError):
            clob_token_ids = []

    # Determine resolution status and outcome
    # Gamma API: umaResolutionStatus == "resolved" means resolved
    # outcomePrices of ["1","0"] means first outcome won, ["0","1"] means second
    is_resolved = False
    resolution_outcome = m.get("outcome")
    uma_status = m.get("umaResolutionStatus", "")

    if uma_status == "resolved" or m.get("resolved"):
        is_resolved = True

    # Parse outcomes list (may be JSON string)
    raw_outcomes = m.get("outcomes", ["Yes", "No"])
    if isinstance(raw_outcomes, str):
        try:
            raw_outcomes = json.loads(raw_outcomes)
        except (json.JSONDecodeError, TypeError):
            raw_outcomes = ["Yes", "No"]
    if not raw_outcomes:
        raw_outcomes = ["Yes", "No"]

    # Infer resolution from outcomePrices if they're exactly 0/1
    if not resolution_outcome and outcome_prices:
        try:
            prices_float = [float(p) for p in outcome_prices]
            if len(prices_float) >= 2:
                if prices_float[0] >= 0.99 and prices_float[1] <= 0.01:
                    is_resolved = True
                    resolution_outcome = raw_outcomes[0] if raw_outcomes else "Yes"
                elif prices_float[0] <= 0.01 and prices_float[1] >= 0.99:
                    is_resolved = True
                    resolution_outcome = raw_outcomes[1] if len(raw_outcomes) > 1 else "No"
        except (ValueError, TypeError):
            pass

    return {
        "id": m.get("id"),
        "conditionId": m.get("conditionId"),
        "question": m.get("question"),
        "slug": m.get("slug"),
        "description": m.get("description", ""),
        "outcomePrices": json.dumps(outcome_prices),
        "clobTokenIds": json.dumps(clob_token_ids),
        "volume": float(m.get("volume", 0) or 0),
        "liquidity": float(m.get("liquidity", 0) or 0),
        "closed": m.get("closed", False),
        "resolved": is_resolved,
        "outcome": resolution_outcome,
        "pre_resolution_price": derive_pre_resolution_price_from_snapshot(m),
        "startDate": m.get("startDate"),
        "endDate": m.get("endDate"),
        "_outcome_prices_list": outcome_prices,
        "_clob_token_ids_list": clob_token_ids,
        "_outcomes": raw_outcomes,
    }


async def fetch_active_markets(limit=200) -> list:
    """Fetch active (open) markets from Gamma API."""
    cached = _load_cache("active_markets")
    if cached:
        logger.info(f"Loaded {len(cached)} active markets from cache")
        return [parse_market(m) for m in cached]

    markets = []
    offset = 0
    page_size = 100

    async with httpx.AsyncClient(timeout=30) as client:
        while len(markets) < limit:
            try:
                batch = await _get_json(
                    f"{GAMMA_API}/markets",
                    {
                        "closed": "false",
                        "limit": page_size,
                        "offset": offset,
                        "order": "volume",
                        "ascending": "false",
                    },
                )
                if not batch:
                    break
                markets.extend(batch)
                offset += page_size
                if len(batch) < page_size:
                    break
                await asyncio.sleep(API_DELAY)
            except Exception as e:
                logger.error(f"Error fetching active markets at offset {offset}: {e}")
                break

    _save_cache("active_markets", markets)
    logger.info(f"Fetched {len(markets)} active markets")
    return [parse_market(m) for m in markets]


async def fetch_resolved_markets(limit=500) -> list:
    """Fetch resolved markets from Gamma API for backtesting."""
    cached = _load_cache("resolved_markets")
    if cached:
        logger.info(f"Loaded {len(cached)} resolved markets from cache")
        return [parse_market(m) for m in cached]

    markets = []
    offset = 0
    page_size = 100

    while len(markets) < limit:
        try:
            batch = await _get_json(
                f"{GAMMA_API}/markets",
                {
                    "closed": "true",
                    "resolved": "true",
                    "limit": page_size,
                    "offset": offset,
                    "order": "volume",
                    "ascending": "false",
                },
            )
            if not batch:
                break
            markets.extend(batch)
            offset += page_size
            logger.info(f"Fetched {len(markets)} resolved markets so far...")
            if len(batch) < page_size:
                break
            await asyncio.sleep(API_DELAY)
        except Exception as e:
            logger.error(f"Error fetching resolved markets at offset {offset}: {e}")
            break

    _save_cache("resolved_markets", markets)
    logger.info(f"Fetched {len(markets)} resolved markets total")
    return [parse_market(m) for m in markets]


async def fetch_market_detail(market_id: str) -> dict | None:
    """Fetch a single market by ID from Gamma API."""
    try:
        return parse_market(await _get_json(f"{GAMMA_API}/markets/{market_id}"))
    except Exception as e:
        logger.error(f"Error fetching market {market_id}: {e}")
        return None


async def fetch_price_history(token_id: str, interval: str = "all") -> list:
    """Fetch price history from CLOB API for a given token_id."""
    cache_key = f"price_history_{token_id}_{interval}"
    cached = _load_cache(cache_key)
    if cached:
        return cached

    try:
        data = await _get_json(
            f"{CLOB_API}/prices-history",
            {
                "market": token_id,
                "interval": interval,
                "fidelity": 60,
            },
        )
        history = data.get("history", data) if isinstance(data, dict) else data
        _save_cache(cache_key, history)
        return history
    except Exception as e:
        logger.error(f"Error fetching price history for {token_id}: {e}")
        return []


async def estimate_pre_resolution_price(market: dict, allow_external: bool = True) -> tuple[float, str]:
    existing = _clamp_probability(market.get("pre_resolution_price"))
    if existing is not None:
        return existing, "existing"

    cached_market = get_cached_resolved_market(market.get("condition_id") or market.get("conditionId")) or {}
    combined_market = {**cached_market, **market}

    if allow_external:
        token_ids = _extract_token_ids(combined_market)
        yes_token_id = token_ids[0] if token_ids else None
        if yes_token_id:
            history = await fetch_price_history(str(yes_token_id))
            history_price = _pick_mid_lifecycle_price(
                history,
                start_date=combined_market.get("start_date") or combined_market.get("startDate"),
                end_date=combined_market.get("end_date") or combined_market.get("endDate"),
            )
            if history_price is not None:
                return history_price, "price_history"

        from data.wallets import fetch_market_trades

        trades = await fetch_market_trades(market.get("condition_id") or market.get("conditionId", ""))
        trade_price = _pick_mid_lifecycle_price(
            _extract_yes_trade_points(trades, combined_market),
            start_date=combined_market.get("start_date") or combined_market.get("startDate"),
            end_date=combined_market.get("end_date") or combined_market.get("endDate"),
        )
        if trade_price is not None:
            return trade_price, "trades"

    snapshot_price = derive_pre_resolution_price_from_snapshot(combined_market)
    if snapshot_price is not None:
        return snapshot_price, "one_day_change"

    return 0.5, "fallback"

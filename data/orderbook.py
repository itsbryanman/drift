import httpx
import logging
from config import CLOB_API

logger = logging.getLogger(__name__)


async def fetch_current_price(token_id: str, side: str = "BUY") -> float | None:
    """Get current price for a token from CLOB API."""
    async with httpx.AsyncClient(timeout=15) as client:
        try:
            resp = await client.get(
                f"{CLOB_API}/price",
                params={"token_id": token_id, "side": side},
            )
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("price", 0))
        except Exception as e:
            logger.error(f"Error fetching price for {token_id}: {e}")
            return None


async def fetch_midpoint(token_id: str) -> float | None:
    """Get midpoint price for a token."""
    async with httpx.AsyncClient(timeout=15) as client:
        try:
            resp = await client.get(
                f"{CLOB_API}/midpoint",
                params={"token_id": token_id},
            )
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("mid", 0))
        except Exception as e:
            logger.error(f"Error fetching midpoint for {token_id}: {e}")
            return None


async def fetch_orderbook(token_id: str) -> dict | None:
    """Get full orderbook for a token."""
    async with httpx.AsyncClient(timeout=15) as client:
        try:
            resp = await client.get(
                f"{CLOB_API}/book",
                params={"token_id": token_id},
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.error(f"Error fetching orderbook for {token_id}: {e}")
            return None


async def fetch_spread(token_id: str) -> dict | None:
    """Compute bid-ask spread from orderbook."""
    book = await fetch_orderbook(token_id)
    if not book:
        return None

    bids = book.get("bids", [])
    asks = book.get("asks", [])

    best_bid = float(bids[0]["price"]) if bids else 0.0
    best_ask = float(asks[0]["price"]) if asks else 1.0
    spread = best_ask - best_bid
    midpoint = (best_bid + best_ask) / 2 if (best_bid + best_ask) > 0 else 0

    return {
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread": spread,
        "midpoint": midpoint,
    }

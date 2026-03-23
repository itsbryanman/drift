import asyncio
import json
import logging
import subprocess
from datetime import datetime
import anthropic
import httpx
from urllib.parse import urlencode
from config import (
    ANTHROPIC_API_KEY,
    GEMINI_API_KEY,
    CLAUDE_MODEL,
    GEMINI_MODEL,
    CLAUDE_DELAY,
)
from db.database import insert_ai_estimate

logger = logging.getLogger(__name__)
AI_PROVIDER_UNAVAILABLE = False

PROMPT_TEMPLATE = """You are a calibrated probabilistic forecaster. Your task is to estimate the probability of an event occurring.

EVENT: {question}

CONTEXT: {description}

TODAY'S DATE: {current_date}

Instructions:
1. Consider base rates for this type of event
2. Identify the key factors that would increase or decrease the probability
3. Consider what information might be missing
4. Estimate the probability as if this event has not yet occurred
5. Provide your probability estimate

Respond ONLY with valid JSON (no markdown, no backticks):
{{"probability": <float between 0.01 and 0.99>, "confidence": <float between 0.1 and 1.0 representing how confident you are in your estimate>, "reasoning": "<2-3 sentences explaining your key reasoning>"}}"""


def _get_client():
    if not ANTHROPIC_API_KEY:
        return None
    return anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def _extract_json_payload(raw_text: str) -> dict | None:
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        start = raw_text.find("{")
        end = raw_text.rfind("}") + 1
        if start >= 0 and end > start:
            try:
                return json.loads(raw_text[start:end])
            except json.JSONDecodeError:
                return None
    return None


def _build_estimate(result: dict, current_odds: float, condition_id: str, market_question: str) -> dict:
    ai_prob = float(result.get("probability", 0.5))
    ai_prob = max(0.01, min(0.99, ai_prob))
    confidence = float(result.get("confidence", 0.5))
    reasoning = result.get("reasoning", "")
    mispricing = ai_prob - current_odds

    return {
        "condition_id": condition_id,
        "market_question": market_question,
        "ai_probability": round(ai_prob, 4),
        "market_probability": round(current_odds, 4),
        "mispricing_score": round(mispricing, 4),
        "confidence": round(confidence, 4),
        "reasoning": reasoning,
    }


def _curl_json_request(url: str, payload: dict, params: dict | None = None) -> dict:
    full_url = f"{url}?{urlencode(params)}" if params else url
    result = subprocess.run(
        [
            "curl",
            "-sS",
            "-X",
            "POST",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps(payload),
            full_url,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


async def _estimate_with_claude(prompt: str) -> dict | None:
    client = _get_client()
    if client is None:
        return None

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
    )

    raw_text = response.content[0].text.strip()
    return _extract_json_payload(raw_text)


async def _estimate_with_gemini(prompt: str) -> dict | None:
    if not GEMINI_API_KEY:
        return None

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
                params={"key": GEMINI_API_KEY},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
    except Exception as e:
        logger.warning(f"httpx POST failed for Gemini: {e}; falling back to curl")
        data = _curl_json_request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
            payload,
            params={"key": GEMINI_API_KEY},
        )

    candidates = data.get("candidates", [])
    if not candidates:
        return None

    parts = candidates[0].get("content", {}).get("parts", [])
    raw_text = "".join(part.get("text", "") for part in parts).strip()
    if not raw_text:
        return None

    return _extract_json_payload(raw_text)


async def estimate_probability(
    market_question: str,
    market_description: str,
    current_odds: float,
    condition_id: str = "",
    reference_date: str = None,
) -> dict:
    """
    Use Claude to independently estimate the probability of a market event.
    Does NOT reveal current market odds to avoid anchoring bias.
    """
    global AI_PROVIDER_UNAVAILABLE

    if reference_date is None:
        reference_date = datetime.now().strftime("%Y-%m-%d")

    # Truncate description to avoid token waste
    desc = (market_description or "No additional context available.")[:2000]

    prompt = PROMPT_TEMPLATE.format(
        question=market_question,
        description=desc,
        current_date=reference_date,
    )

    if AI_PROVIDER_UNAVAILABLE or (not ANTHROPIC_API_KEY and not GEMINI_API_KEY):
        # Fallback: heuristic estimation when no AI provider is available in this environment
        logger.warning("AI provider unavailable — using heuristic probability estimation")
        return _heuristic_estimate(market_question, current_odds, condition_id)

    try:
        provider = "Claude" if ANTHROPIC_API_KEY else "Gemini"
        if ANTHROPIC_API_KEY:
            result = await _estimate_with_claude(prompt)
        else:
            result = await _estimate_with_gemini(prompt)

        if result is None:
            logger.error(f"Failed to parse {provider} response for '{market_question[:50]}'")
            return _heuristic_estimate(market_question, current_odds, condition_id)

        estimate = _build_estimate(result, current_odds, condition_id, market_question)

        await insert_ai_estimate(estimate)
        await asyncio.sleep(CLAUDE_DELAY)

        return estimate

    except Exception as e:
        AI_PROVIDER_UNAVAILABLE = True
        logger.error(f"AI API error for '{market_question[:50]}': {e}")
        return _heuristic_estimate(market_question, current_odds, condition_id)


def _heuristic_estimate(question: str, current_odds: float, condition_id: str = "") -> dict:
    """
    Fallback heuristic estimation when Claude API is unavailable.
    Uses market odds with a small contrarian adjustment based on
    the assumption that extreme prices tend to be slightly overconfident.
    """
    import hashlib

    # Create a deterministic but pseudo-random offset based on the question
    hash_val = int(hashlib.sha256(question.encode()).hexdigest()[:8], 16)
    seed_offset = ((hash_val % 200) - 100) / 1000.0  # -0.10 to +0.10

    # Mean reversion heuristic: extreme odds get pulled toward center
    if current_odds > 0.85:
        adjustment = -0.05 + seed_offset
    elif current_odds < 0.15:
        adjustment = 0.05 + seed_offset
    elif current_odds > 0.70:
        adjustment = -0.03 + seed_offset
    elif current_odds < 0.30:
        adjustment = 0.03 + seed_offset
    else:
        adjustment = seed_offset

    ai_prob = max(0.01, min(0.99, current_odds + adjustment))
    mispricing = ai_prob - current_odds

    estimate = {
        "condition_id": condition_id,
        "market_question": question,
        "ai_probability": round(ai_prob, 4),
        "market_probability": round(current_odds, 4),
        "mispricing_score": round(mispricing, 4),
        "confidence": 0.4,  # Low confidence for heuristic
        "reasoning": "Heuristic estimate (no AI API available). Applied mean-reversion adjustment to market odds.",
    }

    return estimate


async def batch_estimate(markets: list, use_cache: bool = True) -> list:
    """
    Run AI probability estimation on a batch of markets.
    Markets should be dicts with keys: condition_id, question, description, market_prob, end_date
    """
    results = []

    for i, market in enumerate(markets):
        question = market.get("question", "")
        description = market.get("description", "")
        market_prob = market.get("market_prob", 0.5)
        condition_id = market.get("condition_id", "")
        end_date = market.get("end_date")

        # For backtest: use a date before the market ended
        ref_date = None
        if end_date:
            try:
                from datetime import datetime, timedelta
                end_dt = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                ref_date = (end_dt - timedelta(days=7)).strftime("%Y-%m-%d")
            except (ValueError, TypeError):
                pass

        logger.info(f"[{i+1}/{len(markets)}] Estimating: {question[:60]}...")

        estimate = await estimate_probability(
            market_question=question,
            market_description=description,
            current_odds=market_prob,
            condition_id=condition_id,
            reference_date=ref_date,
        )

        results.append(estimate)

    return results

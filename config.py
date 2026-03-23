import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(__file__)


def _read_secret_file(filename: str) -> str | None:
    path = os.path.join(BASE_DIR, filename)
    if not os.path.exists(path):
        return None
    with open(path) as f:
        value = f.read().strip()
    return value or None


load_dotenv()

# API endpoints
GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"
DATA_API = "https://data-api.polymarket.com"

# Claude API
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
CLAUDE_MODEL = "claude-sonnet-4-20250514"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or _read_secret_file("GEMINIapi.TXT")
GEMINI_MODEL = "gemini-2.0-flash"

# Smart money thresholds
LEADERBOARD_TOP_N = 50
MIN_WALLET_MARKETS_TRADED = 20
MIN_WALLET_WIN_RATE = 0.60

# Signal thresholds
MIN_MISPRICING_SCORE = 0.08
MIN_FLOW_CONVICTION = 0.6
KELLY_FRACTION = 0.25

# Backtest
BACKTEST_BANKROLL = 10000

# Rate limiting
API_DELAY = 0.5        # Delay between Polymarket API calls (seconds)
CLAUDE_DELAY = 1.0     # Delay between Claude API calls (seconds)

# Database
DB_PATH = os.path.join(BASE_DIR, "drift.db")

# Cache
CACHE_DIR = os.path.join(BASE_DIR, "data", "cache")

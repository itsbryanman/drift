import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from db.database import (
    init_db,
    get_signals,
    get_backtest_results,
    get_backtest_summary,
    get_tracked_wallets,
    get_active_markets,
    get_resolved_markets,
)

app = FastAPI(title="Drift — Polymarket Alpha Engine", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DASHBOARD_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "dashboard",
    "index.html",
)


@app.on_event("startup")
async def startup():
    await init_db()


@app.get("/", response_class=HTMLResponse)
async def serve_dashboard():
    if os.path.exists(DASHBOARD_PATH):
        with open(DASHBOARD_PATH) as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Drift Dashboard</h1><p>Dashboard not found.</p>")


@app.get("/api/signals")
async def api_signals():
    signals = await get_signals(limit=100)
    return {"signals": signals}


@app.get("/api/signals/{condition_id}")
async def api_signal_detail(condition_id: str):
    signals = await get_signals(limit=1000)
    match = [s for s in signals if s.get("condition_id") == condition_id]
    if match:
        return match[0]
    return {"error": "Signal not found"}


@app.get("/api/backtest/summary")
async def api_backtest_summary():
    summary = await get_backtest_summary()
    return summary or {"message": "No backtest results. Run scripts/run_backtest.py first."}


@app.get("/api/backtest/results")
async def api_backtest_results():
    results = await get_backtest_results()
    return {"results": results}


@app.get("/api/wallets")
async def api_wallets():
    wallets = await get_tracked_wallets()
    return {"wallets": wallets}


@app.get("/api/markets/active")
async def api_active_markets():
    markets = await get_active_markets(limit=100)
    return {"markets": markets}


@app.get("/api/markets/resolved")
async def api_resolved_markets():
    markets = await get_resolved_markets(limit=100)
    return {"markets": markets}


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "drift"}

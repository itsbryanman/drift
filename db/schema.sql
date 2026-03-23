CREATE TABLE IF NOT EXISTS markets (
    id TEXT PRIMARY KEY,
    condition_id TEXT UNIQUE NOT NULL,
    question TEXT NOT NULL,
    slug TEXT,
    description TEXT,
    outcome_prices TEXT,
    clob_token_ids TEXT,
    volume REAL DEFAULT 0,
    liquidity REAL DEFAULT 0,
    closed BOOLEAN DEFAULT 0,
    resolved BOOLEAN DEFAULT 0,
    resolution_outcome TEXT,
    pre_resolution_price REAL,
    start_date TEXT,
    end_date TEXT,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS wallets (
    address TEXT PRIMARY KEY,
    pseudonym TEXT,
    total_profit REAL,
    total_volume REAL,
    markets_traded INTEGER,
    win_rate REAL,
    leaderboard_rank INTEGER,
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS wallet_positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    wallet_address TEXT NOT NULL,
    condition_id TEXT NOT NULL,
    outcome_index INTEGER,
    side TEXT,
    size REAL,
    avg_price REAL,
    timestamp INTEGER,
    FOREIGN KEY (wallet_address) REFERENCES wallets(address),
    FOREIGN KEY (condition_id) REFERENCES markets(condition_id)
);

CREATE TABLE IF NOT EXISTS ai_estimates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    condition_id TEXT NOT NULL,
    market_question TEXT,
    ai_probability REAL,
    market_probability REAL,
    mispricing_score REAL,
    reasoning TEXT,
    estimated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (condition_id) REFERENCES markets(condition_id)
);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    condition_id TEXT NOT NULL,
    market_question TEXT,
    signal_direction TEXT,
    ai_mispricing REAL,
    flow_conviction REAL,
    combined_score REAL,
    kelly_size REAL,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (condition_id) REFERENCES markets(condition_id)
);

CREATE TABLE IF NOT EXISTS backtest_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    condition_id TEXT NOT NULL,
    market_question TEXT,
    signal_direction TEXT,
    entry_price REAL,
    exit_price REAL,
    kelly_size REAL,
    pnl REAL,
    cumulative_pnl REAL,
    resolved_outcome TEXT,
    correct BOOLEAN,
    FOREIGN KEY (condition_id) REFERENCES markets(condition_id)
);

CREATE TABLE IF NOT EXISTS backtest_summary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    total_signals INTEGER,
    correct_signals INTEGER,
    hit_rate REAL,
    total_pnl REAL,
    roi_pct REAL,
    sharpe_ratio REAL,
    max_drawdown REAL,
    avg_edge REAL,
    run_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

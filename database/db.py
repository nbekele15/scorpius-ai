import sqlite3
import json
import os
from datetime import datetime
from utils.logger import get_logger

logger = get_logger(__name__)

DB_PATH = "data/financial_agent.db"


def get_connection():
    """Get a database connection. Creates the database if it doesn't exist."""
    os.makedirs("data", exist_ok=True)
    return sqlite3.connect(DB_PATH)


def initialize_db():
    """
    Creates all tables if they don't exist.
    Run this once on startup.
    """
    conn = get_connection()
    cursor = conn.cursor()

    # Full analysis results table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            market_summary TEXT,
            sentiment_score TEXT,
            technical_rating TEXT,
            macro_environment TEXT,
            risk_rating TEXT,
            full_output TEXT,
            elapsed_seconds REAL
        )
    """)

    # Options context table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS options_briefs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            strike REAL,
            direction TEXT,
            days_to_exp INTEGER,
            current_price REAL,
            required_move_pct REAL,
            historical_probability REAL,
            edge_ratio REAL,
            edge_rating TEXT,
            signal_score TEXT,
            bottom_line TEXT,
            key_conflict TEXT,
            full_output TEXT
        )
    """)

    conn.commit()
    conn.close()
    logger.info("Database initialized")


def save_analysis(ticker: str, results: dict):
    """
    Saves a full orchestrator run to the database.
    """
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO analyses (
            ticker, timestamp, market_summary, sentiment_score,
            technical_rating, macro_environment, risk_rating,
            full_output, elapsed_seconds
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        ticker,
        datetime.now().isoformat(),
        results.get("market", {}).summary if hasattr(results.get("market", {}), "summary") else "",
        results.get("sentiment", {}).get("sentiment_score", ""),
        results.get("technical", {}).get("technical_rating", ""),
        results.get("macro", {}).get("macro_environment", ""),
        results.get("risk", {}).get("risk_rating", ""),
        json.dumps(results, default=str),
        results.get("elapsed_seconds", 0)
    ))

    conn.commit()
    conn.close()
    logger.info(f"Analysis saved to database for {ticker}")


def save_options_brief(ticker: str, result: dict, raw_data: dict):
    """
    Saves an options brief to the database.
    """
    conn = get_connection()
    cursor = conn.cursor()

    # Safely extract historical probability as a float no matter what format it comes in
    def safe_float(val, default=0.0):
        try:
            if val is None:
                return default
            # Strip everything that isn't a digit or decimal point
            cleaned = ''.join(c for c in str(val) if c.isdigit() or c == '.')
            return float(cleaned) if cleaned else default
        except:
            return default

    cursor.execute("""
        INSERT INTO options_briefs (
            ticker, timestamp, strike, direction, days_to_exp,
            current_price, required_move_pct, historical_probability,
            edge_ratio, edge_rating, signal_score, bottom_line,
            key_conflict, full_output
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        ticker,
        datetime.now().isoformat(),
        raw_data.get("strike"),
        raw_data.get("direction"),
        raw_data.get("days_to_exp"),
        raw_data.get("current_price"),
        raw_data.get("required_move_pct"),
        safe_float(result.get("historical_probability")),
        safe_float(result.get("edge_ratio")),
        result.get("edge_rating", ""),
        result.get("signal_score", ""),
        result.get("bottom_line", ""),
        result.get("key_conflict", ""),
        json.dumps(result, default=str)
    ))

    conn.commit()
    conn.close()
    logger.info(f"Options brief saved to database for {ticker}")


def get_recent_analyses(ticker: str = None, limit: int = 10) -> list:
    """
    Pulls recent analyses from the database.
    Optionally filter by ticker.
    """
    conn = get_connection()
    cursor = conn.cursor()

    if ticker:
        cursor.execute("""
            SELECT ticker, timestamp, sentiment_score, 
                   technical_rating, risk_rating
            FROM analyses
            WHERE ticker = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (ticker.upper(), limit))
    else:
        cursor.execute("""
            SELECT ticker, timestamp, sentiment_score,
                   technical_rating, risk_rating
            FROM analyses
            ORDER BY timestamp DESC
            LIMIT ?
        """, (limit,))

    rows = cursor.fetchall()
    conn.close()
    return rows


def get_recent_options_briefs(ticker: str = None, limit: int = 10) -> list:
    """
    Pulls recent options briefs from the database.
    """
    conn = get_connection()
    cursor = conn.cursor()

    if ticker:
        cursor.execute("""
            SELECT ticker, timestamp, strike, direction,
                   historical_probability, edge_rating, signal_score
            FROM options_briefs
            WHERE ticker = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (ticker.upper(), limit))
    else:
        cursor.execute("""
            SELECT ticker, timestamp, strike, direction,
                   historical_probability, edge_rating, signal_score
            FROM options_briefs
            ORDER BY timestamp DESC
            LIMIT ?
        """, (limit,))

    rows = cursor.fetchall()
    conn.close()
    return rows


if __name__ == "__main__":
    initialize_db()
    print("Database initialized successfully")
    print(f"Database file: {DB_PATH}")
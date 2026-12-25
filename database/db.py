import sqlite3
import json
import os
import hashlib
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

    # Export log: one row per PDF handed out, with the hash of the exact bytes
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS exports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            record_id INTEGER NOT NULL,
            exported_at TEXT NOT NULL,
            exported_by TEXT,
            client_ref TEXT,
            advisor TEXT,
            pdf_sha256 TEXT
        )
    """)

    # Additive migrations for databases created before these columns existed
    _add_missing_columns(cursor, "analyses", {
        "response_json": "TEXT",
        "content_hash": "TEXT",
    })
    _add_missing_columns(cursor, "options_briefs", {
        "response_json": "TEXT",
        "content_hash": "TEXT",
        "action": "TEXT",
        "analysis_id": "INTEGER",
    })

    conn.commit()
    conn.close()
    logger.info("Database initialized")


def _add_missing_columns(cursor, table: str, columns: dict):
    existing = {row[1] for row in cursor.execute(f"PRAGMA table_info({table})")}
    for name, col_type in columns.items():
        if name not in existing:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {name} {col_type}")
            logger.info(f"Migrated {table}: added column {name}")


def canonical_json(payload: dict) -> str:
    """Deterministic serialization: same content always gives the same string."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def canonical_hash(payload: dict) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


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

    row_id = cursor.lastrowid
    conn.commit()
    conn.close()
    logger.info(f"Analysis saved to database for {ticker}")
    return row_id


def save_analysis_snapshot(analysis_id: int, response: dict) -> str:
    """
    Stores the exact report payload shown to the user against its analysis row.
    Written once: a row that already has a snapshot is never overwritten.
    Returns the content hash.
    """
    content_hash = canonical_hash(response)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE analyses SET response_json = ?, content_hash = ?
        WHERE id = ? AND response_json IS NULL
    """, (canonical_json(response), content_hash, analysis_id))
    updated = cursor.rowcount
    conn.commit()
    conn.close()
    if not updated:
        raise ValueError(f"Analysis {analysis_id} missing or already has a snapshot")
    return content_hash


def save_options_brief(ticker: str, result: dict, raw_data: dict,
                       response: dict = None, action: str = None, analysis_id: int = None):
    """
    Saves an options brief to the database.
    `response` is the exact payload shown to the user; it is stored with its hash.
    Returns (row_id, content_hash).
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

    content_hash = canonical_hash(response) if response is not None else None

    cursor.execute("""
        INSERT INTO options_briefs (
            ticker, timestamp, strike, direction, days_to_exp,
            current_price, required_move_pct, historical_probability,
            edge_ratio, edge_rating, signal_score, bottom_line,
            key_conflict, full_output,
            response_json, content_hash, action, analysis_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        json.dumps(result, default=str),
        canonical_json(response) if response is not None else None,
        content_hash,
        action,
        analysis_id
    ))

    row_id = cursor.lastrowid
    conn.commit()
    conn.close()
    logger.info(f"Options brief saved to database for {ticker}")
    return row_id, content_hash


RECORD_TABLES = {"analysis": "analyses", "options": "options_briefs"}


def get_record(kind: str, record_id: int):
    """
    Loads a stored record for export. Returns None if missing.
    response_json is returned parsed; stored_hash is the hash written at save time.
    """
    table = RECORD_TABLES.get(kind)
    if not table:
        raise ValueError(f"Unknown record kind: {kind}")
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(f"SELECT id, ticker, timestamp, response_json, content_hash FROM {table} WHERE id = ?",
                   (record_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "id": row[0],
        "ticker": row[1],
        "timestamp": row[2],
        "response_raw": row[3],
        "response": json.loads(row[3]) if row[3] else None,
        "stored_hash": row[4],
    }


def log_export(kind: str, record_id: int, exported_by: str, client_ref: str,
               advisor: str, pdf_sha256: str) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO exports (kind, record_id, exported_at, exported_by, client_ref, advisor, pdf_sha256)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (kind, record_id, datetime.now().isoformat(), exported_by, client_ref, advisor, pdf_sha256))
    row_id = cursor.lastrowid
    conn.commit()
    conn.close()
    logger.info(f"Export logged: {kind} #{record_id} by {exported_by}")
    return row_id


def get_recent_analyses(ticker: str = None, limit: int = 10) -> list:
    """
    Pulls recent analyses from the database.
    Optionally filter by ticker.
    """
    conn = get_connection()
    cursor = conn.cursor()

    if ticker:
        cursor.execute("""
            SELECT id, ticker, timestamp, sentiment_score, 
                   technical_rating, risk_rating
            FROM analyses
            WHERE ticker = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (ticker.upper(), limit))
    else:
        cursor.execute("""
            SELECT id, ticker, timestamp, sentiment_score,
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
            SELECT id, ticker, timestamp, strike, direction,
                   historical_probability, edge_rating, signal_score
            FROM options_briefs
            WHERE ticker = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (ticker.upper(), limit))
    else:
        cursor.execute("""
            SELECT id, ticker, timestamp, strike, direction,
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
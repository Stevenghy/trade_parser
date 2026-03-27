import sqlite3
import pandas as pd
from datetime import datetime
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class TradeDatabase:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Initialize database schema"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            # Trades table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_date TEXT,
                    trade_time TEXT,
                    full_ticker TEXT,
                    ticker TEXT,
                    exchange TEXT,
                    expiry TEXT,
                    call_put TEXT,
                    strike REAL,
                    price REAL,
                    volume INTEGER,
                    cond_code TEXT,
                    close_price REAL,
                    premium REAL,
                    trade_type TEXT,
                    roll_id TEXT,
                    scan_timestamp TEXT,
                    is_roll_leg INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(trade_time, full_ticker, price, volume)
                )
            """)

            # Index for faster queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_trade_date ON trades(trade_date)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_full_ticker ON trades(full_ticker)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_trade_type ON trades(trade_type)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_roll_id ON trades(roll_id)
            """)

            # Rolls table for tracking roll pairs
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS rolls (
                    roll_id TEXT PRIMARY KEY,
                    front_month_ticker TEXT,
                    back_month_ticker TEXT,
                    front_month_price REAL,
                    back_month_price REAL,
                    front_month_volume INTEGER,
                    back_month_volume INTEGER,
                    roll_spread REAL,
                    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.commit()
            logger.info("Database initialized at %s", self.db_path)

    def trade_exists(self, trade_time: str, full_ticker: str, price: float, volume: int) -> bool:
        """Check if a trade already exists in database"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM trades 
                WHERE trade_time = ? AND full_ticker = ? AND price = ? AND volume = ?
            """, (trade_time, full_ticker, price, volume))
            count = cursor.fetchone()[0]
            return count > 0

    def insert_trade(self, trade_data: dict) -> int:
        """Insert a single trade, skip if duplicate"""
        if self.trade_exists(
            trade_data["trade_time"],
            trade_data["full_ticker"],
            trade_data["price"],
            trade_data["volume"]
        ):
            logger.info("Duplicate skipped: %s %s %s %s",
                       trade_data["trade_time"], trade_data["full_ticker"],
                       trade_data["price"], trade_data["volume"])
            return None

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            columns = ", ".join(trade_data.keys())
            placeholders = ", ".join(["?"] * len(trade_data))
            cursor.execute(f"INSERT INTO trades ({columns}) VALUES ({placeholders})",
                          list(trade_data.values()))
            return cursor.lastrowid

    def insert_roll_pair(self, roll_id: str, front_row: dict, back_row: dict):
        """Insert a roll pair relationship"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO rolls (
                    roll_id, front_month_ticker, back_month_ticker,
                    front_month_price, back_month_price,
                    front_month_volume, back_month_volume,
                    roll_spread
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                roll_id,
                front_row["full_ticker"],
                back_row["full_ticker"],
                front_row["price"],
                back_row["price"],
                front_row["volume"],
                back_row["volume"],
                back_row["price"] - front_row["price"]
            ))
            conn.commit()

    def get_all_trades(self, trade_type: str = None) -> pd.DataFrame:
        """Retrieve trades for analysis/visualization"""
        query = "SELECT * FROM trades"
        if trade_type:
            query += f" WHERE trade_type = '{trade_type}'"
        query += " ORDER BY trade_date DESC, trade_time DESC"

        return pd.read_sql_query(query, sqlite3.connect(self.db_path))

    def get_trade_summary(self) -> pd.DataFrame:
        """Get summary statistics"""
        query = """
            SELECT 
                DATE(trade_date) as date,
                trade_type,
                COUNT(*) as trade_count,
                SUM(volume) as total_volume,
                AVG(premium) as avg_premium
            FROM trades
            GROUP BY DATE(trade_date), trade_type
            ORDER BY date DESC
        """
        return pd.read_sql_query(query, sqlite3.connect(self.db_path))
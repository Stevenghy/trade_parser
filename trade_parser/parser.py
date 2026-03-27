import pandas as pd
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from pathlib import Path
import hashlib

from config import (
    IDB_PRECISION,
    ROLL_TIME_WINDOW_SECONDS,
    UNIQUE_KEY_COLUMNS,
    RAW_COLUMNS
)
from database import TradeDatabase
from bloomberg_lookup import BloombergPriceLookup

logger = logging.getLogger(__name__)


class TradeParser:
    def __init__(self, db: TradeDatabase, price_lookup: BloombergPriceLookup):
        self.db = db
        self.price_lookup = price_lookup

    def parse_csv(self, csv_path: Path) -> pd.DataFrame:
        """Read raw CSV and return parsed DataFrame"""
        df = pd.read_csv(csv_path)

        # Ensure columns exist
        for col in RAW_COLUMNS.values():
            if col not in df.columns:
                raise ValueError(f"Column {col} not found in CSV")

        # Rename for consistency
        df = df.rename(columns={v: k for k, v in RAW_COLUMNS.items()})

        # Parse time field (format: 2026/03/26 09:43:17)
        df["trade_time_full"] = pd.to_datetime(df["Time"], format="%Y/%m/%d %H:%M:%S", errors="coerce")
        df["trade_date"] = df["trade_time_full"].dt.date
        df["trade_time"] = df["trade_time_full"].dt.time

        # Ensure numeric columns
        df["Price"] = pd.to_numeric(df["Price"], errors="coerce")
        df["Volume"] = pd.to_numeric(df["Volume"], errors="coerce").fillna(0).astype(int)

        return df

    def enrich_with_closing_prices(self, df: pd.DataFrame, scan_date: datetime = None) -> pd.DataFrame:
        """Add closing prices and calculate premiums for outright trades"""
        # Extract ticker prefix (first 3 characters)
        df["ticker_prefix"] = df["Full Ticker"].astype(str).str[:3]

        # Determine trade date for closing price lookup
        if scan_date is None:
            # If scanning during the day, use today's date for PX_LAST
            trade_date = datetime.now().strftime("%Y%m%d")
        else:
            trade_date = scan_date.strftime("%Y%m%d")

        # Fetch closing prices
        closing_prices = []
        for idx, row in df.iterrows():
            prefix = row["ticker_prefix"]
            # Skip rolls for now - they'll be handled separately
            price = self.price_lookup.get_close_price(prefix, trade_date)
            closing_prices.append(price)

        df["close_price"] = closing_prices

        # Calculate premium for rows with valid close price
        df["premium"] = df.apply(
            lambda row: (row["Price"] / row["close_price"]) * 100
            if row["close_price"] and row["close_price"] > 0
            else None,
            axis=1
        )

        return df

    def classify_outright_trade(self, row: pd.Series) -> str:
        """Classify a trade as IDB or Client based on premium precision"""
        if pd.isna(row["premium"]):
            return "Unknown"

        premium_str = f"{row['premium']:.6f}"  # Format to 6 decimal places for checking
        decimal_part = premium_str.split(".")[1].rstrip("0")

        if len(decimal_part) == IDB_PRECISION:
            return "IDB"
        else:
            return "Client"

    def detect_roll_pairs(self, df: pd.DataFrame) -> List[Tuple[int, int]]:
        """
        Detect roll pairs based on:
        - Same ticker prefix (first 3 characters)
        - Different expiry months
        - Similar volume (delta-adjusted)
        - Trade times within ROLL_TIME_WINDOW_SECONDS
        """
        roll_pairs = []
        processed_indices = set()

        # Group by ticker prefix
        for prefix in df["ticker_prefix"].unique():
            prefix_df = df[df["ticker_prefix"] == prefix].copy()

            if len(prefix_df) < 2:
                continue

            # Sort by time
            prefix_df = prefix_df.sort_values("trade_time_full")

            # Look for pairs
            for i in range(len(prefix_df)):
                if i in processed_indices:
                    continue

                row1 = prefix_df.iloc[i]

                for j in range(i + 1, len(prefix_df)):
                    if j in processed_indices:
                        continue

                    row2 = prefix_df.iloc[j]

                    # Check time difference
                    time_diff = abs((row2["trade_time_full"] - row1["trade_time_full"]).total_seconds())
                    if time_diff > ROLL_TIME_WINDOW_SECONDS:
                        continue

                    # Check different expiry months
                    if row1["expiry"] == row2["expiry"]:
                        continue

                    # Similar volume (allow for delta adjustment - you can refine this)
                    # This is a simplified check; you may want to add delta adjustment logic
                    volume_ratio = max(row1["Volume"], row2["Volume"]) / min(row1["Volume"], row2["Volume"])
                    if volume_ratio > 3:  # Arbitrary threshold, adjust as needed
                        continue

                    # This is a roll pair
                    roll_pairs.append((prefix_df.index[i], prefix_df.index[j]))
                    processed_indices.add(i)
                    processed_indices.add(j)
                    break

        return roll_pairs

    def process_scan(self, csv_path: Path, scan_timestamp: datetime = None) -> Dict:
        """Main processing function for a scan file"""
        if scan_timestamp is None:
            scan_timestamp = datetime.now()

        logger.info("Processing scan: %s", csv_path)

        # Read and parse CSV
        df = self.parse_csv(csv_path)

        if df.empty:
            logger.warning("No data found in CSV")
            return {"processed": 0, "inserted": 0, "rolls_detected": 0}

        # Enrich with closing prices
        df = self.enrich_with_closing_prices(df, scan_timestamp)

        # Detect roll pairs
        roll_pairs = self.detect_roll_pairs(df)
        roll_indices = set()
        for idx1, idx2 in roll_pairs:
            roll_indices.add(idx1)
            roll_indices.add(idx2)

        # Assign roll IDs
        roll_id_map = {}
        for i, (idx1, idx2) in enumerate(roll_pairs):
            roll_id = hashlib.md5(f"{idx1}_{idx2}_{scan_timestamp}".encode()).hexdigest()[:12]
            roll_id_map[idx1] = roll_id
            roll_id_map[idx2] = roll_id

        # Process each row
        inserted_count = 0
        for idx, row in df.iterrows():
            # Determine trade type
            if idx in roll_indices:
                trade_type = "Roll"
            else:
                trade_type = self.classify_outright_trade(row)

            # Prepare trade data
            trade_data = {
                "trade_date": row["trade_date"].isoformat() if row["trade_date"] else None,
                "trade_time": row["trade_time"].isoformat() if row["trade_time"] else None,
                "full_ticker": row["Full Ticker"],
                "ticker": row["Ticker"],
                "exchange": row["Exchange"],
                "expiry": row["Expiry"],
                "call_put": row.get("C/P", ""),
                "strike": row.get("Strike", None),
                "price": row["Price"],
                "volume": row["Volume"],
                "cond_code": row.get("Cond. Code", ""),
                "close_price": row["close_price"],
                "premium": row["premium"],
                "trade_type": trade_type,
                "roll_id": roll_id_map.get(idx, None),
                "scan_timestamp": scan_timestamp.isoformat(),
                "is_roll_leg": 1 if idx in roll_indices else 0,
            }

            # Insert into database
            inserted_id = self.db.insert_trade(trade_data)
            if inserted_id:
                inserted_count += 1

        # Store roll pairs
        for idx1, idx2 in roll_pairs:
            roll_id = roll_id_map.get(idx1)
            if roll_id:
                row1 = df.loc[idx1]
                row2 = df.loc[idx2]
                self.db.insert_roll_pair(roll_id, row1.to_dict(), row2.to_dict())

        logger.info("Processed %d rows, inserted %d new, detected %d roll pairs",
                   len(df), inserted_count, len(roll_pairs))

        return {
            "processed": len(df),
            "inserted": inserted_count,
            "rolls_detected": len(roll_pairs)
        }

    def backfill_historical(self, start_date: datetime, end_date: datetime):
        """
        Backfill trades for a date range.
        This would require Bloomberg API to pull historical trades.
        """
        logger.info("Backfilling from %s to %s", start_date, end_date)
        # Implementation depends on Bloomberg's historical trade data retrieval
        # You'll need to use Bloomberg's historical data API
        pass
import os
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "trade_data.db"
REFERENCE_DATA_PATH = BASE_DIR / "reference_data.csv"
RAW_DATA_DIR = BASE_DIR / "raw_scans"  # Folder where CSV scans are saved
ARCHIVE_DIR = BASE_DIR / "archived_scans"  # Move processed files here

# Bloomberg settings
BLOOMBERG_FIELD = "PX_CLOSE"
BLOOMBERG_TIMEOUT = 10  # seconds

# Trade classification
IDB_PRECISION = 2  # Number of decimal places for IDB trade premium

# Roll detection
ROLL_TIME_WINDOW_SECONDS = 600  # 10 minutes in seconds

# Unique key columns for deduplication
UNIQUE_KEY_COLUMNS = ["Time", "Full Ticker", "Price", "Volume"]

# Column mappings from raw CSV
RAW_COLUMNS = {
    "Full Ticker": "Full Ticker",
    "Ticker": "Ticker",
    "Exchange": "Exchange",
    "Expiry": "Expiry",
    "C/P": "C/P",
    "Strike": "Strike",
    "Time": "Time",
    "Type": "Type",
    "Price": "Price",
    "Volume": "Volume",
    "Cond. Code": "Cond. Code"
}
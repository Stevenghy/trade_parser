import argparse
import logging
from pathlib import Path
from datetime import datetime
import sys

from config import DB_PATH, REFERENCE_DATA_PATH, RAW_DATA_DIR, ARCHIVE_DIR
from database import TradeDatabase
from bloomberg_lookup import BloombergPriceLookup
from parser import TradeParser

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('trade_parser.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def setup_directories():
    """Create required directories if they don't exist"""
    RAW_DATA_DIR.mkdir(exist_ok=True)
    ARCHIVE_DIR.mkdir(exist_ok=True)


def process_file(csv_path: Path, parser: TradeParser):
    """Process a single CSV file and archive it"""
    try:
        result = parser.process_scan(csv_path)

        # Move to archive
        archive_path = ARCHIVE_DIR / f"{csv_path.stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        csv_path.rename(archive_path)

        logger.info("Archived to %s", archive_path)
        logger.info("Results: %s", result)

    except Exception as e:
        logger.error("Failed to process %s: %s", csv_path, e)
        # Move to error folder?
        error_path = ARCHIVE_DIR / "errors" / csv_path.name
        error_path.parent.mkdir(exist_ok=True)
        csv_path.rename(error_path)
        logger.error("Moved to %s", error_path)


def process_all_scans(parser: TradeParser):
    """Process all CSV files in raw_data directory"""
    csv_files = list(RAW_DATA_DIR.glob("*.csv"))

    if not csv_files:
        logger.info("No CSV files found in %s", RAW_DATA_DIR)
        return

    logger.info("Found %d CSV files to process", len(csv_files))

    for csv_file in csv_files:
        process_file(csv_file, parser)


def main():
    parser = argparse.ArgumentParser(description="Trade Data Parser")
    parser.add_argument("--file", type=str, help="Process a single CSV file")
    parser.add_argument("--watch", action="store_true", help="Watch directory for new files")
    parser.add_argument("--backfill", action="store_true", help="Backfill historical data")

    args = parser.parse_args()

    setup_directories()

    # Initialize components
    db = TradeDatabase(DB_PATH)
    price_lookup = BloombergPriceLookup(REFERENCE_DATA_PATH)
    trade_parser = TradeParser(db, price_lookup)

    if args.file:
        process_file(Path(args.file), trade_parser)
    elif args.watch:
        logger.info("Watching %s for new CSV files...", RAW_DATA_DIR)
        # Implement directory watching (simplified - use watchdog library for production)
        import time
        processed_files = set()
        while True:
            for csv_file in RAW_DATA_DIR.glob("*.csv"):
                if csv_file.name not in processed_files:
                    process_file(csv_file, trade_parser)
                    processed_files.add(csv_file.name)
            time.sleep(30)
    elif args.backfill:
        # Example: backfill last 7 days
        from datetime import timedelta
        end_date = datetime.now()
        start_date = end_date - timedelta(days=7)
        trade_parser.backfill_historical(start_date, end_date)
    else:
        process_all_scans(trade_parser)


if __name__ == "__main__":
    main()
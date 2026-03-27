import logging
import pandas as pd
from typing import Dict, Optional
from pathlib import Path

logger = logging.getLogger(__name__)

# Try to import blpapi, but handle gracefully if not available
try:
    import blpapi
    BLPAPI_AVAILABLE = True
except ImportError:
    BLPAPI_AVAILABLE = False
    logger.warning("blpapi not installed. Falling back to reference file.")


class BloombergPriceLookup:
    def __init__(self, reference_file: Optional[Path] = None):
        self.reference_file = reference_file
        self.reference_data = None
        self.session = None

        if reference_file and reference_file.exists():
            self._load_reference_data()

        if BLPAPI_AVAILABLE:
            self._init_bloomberg_session()

    def _load_reference_data(self):
        """Load reference data from CSV file"""
        self.reference_data = pd.read_csv(self.reference_file)
        logger.info("Loaded reference data with %d entries", len(self.reference_data))

    def _init_bloomberg_session(self):
        """Initialize Bloomberg API session"""
        try:
            self.session = blpapi.Session()
            if not self.session.start():
                logger.warning("Failed to start Bloomberg session")
                self.session = None
            else:
                logger.info("Bloomberg session started")
        except Exception as e:
            logger.error("Error initializing Bloomberg: %s", e)
            self.session = None

    def get_close_price(self, ticker_prefix: str, trade_date: str = None) -> Optional[float]:
        """
        Get closing price for a ticker based on first 3 characters.
        trade_date format: YYYY-MM-DD or YYYYMMDD
        """
        # Map ticker prefix to Bloomberg ticker
        bloomberg_ticker = self._map_to_bloomberg_ticker(ticker_prefix)

        if not bloomberg_ticker:
            logger.warning("No Bloomberg ticker mapping for prefix: %s", ticker_prefix)
            return None

        # Try Bloomberg API first
        if self.session and BLPAPI_AVAILABLE:
            price = self._get_from_bloomberg(bloomberg_ticker, trade_date)
            if price is not None:
                return price

        # Fall back to reference data
        return self._get_from_reference(ticker_prefix)

    def _map_to_bloomberg_ticker(self, ticker_prefix: str) -> Optional[str]:
        """Map first 3 characters to Bloomberg ticker"""
        # This mapping should be configured based on your reference table
        # Example mapping - you'll need to populate this
        mapping = {
            "CJE": "CJEM6 Index",  # Adjust based on your actual mapping
            "ZSR": "ZSRM6 Index",
            "ZTO": "ZTOM6 Index",
            "ZWP": "NDDUWI Index",
            "MMI": "MSEUEGF Index",
            "MES": "MSEUEGF Index",
            "RBE": "MSEUEGF Index",
        }
        return mapping.get(ticker_prefix)

    def _get_from_bloomberg(self, ticker: str, trade_date: str = None) -> Optional[float]:
        """Fetch closing price from Bloomberg"""
        if not self.session:
            return None

        try:
            # Build request for reference data
            ref_data_service = self.session.getService("//blp/refdata")
            request = ref_data_service.createRequest("ReferenceDataRequest")

            # Add securities
            request.getElement("securities").appendValue(ticker)

            # Add fields
            fields = request.getElement("fields")
            fields.appendValue("PX_LAST")
            if trade_date:
                fields.appendValue("PX_CLOSE_1D")  # For historical

            # Overrides for date if specified
            if trade_date:
                overrides = request.getElement("overrides")
                override = overrides.appendElement()
                override.getElement("fieldId").setValue("END_DATE_OVERRIDE")
                override.getElement("value").setValue(trade_date)

            # Send request
            self.session.sendRequest(request)

            # Wait for response
            event = self.session.nextEvent()
            if event.eventType() == blpapi.Event.RESPONSE:
                for msg in event:
                    if msg.hasElement("securityData"):
                        security_data = msg.getElement("securityData")
                        if security_data.hasElement("fieldData"):
                            field_data = security_data.getElement("fieldData")
                            if field_data.hasElement("PX_LAST"):
                                return field_data.getElementAsFloat("PX_LAST")
            return None
        except Exception as e:
            logger.error("Bloomberg lookup failed for %s: %s", ticker, e)
            return None

    def _get_from_reference(self, ticker_prefix: str) -> Optional[float]:
        """Get closing price from reference file"""
        if self.reference_data is None:
            return None

        matched = self.reference_data[self.reference_data["prefix"] == ticker_prefix]
        if not matched.empty:
            return matched.iloc[0]["PX_CLOSE"]
        return None
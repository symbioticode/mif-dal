"""BinanceAdapter — public spot candles, no key needed.

Prices are quoted in the real pair: use ``BTC-USDT``, never ``BTC-USD``.
Binance market data is published under CC BY-NC-SA 4.0 with extra terms
(personal, non-commercial, no re-hosting): never commit it to a repository.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar

from dal.adapters._klines import KlinesAdapter

_PAIR = re.compile(r"^[A-Z0-9]{2,10}-(USDT|USDC|FDUSD|BTC|ETH|BNB|EUR)$")


class BinanceAdapter(KlinesAdapter):
    """Spot candles from Binance's public market-data endpoint."""

    SOURCE_ID = "binance"
    BASE_URL: ClassVar[str] = "https://data-api.binance.vision/api/v3/klines"
    COLUMNS = ["time", "open", "high", "low", "close", "volume"]
    PAGE = 1000
    TIMEFRAME_MAP = {
        "1M": "1m",
        "5M": "5m",
        "15M": "15m",
        "30M": "30m",
        "1H": "1h",
        "4H": "4h",
        "1D": "1d",
    }

    def supports(self, asset_id: str) -> bool:
        return bool(_PAIR.match(asset_id))

    def _call(
        self, asset_id: str, interval: str, start_ms: int, end_ms: int
    ) -> tuple[str, dict[str, Any]]:
        return self.BASE_URL, {
            "symbol": asset_id.replace("-", ""),
            "interval": interval,
            "startTime": start_ms,
            "endTime": end_ms,
            "limit": self.PAGE,
        }

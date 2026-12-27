"""BitfinexAdapter — public candles, no key needed, quoted in real US dollars."""

from __future__ import annotations

from typing import Any, ClassVar

from dal.adapters._klines import KlinesAdapter


class BitfinexAdapter(KlinesAdapter):
    """Candles from Bitfinex's public API. PAXG is not listed there; XAUT is."""

    SOURCE_ID = "bitfinex"
    BASE_URL: ClassVar[str] = "https://api-pub.bitfinex.com/v2/candles"
    # Bitfinex gives close BEFORE high
    COLUMNS = ["time", "open", "close", "high", "low", "volume"]
    PAGE = 10000
    SYMBOL_MAP: ClassVar[dict[str, str]] = {
        "BTC-USD": "tBTCUSD",
        "ETH-USD": "tETHUSD",
        "LTC-USD": "tLTCUSD",
        "SOL-USD": "tSOLUSD",
        "XRP-USD": "tXRPUSD",
        "XAUT-USD": "tXAUT:USD",
    }
    TIMEFRAME_MAP = {
        "1M": "1m",
        "5M": "5m",
        "15M": "15m",
        "30M": "30m",
        "1H": "1h",
        "1D": "1D",
    }

    def __init__(
        self, request_timeout: int = 30, rate_limit_delay: float = 3.0
    ) -> None:
        super().__init__(request_timeout, rate_limit_delay)

    def supports(self, asset_id: str) -> bool:
        return asset_id in self.SYMBOL_MAP

    def _call(
        self, asset_id: str, interval: str, start_ms: int, end_ms: int
    ) -> tuple[str, dict[str, Any]]:
        url = f"{self.BASE_URL}/trade:{interval}:{self.SYMBOL_MAP[asset_id]}/hist"
        return url, {
            "start": start_ms,
            "end": end_ms,
            "limit": self.PAGE,
            "sort": 1,
        }

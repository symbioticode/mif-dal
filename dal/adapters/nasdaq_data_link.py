"""NasdaqDataLinkAdapter — daily US equity prices from Nasdaq Data Link tables.

Tables:
    - WIKI/PRICES: free, history ends on 2018-03-27, no longer updated.
    - SHARADAR/SEP: US stocks, subscription required (sample without one).

Prices are adjusted for splits and dividends, like YahooAdapter. The API key is
read from the environment or a local file and only ever sent as a header.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd
import requests

from dal.interfaces.source import FetchRequest, FetchResult, SourceFetchError

_OHLCV = ["open", "high", "low", "close", "volume"]
_TICKER = re.compile(r"[A-Z][A-Z0-9]{0,6}(\.[A-Z]{1,2})?")
_MAX_PAGES = 100


def _load_api_key() -> str:
    key = os.environ.get("NASDAQ_DATA_LINK_API_KEY", "").strip()
    if key:
        return key
    try:
        path = Path.home() / ".nasdaq" / "data_link_apikey"
        return path.read_text(encoding="utf-8-sig").strip()
    except (OSError, RuntimeError):
        return ""


class NasdaqDataLinkAdapter:
    """One instance reads one table; `source_id` names it in the manifest."""

    BASE_URL: ClassVar[str] = "https://data.nasdaq.com/api/v3/datatables/"
    SOURCE_IDS: ClassVar[dict[str, str]] = {
        "WIKI/PRICES": "nasdaq-wiki-prices",
        "SHARADAR/SEP": "nasdaq-sharadar-sep",
    }
    COLUMNS: ClassVar[dict[str, list[str]]] = {
        "WIKI/PRICES": [f"adj_{c}" for c in _OHLCV],
        "SHARADAR/SEP": [*_OHLCV, "closeadj"],
    }
    TIMEFRAME_MAP: ClassVar[dict[str, str]] = {"1D": "1d"}

    def __init__(
        self, table: str, *, api_key: str | None = None, request_timeout: int = 30
    ) -> None:
        if table not in self.SOURCE_IDS:
            raise ValueError(
                f"Unsupported table {table!r}; accepted: {sorted(self.SOURCE_IDS)}"
            )
        self._table = table
        self._key = api_key if api_key is not None else _load_api_key()
        self._timeout = request_timeout

    def __repr__(self) -> str:
        return f"NasdaqDataLinkAdapter({self._table!r})"

    @property
    def source_id(self) -> str:
        return self.SOURCE_IDS[self._table]

    def supports(self, asset_id: str) -> bool:
        """Syntax only: whether the table holds the ticker is known at fetch time."""
        return _TICKER.fullmatch(asset_id) is not None

    def fetch(self, request: FetchRequest) -> FetchResult:
        if request.timeframe not in self.TIMEFRAME_MAP:
            raise self._error(f"timeframe {request.timeframe!r} is not daily")
        if not self._key:
            raise self._error("API key missing: set NASDAQ_DATA_LINK_API_KEY")
        rows = sorted(self._download(request))
        if not rows:
            raise self._error(
                f"no rows for {request.asset_id} from {request.start} to "
                f"{request.end}: unknown ticker, period not covered or no subscription"
            )
        canonical = json.dumps(
            {"table": self._table, "columns": self._query_columns(), "rows": rows},
            separators=(",", ":"),
        )
        data = self._normalize(rows)
        return FetchResult(
            data=data,
            source_id=self.source_id,
            status="success",
            rows=len(data),
            fetched_at=datetime.now(UTC),
            hash=hashlib.sha256(canonical.encode()).hexdigest(),
            timeframe=request.timeframe,
        )

    def _query_columns(self) -> list[str]:
        return ["date", *self.COLUMNS[self._table]]

    def _download(self, request: FetchRequest) -> list[list[Any]]:
        ticker = request.asset_id
        if self._table == "WIKI/PRICES":
            ticker = ticker.replace(".", "_")
        params = {
            "ticker": ticker,
            "date.gte": request.start,
            "date.lte": request.end,
            "qopts.columns": ",".join(self._query_columns()),
        }
        rows: list[list[Any]] = []
        for _ in range(_MAX_PAGES):
            payload = self._get(params)
            try:
                table = payload["datatable"]
                names = [c["name"] for c in table["columns"]]
                rows += table["data"]
                cursor = payload["meta"]["next_cursor_id"]
            except (KeyError, TypeError) as exc:
                raise self._error("unexpected response structure") from exc
            if names != self._query_columns():
                raise self._error(f"unexpected columns {names}")
            if not cursor:
                return rows
            params["qopts.cursor_id"] = cursor
        raise self._error("too many result pages")

    def _get(self, params: dict[str, str]) -> Any:
        # `from None`: a requests error may carry the request and its headers.
        try:
            response = requests.get(
                f"{self.BASE_URL}{self._table}.json",
                params=params,
                headers={"X-Api-Token": self._key},
                timeout=self._timeout,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            name = type(exc).__name__
            raise self._error(f"network error {name}", retryable=True) from None
        if response.status_code != 200:
            code = response.status_code
            raise self._error(f"HTTP {code}", retryable=code >= 500)
        try:
            return response.json()
        except ValueError:
            raise self._error("response is not JSON") from None

    def _normalize(self, rows: list[list[Any]]) -> pd.DataFrame:
        df = pd.DataFrame(rows, columns=self._query_columns())
        index = pd.DatetimeIndex(pd.to_datetime(df.pop("date")), name="date")
        df.index = index.tz_localize("UTC")
        df = df.astype("float64")
        if self._table == "SHARADAR/SEP":
            # open/high/low/close are split-adjusted; closeadj adds dividends.
            factor = df.pop("closeadj") / df["close"]
            for column in _OHLCV[:4]:
                df[column] = df[column] * factor
        df.columns = pd.Index(_OHLCV)
        return df

    def _error(self, message: str, *, retryable: bool = False) -> SourceFetchError:
        return SourceFetchError(
            f"{self._table}: {message}", source_id=self.source_id, retryable=retryable
        )

"""Shared base of the public, key-less crypto exchange adapters."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from typing import Any, ClassVar

import pandas as pd
import requests

from dal.interfaces.source import FetchRequest, FetchResult, SourceFetchError

_OHLCV = ["open", "high", "low", "close", "volume"]


class KlinesAdapter:
    """Paged download of candles: oldest first, until the requested end."""

    SOURCE_ID: ClassVar[str]
    TIMEFRAME_MAP: ClassVar[dict[str, str]]
    COLUMNS: ClassVar[list[str]]  # row order of the exchange, first is time in ms
    PAGE: ClassVar[int]

    def __init__(
        self, request_timeout: int = 30, rate_limit_delay: float = 0.2
    ) -> None:
        self._timeout = request_timeout
        self._delay = rate_limit_delay

    @property
    def source_id(self) -> str:
        return self.SOURCE_ID

    def supports(self, asset_id: str) -> bool:
        raise NotImplementedError

    def _call(
        self, asset_id: str, interval: str, start_ms: int, end_ms: int
    ) -> tuple[str, dict[str, Any]]:
        """URL and parameters of one page."""
        raise NotImplementedError

    def fetch(self, request: FetchRequest) -> FetchResult:
        """Fetch every candle from ``start`` to ``end``, both days included."""
        if not self.supports(request.asset_id):
            raise self._refusal(f"unsupported asset {request.asset_id}")
        if request.timeframe not in self.TIMEFRAME_MAP:
            raise self._refusal(f"unsupported timeframe {request.timeframe}")
        interval = self.TIMEFRAME_MAP[request.timeframe]
        cursor = int(pd.Timestamp(request.start, tz="UTC").timestamp() * 1000)
        last = pd.Timestamp(request.end, tz="UTC") + pd.Timedelta(days=1)
        end_ms = int(last.timestamp() * 1000) - 1

        digest = hashlib.sha256()
        rows: list[list[Any]] = []
        while cursor <= end_ms:
            url, params = self._call(request.asset_id, interval, cursor, end_ms)
            raw = self._get(url, params)
            digest.update(raw)
            page = json.loads(raw)
            if not isinstance(page, list):
                raise self._refusal("unexpected answer")
            rows += page
            if len(page) < self.PAGE:
                break
            following = int(page[-1][0]) + 1
            if following <= cursor:
                raise self._refusal("paging does not advance")
            cursor = following
            time.sleep(self._delay)

        if not rows:
            raise self._refusal(f"no data for {request.asset_id} in this period")
        width = len(self.COLUMNS)
        df = pd.DataFrame([r[:width] for r in rows], columns=self.COLUMNS)
        df.index = pd.DatetimeIndex(pd.to_datetime(df.pop("time"), unit="ms", utc=True))
        df.index.name = None
        df = df[_OHLCV].astype("float64").sort_index()
        df = df[~df.index.duplicated(keep="first")]
        return FetchResult(
            data=df,
            source_id=self.source_id,
            status="success",
            rows=len(df),
            fetched_at=datetime.now(UTC),
            hash=digest.hexdigest(),
            timeframe=request.timeframe,
        )

    def _get(self, url: str, params: dict[str, Any]) -> bytes:
        try:
            response = requests.get(url, params=params, timeout=self._timeout)
        except requests.RequestException as exc:
            raise SourceFetchError(
                f"{self.source_id}: {type(exc).__name__}", source_id=self.source_id
            ) from exc
        if response.status_code != 200:
            raise SourceFetchError(
                f"{self.source_id}: HTTP {response.status_code}",
                source_id=self.source_id,
                retryable=response.status_code == 429 or response.status_code >= 500,
            )
        return response.content

    def _refusal(self, message: str) -> SourceFetchError:
        return SourceFetchError(
            f"{self.source_id}: {message}", source_id=self.source_id, retryable=False
        )

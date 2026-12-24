"""DAL → DQF explicit timeframe mapping tests (lot 3)."""

from __future__ import annotations

import pandas as pd
import pytest
from dqf import DQFMode
from dqf.checks.check_3_calendar import TIMEFRAMES, CalendarAlignmentCheck

from dal.adapters.dukascopy import DukascopyAdapter
from dal.adapters.kraken import KrakenAdapter
from dal.adapters.yahoo import YahooAdapter
from dal.core.pipeline import DAL_TO_DQF_TIMEFRAME, to_dqf_timeframe


def _df() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=5, freq="D", tz="UTC")
    close = [100.0, 101.0, 102.0, 103.0, 104.0]
    return pd.DataFrame(
        {
            "open": close,
            "high": [x + 1 for x in close],
            "low": [x - 1 for x in close],
            "close": close,
            "volume": [1000.0] * 5,
        },
        index=dates,
    )


def test_every_adapter_timeframe_is_in_dal_table() -> None:
    adapter_codes: set[str] = set()
    for adapter in (KrakenAdapter, YahooAdapter, DukascopyAdapter):
        adapter_codes.update(adapter.TIMEFRAME_MAP)
    assert adapter_codes <= set(DAL_TO_DQF_TIMEFRAME)


@pytest.mark.parametrize(
    ("dal_code", "dqf_code"),
    [
        ("1M", "1m"),
        ("2M", "2m"),
        ("5M", "5m"),
        ("15M", "15m"),
        ("30M", "30m"),
        ("90M", "90m"),
        ("1H", "1h"),
        ("4H", "4h"),
        ("1D", "1d"),
        ("5D", "5d"),
        ("1W", "1w"),
        ("1Mo", "1mo"),
        ("3Mo", "3mo"),
    ],
)
def test_conversion_is_accepted_by_dqf(dal_code: str, dqf_code: str) -> None:
    assert to_dqf_timeframe(dal_code) == dqf_code
    assert dqf_code in TIMEFRAMES
    result = CalendarAlignmentCheck().run(
        data=_df(),
        mode=DQFMode.CERTIFICATION,
        calendar="CRYPTO_247",
        timeframe=dqf_code,
    )
    assert "Invalid timeframe" not in result.message
    assert "ERROR_MISSING_METADATA: timeframe" not in result.message


def test_minute_and_month_are_distinct_codes() -> None:
    assert to_dqf_timeframe("1M") == "1m"
    assert to_dqf_timeframe("1Mo") == "1mo"

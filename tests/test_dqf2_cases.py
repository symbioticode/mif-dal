"""Six end-to-end cases against DQF 2.0.0 via the public DAL API."""

from __future__ import annotations

import pandas as pd
import pytest

from dal import DAL, DALConfig, DALHandoffError
from dal.adapters.in_memory import InMemorySource


def _daily(start: str = "2024-01-01", periods: int = 20) -> pd.DataFrame:
    dates = pd.date_range(start, periods=periods, freq="D", tz="UTC")
    close = [100.0 + i for i in range(periods)]
    return pd.DataFrame(
        {
            "open": close,
            "high": [x + 1 for x in close],
            "low": [x - 1 for x in close],
            "close": close,
            "volume": [1000.0] * periods,
        },
        index=dates,
    )


def _weekdays(start: str = "2024-01-02", periods: int = 20) -> pd.DataFrame:
    dates = pd.bdate_range(start, periods=periods, tz="UTC")
    close = [100.0 + i for i in range(periods)]
    return pd.DataFrame(
        {
            "open": close,
            "high": [x + 1 for x in close],
            "low": [x - 1 for x in close],
            "close": close,
            "volume": [1000.0] * periods,
        },
        index=dates,
    )


def _dal(df: pd.DataFrame, asset: str = "X") -> DAL:
    return DAL(DALConfig(), (InMemorySource("mem", {asset: df}),))


def _certified(dal: DAL, *, calendar: str, start: str, end: str, timeframe: str = "1D"):
    return dal.get_certified_stream(
        asset_id="X",
        source_preference=["mem"],
        start=start,
        end=end,
        calendar=calendar,
        timeframe=timeframe,
        dqf_version_target="2.0.0",
    )


def test_crypto_healthy_daily_is_pass_certified() -> None:
    h = _certified(
        _dal(_daily()), calendar="CRYPTO_247", start="2024-01-01", end="2024-01-20"
    )
    assert h.dqf_status == "PASS"
    assert h.dqf_report.is_certified is True
    assert h.dqf_report.overall_status == "CERTIFIED"


def test_crypto_missing_bar_is_dqf_void() -> None:
    df = _daily().drop(pd.Timestamp("2024-01-11", tz="UTC"))
    with pytest.raises(DALHandoffError) as exc:
        _certified(
            _dal(df),
            calendar="CRYPTO_247",
            start="2024-01-01",
            end="2024-01-20",
        )
    assert exc.value.reason == "DQF_VOID"
    assert exc.value.dqf_report is not None


def _frozen_six() -> pd.DataFrame:
    df = _daily()
    df.iloc[5:11] = df.iloc[5].values
    return df


def test_six_frozen_bars_certification_is_dqf_fail() -> None:
    with pytest.raises(DALHandoffError) as exc:
        _certified(
            _dal(_frozen_six()),
            calendar="CRYPTO_247",
            start="2024-01-01",
            end="2024-01-20",
        )
    assert exc.value.reason == "DQF_FAIL"


def test_six_frozen_bars_diagnostic_is_dqf_fail() -> None:
    with pytest.raises(DALHandoffError) as exc:
        _dal(_frozen_six()).get_diagnostic_stream(
            asset_id="X",
            source_preference=["mem"],
            start="2024-01-01",
            end="2024-01-20",
            calendar="CRYPTO_247",
        )
    assert exc.value.reason == "DQF_FAIL"


def test_nyse_weekdays_certification_is_dqf_uncertified() -> None:
    with pytest.raises(DALHandoffError) as exc:
        _certified(
            _dal(_weekdays()),
            calendar="NYSE",
            start="2024-01-01",
            end="2024-02-28",
        )
    assert exc.value.reason == "DQF_UNCERTIFIED"


def test_nyse_with_weekends_certification_is_dqf_void() -> None:
    with pytest.raises(DALHandoffError) as exc:
        _certified(
            _dal(_daily()),
            calendar="NYSE",
            start="2024-01-01",
            end="2024-01-20",
        )
    assert exc.value.reason == "DQF_VOID"


def test_nyse_weekdays_diagnostic_is_pass_not_certified() -> None:
    h = _dal(_weekdays()).get_diagnostic_stream(
        asset_id="X",
        source_preference=["mem"],
        start="2024-01-01",
        end="2024-02-28",
        calendar="NYSE",
    )
    assert h.dqf_status == "PASS"
    assert h.dqf_report.is_certified is False

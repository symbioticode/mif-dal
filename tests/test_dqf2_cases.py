"""End-to-end cases against DQF 2.1.0 via the public DAL API."""

from __future__ import annotations

import pandas as pd
import pytest
from dqf.utils.sessions import WEEKDAY_CLOSURES

from dal import DAL, DALConfig, DALHandoffError
from dal.adapters.in_memory import InMemorySource

VENUES = ("NYSE", "LSE", "EURONEXT", "TSE", "HKEX", "SSE")


def _frame(dates: pd.DatetimeIndex) -> pd.DataFrame:
    close = [100.0 + i for i in range(len(dates))]
    return pd.DataFrame(
        {
            "open": close,
            "high": [x + 1 for x in close],
            "low": [x - 1 for x in close],
            "close": close,
            "volume": [1000.0] * len(dates),
        },
        index=dates,
    )


def _daily(start: str = "2024-01-01", periods: int = 20) -> pd.DataFrame:
    return _frame(pd.date_range(start, periods=periods, freq="D", tz="UTC"))


def _weekdays(start: str = "2024-01-02", periods: int = 20) -> pd.DataFrame:
    return _frame(pd.bdate_range(start, periods=periods, tz="UTC"))


def _sessions(calendar: str) -> pd.DatetimeIndex:
    days = pd.bdate_range("2024-01-01", "2024-12-31")
    closed = pd.to_datetime(WEEKDAY_CLOSURES[calendar].split(), format="%Y%m%d")
    return days.difference(closed).tz_localize("UTC")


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
        dqf_version_target="2.1.0",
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


def test_nyse_weekdays_with_holidays_is_dqf_void() -> None:
    with pytest.raises(DALHandoffError) as exc:
        _certified(
            _dal(_weekdays()),
            calendar="NYSE",
            start="2024-01-01",
            end="2024-02-28",
        )
    assert exc.value.reason == "DQF_VOID"


def test_nyse_real_sessions_is_pass_certified() -> None:
    h = _certified(
        _dal(_frame(_sessions("NYSE"))),
        calendar="NYSE",
        start="2024-01-01",
        end="2024-12-31",
    )
    assert h.dqf_status == "PASS"
    assert h.dqf_report.is_certified is True
    assert h.coverage == "FULL"


def test_nyse_missing_session_is_dqf_void() -> None:
    dates = _sessions("NYSE")
    with pytest.raises(DALHandoffError) as exc:
        _certified(
            _dal(_frame(dates.delete(20))),
            calendar="NYSE",
            start="2024-01-01",
            end="2024-12-31",
        )
    assert exc.value.reason == "DQF_VOID"


def test_nyse_hourly_is_dqf_uncertified() -> None:
    with pytest.raises(DALHandoffError) as exc:
        _certified(
            _dal(_frame(_sessions("NYSE"))),
            calendar="NYSE",
            start="2024-01-01",
            end="2024-12-31",
            timeframe="1H",
        )
    assert exc.value.reason == "DQF_UNCERTIFIED"


def test_forex_daily_healthy_is_pass_certified() -> None:
    dates = pd.bdate_range("2024-01-01", "2024-12-31", tz="UTC")
    h = _certified(
        _dal(_frame(dates)),
        calendar="FOREX_245",
        start="2024-01-01",
        end="2024-12-31",
    )
    assert h.dqf_status == "PASS"
    assert h.dqf_report.is_certified is True
    assert h.coverage == "FULL"


@pytest.mark.parametrize("venue", VENUES)
def test_venue_real_sessions_is_pass_full(venue: str) -> None:
    h = _certified(
        _dal(_frame(_sessions(venue))),
        calendar=venue,
        start="2024-01-01",
        end="2024-12-31",
    )
    assert h.dqf_status == "PASS"
    assert h.dqf_report.is_certified is True
    assert h.coverage == "FULL"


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

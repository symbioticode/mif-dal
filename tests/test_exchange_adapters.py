"""Binance, Bitfinex and Yahoo equities: offline tests on invented answers."""

import json
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from dal.adapters import BinanceAdapter, BitfinexAdapter, YahooAdapter
from dal.interfaces.source import FetchRequest, Source, SourceFetchError

DAY = 86_400_000
T0 = int(pd.Timestamp("2024-01-01", tz="UTC").timestamp() * 1000)


def exchange(rows):
    """Fake server: honours start, end and limit of either exchange."""

    def get(url, params, timeout):
        start = params.get("startTime", params.get("start"))
        end = params.get("endTime", params.get("end"))
        page = [r for r in rows if start <= r[0] <= end][: params["limit"]]
        return MagicMock(status_code=200, content=json.dumps(page).encode())

    return get


def fetch(adapter, rows, asset, start="2024-01-01", end="2024-01-05", tf="1D"):
    with (
        patch("dal.adapters._klines.requests.get", side_effect=exchange(rows)) as get,
        patch("dal.adapters._klines.time.sleep"),
    ):
        return adapter.fetch(FetchRequest(asset, start, end, tf)), get


BINANCE = [[T0 + i * DAY, "10", "12", "9", "11", "5", 0, "x"] for i in range(10)]
# time, open, close, high, low, volume
BITFINEX = [[T0 + i * DAY, 10, 11, 12, 9, 5] for i in range(10)]


@pytest.mark.parametrize(
    ("adapter", "rows", "asset"),
    [
        (BinanceAdapter(), BINANCE, "BTC-USDT"),
        (BitfinexAdapter(), BITFINEX, "XAUT-USD"),
    ],
)
class TestExchanges:
    def test_columns_are_read_in_the_right_order(self, adapter, rows, asset):
        result, _ = fetch(adapter, rows, asset)
        assert isinstance(adapter, Source)
        assert result.data.iloc[0].to_dict() == {
            "open": 10.0,
            "high": 12.0,
            "low": 9.0,
            "close": 11.0,
            "volume": 5.0,
        }
        assert (result.data.dtypes == "float64").all()

    def test_both_end_days_are_included(self, adapter, rows, asset):
        result, _ = fetch(adapter, rows, asset)
        days = [str(d.date()) for d in result.data.index]
        assert days == [f"2024-01-0{i}" for i in range(1, 6)]
        assert result.status == "success" and len(result.hash) == 64

    def test_paging_gives_every_bar_once(self, adapter, rows, asset):
        with patch.object(type(adapter), "PAGE", 2):
            result, get = fetch(adapter, rows, asset)
        assert result.rows == 5 and get.call_count == 3
        assert result.data.index.is_unique

    def test_empty_answer_is_an_explicit_error(self, adapter, rows, asset):
        with pytest.raises(SourceFetchError, match="no data"):
            fetch(adapter, [], asset)

    @pytest.mark.parametrize(
        ("code", "retry"), [(429, True), (503, True), (403, False)]
    )
    def test_http_errors(self, adapter, rows, asset, code, retry):
        answer = MagicMock(status_code=code, content=b"")
        request = FetchRequest(asset, "2024-01-01", "2024-01-02")
        with (
            patch("dal.adapters._klines.requests.get", return_value=answer),
            pytest.raises(SourceFetchError, match=str(code)) as error,
        ):
            adapter.fetch(request)
        assert error.value.retryable is retry


def test_supported_pairs():
    assert BinanceAdapter().supports("PAXG-BTC")
    assert not BinanceAdapter().supports("BTC-USD")  # USDT is not USD
    assert not BitfinexAdapter().supports("PAXG-USD")


def _bars(start, n):
    index = pd.date_range(start, periods=n, freq="B")
    return pd.DataFrame(
        {"Open": 10.0, "High": 12.0, "Low": 9.0, "Close": 11.0, "Volume": 5}, index
    )


class TestYahooEquities:
    def test_spy_is_supported_and_extra_symbols_too(self):
        assert YahooAdapter().supports("SPY")
        assert not YahooAdapter().supports("BRK-B")
        assert YahooAdapter(extra_symbols={"BRK-B": "BRK-B"}).supports("BRK-B")

    def test_last_requested_day_is_included(self):
        request = FetchRequest("SPY", "2024-12-02", "2024-12-31")
        with patch("yfinance.download", return_value=_bars("2024-12-02", 30)) as call:
            result = YahooAdapter().fetch(request)
        assert call.call_args.kwargs["end"] == "2025-01-01"
        assert str(result.data.index[-1].date()) == "2024-12-31"

    def test_unadjusted_fallback_is_never_used_for_equities(self):
        request = FetchRequest("SPY", "2024-12-02", "2024-12-06")
        with (
            patch("yfinance.download", return_value=_bars("2024-12-02", 5)),
            patch.object(YahooAdapter, "_fallback_fetch") as fallback,
        ):
            result = YahooAdapter().fetch(request)
        fallback.assert_not_called()
        assert result.rows == 5


@pytest.mark.network
@pytest.mark.parametrize(
    ("adapter", "asset"),
    [(BinanceAdapter(), "PAXG-USDT"), (BitfinexAdapter(), "BTC-USD")],
)
def test_real_daily_history(adapter, asset, skip_if_no_network):
    result = adapter.fetch(FetchRequest(asset, "2021-01-01", "2021-12-31"))
    assert result.rows == 365

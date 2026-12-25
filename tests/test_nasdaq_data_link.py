"""NasdaqDataLinkAdapter — synthetic responses only, no network and no real price."""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest
import requests

from dal.adapters.nasdaq_data_link import NasdaqDataLinkAdapter
from dal.core.config import DALConfig
from dal.core.sources import _check_completeness, resolve_and_fetch
from dal.exceptions import DALHandoffError
from dal.interfaces.source import FetchRequest, Source, SourceFetchError

KEY = "SECRET-TEST-KEY"
REQ = FetchRequest(asset_id="AAPL", start="2016-01-01", end="2016-01-10")
WIKI = ["date", "adj_open", "adj_high", "adj_low", "adj_close", "adj_volume"]
SEP = ["date", "open", "high", "low", "close", "volume", "closeadj"]


class _Response:
    def __init__(self, payload: Any, status: int = 200) -> None:
        self.status_code, self._payload = status, payload

    def json(self) -> Any:
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def _page(columns: list[str], rows: list[list[Any]], cursor: str | None = None) -> Any:
    return {
        "datatable": {"data": rows, "columns": [{"name": c} for c in columns]},
        "meta": {"next_cursor_id": cursor},
    }


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Any:
    calls: list[dict[str, Any]] = []

    def install(*responses: Any) -> list[dict[str, Any]]:
        queue = list(responses)

        def get(url: str, **kwargs: Any) -> Any:
            calls.append({"url": url, **kwargs, "params": dict(kwargs["params"])})
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        monkeypatch.setattr(requests, "get", get)
        return calls

    return install


def test_pages_are_joined_sorted_and_key_stays_in_header(serve: Any) -> None:
    late, early = ["2016-01-05", 2, 3, 1, 2, 9], ["2016-01-04", 1, 2, 1, 2, 8]
    calls = serve(_Response(_page(WIKI, [late], "c")), _Response(_page(WIKI, [early])))
    src = NasdaqDataLinkAdapter("WIKI/PRICES", api_key=KEY)
    res = src.fetch(REQ)
    assert isinstance(src, Source)
    assert list(res.data.columns) == ["open", "high", "low", "close", "volume"]
    assert [str(d.date()) for d in res.data.index] == ["2016-01-04", "2016-01-05"]
    assert str(res.data.index.tz) == "UTC"
    assert calls[1]["params"]["qopts.cursor_id"] == "c"
    for call in calls:
        assert call["headers"] == {"X-Api-Token": KEY}
        assert KEY not in call["url"] + str(call["params"])
    assert KEY not in repr(src)


def test_hash_ignores_page_order(serve: Any) -> None:
    a, b = ["2016-01-04", 1, 2, 1, 2, 8], ["2016-01-05", 2, 3, 1, 2, 9]
    serve(_Response(_page(WIKI, [a, b])), _Response(_page(WIKI, [b, a])))
    src = NasdaqDataLinkAdapter("WIKI/PRICES", api_key=KEY)
    assert src.fetch(REQ).hash == src.fetch(REQ).hash


def test_sharadar_is_adjusted_for_dividends(serve: Any) -> None:
    serve(_Response(_page(SEP, [["2016-01-04", 100, 110, 90, 100, 5, 50]])))
    row = NasdaqDataLinkAdapter("SHARADAR/SEP", api_key=KEY).fetch(REQ).data.iloc[0]
    assert row.tolist() == [50, 55, 45, 50, 5]


def test_wiki_share_class_uses_underscore(serve: Any) -> None:
    calls = serve(_Response(_page(WIKI, [["2016-01-04", 1, 2, 1, 2, 8]])))
    req = FetchRequest(asset_id="BRK.B", start="2016-01-01", end="2016-01-10")
    NasdaqDataLinkAdapter("WIKI/PRICES", api_key=KEY).fetch(req)
    assert calls[0]["params"]["ticker"] == "BRK_B"


@pytest.mark.parametrize(
    "response",
    [
        _Response(_page(WIKI, [])),
        _Response(_page(SEP, [])),
        _Response({"quandl_error": {"message": KEY}}, 403),
        _Response(None),
        _Response({"unexpected": 1}),
        requests.ConnectionError(KEY),
    ],
)
def test_failures_raise_without_the_key(serve: Any, response: Any) -> None:
    serve(response)
    with pytest.raises(SourceFetchError) as err:
        NasdaqDataLinkAdapter("WIKI/PRICES", api_key=KEY).fetch(REQ)
    assert KEY not in str(err.value)
    assert err.value.__cause__ is None or KEY not in str(err.value.__cause__)


def test_missing_key_and_wrong_timeframe_make_no_call(serve: Any) -> None:
    calls = serve()
    with pytest.raises(SourceFetchError, match="API key missing"):
        NasdaqDataLinkAdapter("WIKI/PRICES", api_key="").fetch(REQ)
    with pytest.raises(SourceFetchError, match="not daily"):
        NasdaqDataLinkAdapter("WIKI/PRICES", api_key=KEY).fetch(
            FetchRequest("AAPL", "2016-01-01", "2016-01-10", "1H")
        )
    assert calls == []
    with pytest.raises(ValueError, match="Unsupported table"):
        NasdaqDataLinkAdapter("SHARADAR/SF1", api_key=KEY)


def test_supports_is_syntactic() -> None:
    src = NasdaqDataLinkAdapter("SHARADAR/SEP", api_key=KEY)
    assert src.supports("AAPL") and src.supports("BRK.B")
    assert not any(src.supports(x) for x in ("BTC-USD", "EURUSD=X", "aapl", "", "A&b"))


def _frame(start: str, end: str, holidays: tuple[str, ...] = ()) -> pd.DataFrame:
    days = pd.bdate_range(start, end).difference(pd.to_datetime(list(holidays)))
    return pd.DataFrame({"close": 1.0}, index=days.tz_localize("UTC"))


def test_coverage_counts_exchange_sessions() -> None:
    # 1 January and the weekend are not missing sessions.
    df = _frame("2016-01-04", "2016-01-15")
    full = _check_completeness(df, "2016-01-01", "2016-01-17", "NYSE")
    assert (full.coverage, full.truncated_days) == ("FULL", 0)
    late = _check_completeness(df.iloc[1:], "2016-01-01", "2016-01-17", "NYSE")
    assert (late.coverage, late.truncated_days) == ("PARTIAL", 1)
    short = _check_completeness(df.iloc[:3], "2016-01-01", "2016-01-17", "NYSE")
    assert (short.coverage, short.truncated_days) == ("DEGRADED", 7)
    crypto = _check_completeness(df, "2016-01-01", "2016-01-17", "CRYPTO_247")
    assert (crypto.coverage, crypto.truncated_days) == ("DEGRADED", 5)


@pytest.mark.parametrize(("status", "attempts"), [(403, 1), (429, 1), (503, 4)])
def test_only_transient_errors_are_retried(
    serve: Any, status: int, attempts: int
) -> None:
    calls = serve(*[_Response({}, status)] * 4)
    with pytest.raises(DALHandoffError) as err:
        resolve_and_fetch(
            request=REQ,
            sources=(NasdaqDataLinkAdapter("WIKI/PRICES", api_key=KEY),),
            config=DALConfig(),
        )
    assert err.value.reason == "ALL_SOURCES_FAILED"
    assert len(calls) == attempts


@pytest.mark.network
def test_real_nasdaq_wiki_smoke() -> None:
    """Real smoke test; skipped by default and without a local API key."""
    from dal.adapters.nasdaq_data_link import _load_api_key

    if not _load_api_key():
        pytest.skip("NASDAQ_DATA_LINK_API_KEY or ~/.nasdaq/data_link_apikey absent")
    src = NasdaqDataLinkAdapter("WIKI/PRICES")
    res = src.fetch(FetchRequest("AAPL", "2016-01-04", "2016-01-08"))
    assert res.status == "success"
    assert res.rows == 5
    assert list(res.data.columns) == ["open", "high", "low", "close", "volume"]

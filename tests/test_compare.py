"""compare_streams: synthetic data only."""

import numpy as np
import pandas as pd
import pytest

from dal import compare_streams


@pytest.fixture
def bars() -> pd.DataFrame:
    index = pd.date_range("2024-01-01", periods=60, tz="UTC")
    rng = np.random.default_rng(1)
    close = pd.Series(100 * np.exp(rng.normal(0, 0.01, 60).cumsum()), index)
    return pd.DataFrame(
        {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close}
    )


def test_identical_streams_agree(bars):
    assert not compare_streams(bars, bars)["suspect"].any()


def test_false_high_names_the_bar(bars):
    bad = bars.copy()
    bad.iloc[30, 1] *= 1.69
    out = compare_streams(bad, bars)
    assert list(out.index[out["suspect"]]) == [bars.index[30]]


def test_unadjusted_split_is_not_suspect(bars):
    raw = bars.copy()
    raw.iloc[:30] *= 4
    out = compare_streams(raw, bars)
    assert out["split"].sum() == 1 and not out["suspect"].any()


def test_slow_dividend_adjustment_is_not_suspect(bars):
    adjusted = bars.mul(np.linspace(0.9, 1, 60), axis=0)
    assert not compare_streams(adjusted, bars)["suspect"].any()


def test_no_common_bar_is_never_an_agreement(bars):
    with pytest.raises(ValueError, match="no common"):
        compare_streams(bars, bars.shift(100, freq="D"))

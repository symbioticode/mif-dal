"""Compare two sources of the same asset. Reports, never corrects."""

from __future__ import annotations

import numpy as np
import pandas as pd

from dal.core.handoff import DALHandoff


def compare_streams(
    a: DALHandoff | pd.DataFrame, b: DALHandoff | pd.DataFrame, threshold: float = 0.05
) -> pd.DataFrame:
    """Bar-by-bar gap between two streams, on their common timestamps.

    Works when one source adjusts for dividends or splits and the other does not,
    because it compares each bar's range and its close-to-close change, not levels.

    Columns:
        range, change: absolute difference between the two sources (log scale).
        split: the change differs by a whole-number ratio while the bar itself
            agrees, so one source does not adjust for a stock split.
        suspect: the gap exceeds ``threshold`` and is not a split.

    Two sources do not say which one is wrong; a third one does. The default
    threshold suits daily bars. No common bar raises ``ValueError``, so an empty
    comparison is never read as an agreement.
    """
    x, y = (s.stream if isinstance(s, DALHandoff) else s for s in (a, b))
    x, y = x.align(y, join="inner", axis=0)
    if x.empty:
        raise ValueError("the two streams have no common timestamp")
    out = pd.DataFrame(
        {
            "range": (np.log(x.high / x.low) - np.log(y.high / y.low)).abs(),
            "change": (np.log(x.close).diff() - np.log(y.close).diff()).abs(),
        }
    )
    ratio = np.exp(out["change"])
    whole = (ratio / ratio.round() - 1).abs() < 0.02
    out["split"] = (ratio > 1.9) & whole & (out["range"] <= threshold)
    out["suspect"] = (out["range"] > threshold) | (
        (out["change"] > threshold) & ~out["split"]
    )
    return out

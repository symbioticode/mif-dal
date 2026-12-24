"""Cold-start : à lancer hors du dépôt, sur le wheel installé seul. Usage : python coldstart_smoke.py <version attendue>"""
import sys
from pathlib import Path

import pandas as pd

import dal
from dal import DAL, DALConfig
from dal.adapters import DukascopyAdapter, KrakenAdapter, YahooAdapter  # noqa: F401
from dal.adapters.in_memory import InMemorySource

assert "site-packages" in Path(dal.__file__).parts, f"dépôt local importé : {dal.__file__}"

index = pd.date_range("2024-01-01", "2024-01-31", tz="UTC")
price = [100.0 + i for i in range(len(index))]
df = pd.DataFrame(
    {"open": price, "high": [p + 1 for p in price], "low": [p - 1 for p in price],
     "close": price, "volume": 1.0},
    index=index,
)
handoff = DAL(DALConfig(), sources=(InMemorySource("mem", {"X": df}),)).get_certified_stream(
    asset_id="X", source_preference=["mem"], start="2024-01-01", end="2024-01-31",
    calendar="CRYPTO_247", dqf_version_target="2.0.0", timeframe="1D",
)
assert handoff.dqf_status == "PASS", handoff.dqf_status
assert handoff.dal_version == sys.argv[1], handoff.dal_version
print("COLDSTART OK", handoff.dal_version, handoff.assembly_hash[:16])

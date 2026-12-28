# MIF-DAL — Data Abstraction Layer

[![Tests](https://github.com/symbioticode/mif-dal/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/symbioticode/mif-dal/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/mif-dal)](https://pypi.org/project/mif-dal/)
[![Python versions](https://img.shields.io/pypi/pyversions/mif-dal)](https://pypi.org/project/mif-dal/)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow)](https://github.com/symbioticode/mif-dal/blob/main/LICENSE)
[![Changelog](https://img.shields.io/badge/changelog-md-blue)](https://github.com/symbioticode/mif-dal/blob/main/CHANGELOG.md)

**mif-dal** is the data assembly layer of the [MIF ecosystem](#the-mif-ecosystem).
It fetches OHLCV market data from external sources, certifies it through
[mif-dqf](https://github.com/symbioticode/mif-dqf), and delivers an immutable,
hash-anchored result ready for metric computation.

---

## Why mif-dal?

Quantitative research fails silently when its data foundation is uncertain.
A strategy that looks profitable on Yahoo Finance data may behave differently
on Kraken data — same asset, different gaps, different fills, different hashes.

**mif-dal makes data provenance explicit and mandatory:**

- Every stream carries an `assembly_hash`: SHA-256 of the values received, before any check.
  The same prices give the same hash. If a source changes its prices, the hash changes.
- Physical validity is guaranteed by [mif-dqf](https://github.com/symbioticode/mif-dqf)
  before any data reaches your computation layer.
- Source fallback is recorded, not hidden. If Kraken was unavailable and Yahoo
  was used instead, that decision is in the `source_manifest`.
- The output — `DALHandoff` — is frozen. It cannot be mutated after emission.

---

## The MIF Ecosystem

```
External data sources
        ↓
[mif-dal]   assembles stream, computes assembly_hash, delegates to mif-dqf
        ↓ DALHandoff
[mif-dqf]   certifies physical validity (OHLCV physics, calendar, gaps)
        ↓ DQFReport embedded in DALHandoff
[mif-core]  qualifies metrics and strategies (PyPI: mif-foundation)
        ↓ MIFCertification
[QAAF Studio]  research layer (QS-PAF, QS-MÉTIS)
```

**mif-dal sits between your data sources and your computation.**
It does not evaluate strategies. It does not qualify asset pairs.
It answers one question: *"Can I assemble a reproducible, certified OHLCV stream
from available sources for this asset and date range?"*

---

## Installation

```bash
pip install mif-dal
```

Requires Python 3.11+ and `mif-dqf >= 3.0.0, < 4.0.0` (installed automatically).

### Optional: Dukascopy adapter

The Dukascopy adapter requires Node.js and `dukascopy-node`:

```bash
npm install -g dukascopy-node
```

---

## Quick Start

```python
from dal import DAL, DALConfig
from dal.adapters import KrakenAdapter, YahooAdapter

config = DALConfig()
dal = DAL(config, sources=(KrakenAdapter(), YahooAdapter()))

# One call per asset — caller composes the pair (architectural decision D-DAL-007)
h_paxg = dal.get_certified_stream(
    asset_id="PAXG-USD",
    source_preference=["kraken", "yahoo"],
    start="2024-01-01",
    end="2024-12-31",
    calendar="CRYPTO_247",
    timeframe="1D",
    dqf_version_target="3.0.0",
)

h_btc = dal.get_certified_stream(
    asset_id="BTC-USD",
    source_preference=["kraken", "yahoo"],
    start="2024-01-01",
    end="2024-12-31",
    calendar="CRYPTO_247",
    timeframe="1D",
    dqf_version_target="3.0.0",
)

# Caller constructs the ratio
prices_pair = h_paxg.stream["close"] / h_btc.stream["close"]

print(f"DQF status : {h_paxg.dqf_status} / {h_btc.dqf_status}")
print(f"AQI        : {h_paxg.aqi:.0f} / {h_btc.aqi:.0f}")
print(f"Hash PAXG  : {h_paxg.assembly_hash[:16]}...")
print(f"Hash BTC   : {h_btc.assembly_hash[:16]}...")
```

> **Certifiable calendars (DQF 3.0.0):** daily (`1D`) bars for `NYSE`, `LSE`,
> `EURONEXT`, `TSE`, `HKEX`, `SSE`, `FOREX_245` (including the Dukascopy forex
> majors) and `CRYPTO_247` can be `PASS` and certified. Use real exchange
> sessions for equities; intraday bars of those venues or dates outside the
> frozen DQF calendar table return `DQF_UNCERTIFIED`.

### Diagnostic mode (exploratory, no version enforcement)

```python
h = dal.get_diagnostic_stream(
    asset_id="BTC-USD",
    source_preference=["yahoo"],
    start="2023-01-01",
    end="2023-12-31",
    calendar="CRYPTO_247",
    timeframe="1D",
)
print(h.dqf_report)
```

---

## The DALHandoff Object

Every successful call returns a `DALHandoff` — a frozen dataclass with 15 fields:

| Field | Type | Description |
|---|---|---|
| `stream` | `pd.DataFrame` | OHLCV, UTC DatetimeIndex, no NaN, sorted ascending |
| `asset_id` | `str` | e.g. `"PAXG-USD"` |
| `calendar` | `str` | Declared calendar; `CRYPTO_247` and daily (`1D`) `NYSE`/`LSE`/`EURONEXT`/`TSE`/`HKEX`/`SSE`/`FOREX_245` are certifiable |
| `assembly_hash` | `str` | SHA-256 of the values received (`mif-hash-v2`) |
| `handoff_timestamp` | `datetime` | UTC emission time |
| `dal_version` | `str` | mif-dal package version |
| `source_manifest` | `tuple` | Immutable record of sources used and fallback chain |
| `coverage` | `str` | `FULL` / `PARTIAL` / `DEGRADED` |
| `truncated_days` | `int` | 0 if FULL |
| `dqf_status` | `str` | `PASS` or `WARNING` |
| `dqf_mpi` | `float` | MIF Purity Index 0–100 (from mif-dqf) |
| `dqf_version` | `str` | mif-dqf version used |
| `dqf_version_target` | `str` | Minimum version declared by caller |
| `dqf_report` | `DQFReport` | Full mif-dqf report |
| `aqi` | `float` | Assembly Quality Index 0–100 |

`DALHandoff` is `frozen=True`. It cannot be mutated after emission.

---

## Assembly Quality Index (AQI)

AQI measures how much intervention was required to assemble the stream.
100 = preferred source, full range, no retries. Lower = more intervention.

| AQI | Label | Meaning |
|---|---|---|
| 100 | EXCELLENT | Preferred source, full range, no retries |
| 80–99 | GOOD | Minor fallback or single retry |
| 60–79 | ADVISORY | Fallback + partial range |
| < 60 | REVIEW | Heavy intervention — investigate |

AQI is on the D-SIG Standard v0.5 0–100 scale and can be used directly
as a `dimensions` entry in a D-SIG signal.

---

## Available Sources

| Source | Adapter | Assets | Notes |
|---|---|---|---|
| Kraken | `KrakenAdapter` | Crypto pairs | Data available ~last 12 months |
| Yahoo Finance | `YahooAdapter` | Main US stocks and ETFs, Crypto; `extra_symbols` for more | Adjusted prices. Contains false highs and lows, and changes by about 1e-6 between downloads |
| Binance | `BinanceAdapter` | Crypto, quoted in USDT, USDC, FDUSD, BTC, ETH, BNB or EUR | Full history, no key. Licence CC BY-NC-SA 4.0 with extra terms: do not redistribute |
| Bitfinex | `BitfinexAdapter` | Crypto and XAUT, in US dollars | Full history, no key. PAXG not listed |
| Dukascopy | `DukascopyAdapter` | Forex, gold, silver, Crypto | Requires Node.js; bid prices |
| Nasdaq Data Link | `NasdaqDataLinkAdapter` | US equities | Daily only; WIKI/PRICES free until 2018-03-27, SHARADAR/SEP on subscription |
| In-memory | `InMemorySource` | Any | Testing and research |

Only the Binance licence was checked. Read the terms of the other sources before
sharing their data.

A source that fails is replaced by the next one. A source that returns an
incomplete range is kept: check `coverage` and `truncated_days`.

### Compare two sources

A certified stream has a valid shape; its prices can still be wrong. A second
source finds what one source cannot show:

```python
from dal import compare_streams

gaps = compare_streams(h_yahoo, h_binance)   # two handoffs or two DataFrames
print(gaps[gaps["suspect"]])                 # bars where the sources disagree
```

It reports and never corrects. Two sources do not say which one is wrong.

### Nasdaq Data Link adapter (daily US equities)

`WIKI/PRICES` is free and ends on 27 March 2018; `SHARADAR/SEP` requires a
subscription and covers current data (an account without it sees an empty sample,
which is an error, never an empty success). One adapter instance reads one table;
use `calendar="NYSE"` for Nasdaq-listed stocks (same sessions as NYSE).

```python
from dal import DAL, DALConfig
from dal.adapters import NasdaqDataLinkAdapter

# Key: NASDAQ_DATA_LINK_API_KEY, or ~/.nasdaq/data_link_apikey
# The key is sent only in the X-Api-Token header (never in URL/log/repr/manifest).
source = NasdaqDataLinkAdapter("WIKI/PRICES")  # or "SHARADAR/SEP"
dal = DAL(DALConfig(), sources=(source,))
h = dal.get_certified_stream(
    asset_id="AAPL",
    source_preference=["nasdaq-wiki-prices"],
    start="2016-01-04",
    end="2016-01-08",
    calendar="NYSE",
    timeframe="1D",
    dqf_version_target="3.0.0",
)
```

Prices are adjusted for splits and dividends like `YahooAdapter` (SEP uses
`closeadj / close` on the four prices; volume only split-adjusted). No real
Nasdaq/Sharadar prices are stored in this repository; tests use invented
responses, and the real smoke test is marked `network` and skipped without a key.

---

## Error Handling

```python
from dal.exceptions import DALHandoffError, DALVersionError, DALConfigError

try:
    h = dal.get_certified_stream(...)
except DALConfigError as e:
    # Missing or invalid configuration (e.g. calendar omitted)
    print(e)
except DALVersionError as e:
    # Installed mif-dqf < dqf_version_target
    print(e)
except DALHandoffError as e:
    # DQF refused (VOID/FAIL/UNCERTIFIED/bad signature) or all sources failed
    print(e.reason)          # DQF_VOID | DQF_FAIL | DQF_UNCERTIFIED | DQF_SIGNATURE | ALL_SOURCES_FAILED
    print(e.dqf_report)      # DQFReport when the failure comes from DQF
    print(e.source_failures) # list of per-source error details
```

Errors are atomic: either a complete `DALHandoff` is returned, or an exception
is raised. An incomplete date range is returned, with `coverage` set to `PARTIAL`
or `DEGRADED`.

---

## Development

```bash
git clone https://github.com/symbioticode/mif-dal.git
cd mif-dal
uv sync --extra dev
./scripts/dev.sh check   # Ruff + Mypy + Pytest
```

mif-dal does not ship a `flake.nix` at this stage, unlike mif-dqf — this is a
deliberate scope decision, not an oversight.

### Running tests

```bash
# Without network (fast, CI-suitable)
pytest tests/ -q

# With real network (Kraken, Yahoo, Dukascopy)
pytest tests/ --run-network
```

### Validation

```bash
python scripts/adversarial_dal_check_p3.py    # Adversarial suite (65 checks)
```

---

## Documentation

| Document | Description |
|---|---|
| [docs/API.md](https://github.com/symbioticode/mif-dal/blob/main/docs/API.md) | Full public API reference |
| [docs/ARCHITECTURE.md](https://github.com/symbioticode/mif-dal/blob/main/docs/ARCHITECTURE.md) | Pipeline, decisions, component map |
| [TROUBLESHOOTING.md](https://github.com/symbioticode/mif-dal/blob/main/TROUBLESHOOTING.md) | Common issues (Kraken limits, NixOS, Dukascopy) |
| [docs/DAL_SPECIFICATION_v1.0.md](https://github.com/symbioticode/mif-dal/blob/main/docs/DAL_SPECIFICATION_v1.0.md) | Formal specification — source of truth |

---

## Relationship to mif-dqf

mif-dal depends on [mif-dqf](https://github.com/symbioticode/mif-dqf) for
physical data validation. mif-dal calls mif-dqf internally — you do not need
to call mif-dqf directly when using mif-dal.

The `assembly_hash` computed by mif-dal is passed to mif-dqf as `raw_data_hash`,
so both layers anchor on the same SHA-256 value. The `MIF-UID` produced by
mif-dqf is included in `DALHandoff.dqf_report`.

### Revalidating a certification manually, outside mif-dal

If you hold a `DALHandoff`, you can revalidate it with `mif-dqf` alone. Give the
same calendar, timeframe and `mif-dqf` version:

```python
from dqf import DQFConfig, DQFMode, DQFValidator

validator = DQFValidator(DQFConfig(mode=DQFMode.CERTIFICATION))

report = validator.validate(
    handoff.stream,
    calendar=handoff.calendar,
    timeframe=handoff.dqf_report.manifest["provenance"]["timeframe"],
)

assert report.verify()
assert report.mif_uid == handoff.dqf_report.mif_uid
```

`assembly_hash` is mif-dqf's own `mif-hash-v2`, without the `sha256:` prefix. It
does not depend on pandas or pyarrow versions. If you pass it explicitly, add the
prefix: `raw_data_hash=f"sha256:{handoff.assembly_hash}"`.

Handoffs made with mif-dal 0.3.0 or earlier used a Parquet hash: their
`assembly_hash` and MIF-UID cannot be compared with the new ones.

---

## License

MIT — see [LICENSE](https://github.com/symbioticode/mif-dal/blob/main/LICENSE).

Part of the [MIF ecosystem](https://github.com/symbioticode) by symbioticode.

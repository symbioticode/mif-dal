# API Reference — mif-dal v0.4.0

## DAL

The main entry point.

```python
from dal import DAL, DALConfig
from dal.adapters import KrakenAdapter, YahooAdapter

config = DALConfig()
dal = DAL(config, sources=(KrakenAdapter(), YahooAdapter()))
```

### `DAL.get_certified_stream()`

Assembles a stream with full DQF certification. Use for reproducible,
production-grade data retrieval.

```python
handoff = dal.get_certified_stream(
    asset_id: str,
    source_preference: list[str],
    start: str,              # "YYYY-MM-DD"
    end: str,                # "YYYY-MM-DD"
    calendar: str,           # mandatory, see Calendars
    timeframe: str = "1D",   # DAL cadence code (1M=minute, 1Mo=month)
    dqf_version_target: str, # minimum mif-dqf version, e.g. "3.0.0"
    dqf_config: DQFConfig | None = None,  # thresholds; mode must be CERTIFICATION
) -> DALHandoff
```

**Raises:**

| Exception | Condition |
|---|---|
| `DALConfigError` | `calendar` or `timeframe` missing/invalid, or `dqf_config` mode different from the method's; raised before any network call |
| `DALVersionError` | Installed mif-dqf < `dqf_version_target` |
| `DALHandoffError` | DQF VOID/FAIL/UNCERTIFIED, invalid signature (`DQF_SIGNATURE`), or all sources failed |

In DQF 3.0.0, `CRYPTO_247` plus daily (`1D`) bars for `NYSE`, `LSE`, `EURONEXT`,
`TSE`, `HKEX`, `SSE` and `FOREX_245` are certifiable within their frozen calendar
tables. Use real exchange sessions for equities; intraday bars or dates outside
the table return `DQF_UNCERTIFIED`.

### `DAL.get_diagnostic_stream()`

Assembles a stream in diagnostic mode. DQF result is informational only.
Use for data exploration and debugging.

```python
handoff = dal.get_diagnostic_stream(
    asset_id: str,
    source_preference: list[str],
    start: str,
    end: str,
    calendar: str,           # required even in diagnostic (DALHandoff invariant)
    dqf_version_target: str = "",
    timeframe: str = "1D",   # DAL cadence code (1M=minute, 1Mo=month)
    dqf_config: DQFConfig | None = None,  # thresholds; mode must be DIAGNOSTIC
) -> DALHandoff
```

Returns a `DALHandoff` on PASS/WARNING. Raises `DALHandoffError` on DQF
VOID/FAIL/UNCERTIFIED or invalid signature (`DQF_SIGNATURE`); the full result
is always available in `handoff.dqf_report` when emitted. Raises `DALConfigError`
when the `dqf_config` mode is not DIAGNOSTIC.

---

## DALConfig

```python
from dal import DALConfig

config = DALConfig(
    cache_dir: str | None = None,
    request_timeout: int = 30,
)
```

Both values are validated but not used yet: there is no cache, and each adapter
keeps its own timeout.

---

## DALHandoff

Immutable transfer object. `frozen=True` — cannot be mutated after emission.

```python
@dataclass(frozen=True)
class DALHandoff:
    stream: pd.DataFrame        # OHLCV, UTC DatetimeIndex, no NaN, sorted asc
    asset_id: str
    calendar: str
    assembly_hash: str          # SHA-256 hex (64 chars) of the values received
    handoff_timestamp: datetime # UTC
    dal_version: str
    source_manifest: tuple      # tuple[dict] — immutable, see schema below
    coverage: str               # "FULL" | "PARTIAL" | "DEGRADED"
    truncated_days: int         # 0 if FULL
    dqf_status: str             # "PASS" | "WARNING"
    dqf_mpi: float              # MIF Purity Index 0–100
    dqf_version: str
    dqf_version_target: str
    dqf_report: DQFReport
    aqi: float                  # Assembly Quality Index 0–100
```

### `stream` contract

- `DatetimeIndex`, timezone-aware UTC
- Columns: `open`, `high`, `low`, `close`, `volume` (all `float64`)
- No `NaN` values: mif-dqf refuses them, it does not repair them
- Sorted ascending, no duplicate index entries

### `source_manifest` schema

Each entry in `source_manifest` is a dict:

```python
{
    "source_id": str,       # "kraken" | "yahoo" | "dukascopy" | "nasdaq-wiki-prices" | "nasdaq-sharadar-sep" | "in_memory"
    "status": str,          # "success" | "partial" | "failed"
    "hash": str,            # SHA-256 of this source's response, or of its values
    "fetched_at": datetime, # UTC
    "rows": int,
    "timeframe": str,       # "1D"
    "fallback": bool,       # True if this was not the first choice
}
```

### `assembly_hash` semantics

The `assembly_hash` is computed on the raw OHLCV values **before** calendar
alignment, forward-fill, or any other transformation (D-DAL-006).

```python
assembly_hash = canonical_hash(raw_dataframe).removeprefix("sha256:")  # mif-hash-v2
```

The same values produce the same hash. A source that revises its prices, as Yahoo
does, gives a different hash for the same request.
If a fallback source is used, the hash differs — this is intentional and
auditable via `source_manifest`.

---

## Exceptions

```python
from dal.exceptions import DALError, DALConfigError, DALVersionError, DALHandoffError

class DALError(Exception):
    """Base class for all mif-dal exceptions."""

class DALConfigError(DALError):
    """Invalid or missing configuration before any network call.
    Example: calendar omitted in get_certified_stream()."""

class DALVersionError(DALError):
    """Installed mif-dqf < dqf_version_target.
    Attributes: installed_version, required_version."""

class DALHandoffError(DALError):
    """Handoff could not be emitted.
    Attributes:
        reason: "DQF_VOID" | "DQF_FAIL" | "DQF_UNCERTIFIED" | "DQF_SIGNATURE" | "ALL_SOURCES_FAILED" | "DQF_UNEXPECTED_STATUS"
        dqf_report: DQFReport | None
        source_failures: list[dict] | None"""
```

---

## Source Adapters

### KrakenAdapter

```python
from dal.adapters.kraken import KrakenAdapter
```

- Crypto pairs (e.g. `PAXG-USD`, `BTC-USD`, `ETH-USD`)
- Data available approximately last 12 months (Kraken API limit)
- PAXG-USD may be unavailable in some regions → Yahoo fallback

### YahooAdapter

```python
from dal.adapters.yahoo import YahooAdapter
```

- Crypto, main US stocks and ETFs (`calendar="NYSE"`); more with
  `YahooAdapter(extra_symbols={"BRK-B": "BRK-B"})`
- Requires `yfinance >= 1.3.0, < 2.0.0`
- Quality varies by asset and date range

### BinanceAdapter, BitfinexAdapter

```python
from dal.adapters import BinanceAdapter, BitfinexAdapter
```

- Full crypto history, no key. Binance quotes in USDT, USDC, FDUSD, BTC, ETH,
  BNB or EUR (`BTC-USDT`), Bitfinex in US dollars (`BTC-USD`, `XAUT-USD`)
- Exchange outages leave real gaps: certify long intraday periods month by month

### DukascopyAdapter

```python
from dal.adapters.dukascopy import DukascopyAdapter
```

- Crypto (BTC, ETH, XRP, SOL, ADA, DOT, AVAX, LINK against USD) and seven forex pairs: `EUR-USD`, `GBP-USD`, `USD-JPY`, `USD-CHF`, `AUD-USD`, `NZD-USD`, `USD-CAD` (declare `calendar="FOREX_245"`; daily bars are certifiable)
- Spot `XAU-USD` and `XAG-USD`: closed on Good Friday, which `FOREX_245` counts as a missing session, so a year that contains it is refused for now
- No history limit by default; `max_history_days` sets one
- Requires Node.js and `dukascopy-node` installed globally
- Detected via `dukascopy-node --help` at runtime; tests skip if absent

### NasdaqDataLinkAdapter

```python
from dal.adapters import NasdaqDataLinkAdapter
```

- Daily US equities from `WIKI/PRICES` (free, history ends 2018-03-27) or
  `SHARADAR/SEP` (subscription required, current data; empty sample without
  subscription raises an error, never an empty success).
- One instance reads one table; `source_id` is `nasdaq-wiki-prices` or
  `nasdaq-sharadar-sep`.
- Key from `NASDAQ_DATA_LINK_API_KEY` or `~/.nasdaq/data_link_apikey`; sent only
  in the `X-Api-Token` header, never in URLs, errors, logs, `repr` or manifests.
- `1D` only; prices adjusted for splits and dividends (for SEP, `closeadj / close`
  on OHLC; volume split-adjusted only).
- For Nasdaq-listed stocks, declare `calendar="NYSE"`; the exchange calendar
  table supplies the sessions and DAL coverage counts sessions, not calendar days.
- Tests use synthetic responses; real price data is never committed.

```python
from dal import DAL, DALConfig
from dal.adapters import NasdaqDataLinkAdapter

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

### InMemorySource

For testing and research — pass a source name and a dict of DataFrames:

```python
from dal.adapters.in_memory import InMemorySource
from dal.interfaces.source import FetchRequest

source = InMemorySource("in_memory", {"TEST-USD": df})
req = FetchRequest(asset_id="TEST-USD", start="2024-01-01",
                   end="2024-12-31", timeframe="1D")
result = source.fetch(req)
```

---

## Assembly Quality Index (AQI)

```
AQI = max(0, 100 × (1 − Σ gravity_i))
```

| Intervention | Gravity |
|---|---|
| Source fallback triggered | 0.20 |
| Retry required | 0.05 per retry |
| Date range truncated (start) | 0.10 |
| Date range truncated (end) | 0.10 |
| Coverage DEGRADED (< 80%) | 0.30 |

AQI is on the D-SIG Standard v0.5 §3.3 scale (0–100).
Combined data quality score for D-SIG: `0.60 × dqf_mpi + 0.40 × aqi`.

---

## Calendars

| Value | Market | Trading days |
|---|---|---|
| `CRYPTO_247` | Cryptocurrency | 24/7, 365 days — certifiable |
| `NYSE` | US equities | daily sessions 2000–2027 — certifiable in `1D` |
| `LSE` | London equities | daily sessions 2000–2027 — certifiable in `1D` |
| `EURONEXT` | Paris/Amsterdam/Brussels/Lisbon | daily sessions 2003–2027 — certifiable in `1D` |
| `TSE` | Tokyo | daily sessions 2000–2027 — certifiable in `1D` |
| `HKEX` | Hong Kong | daily sessions 2000–2027 — certifiable in `1D` |
| `SSE` | Shanghai/Shenzhen | daily sessions 2000–2026 — certifiable in `1D` |
| `FOREX_245` | Foreign exchange | daily 00:00 UTC weekdays, Sunday allowed, Saturday forbidden — certifiable in `1D` |

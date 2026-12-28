# Changelog

All notable changes to mif-dal are documented here.

## [0.4.1] — 2026-12-28

`assembly_hash` does not change.

### Fixed
- `dqf_config` can no longer change the mode of the method called (#26).
  `get_certified_stream` with a DIAGNOSTIC config returned `PASS` for data that
  cannot be certified. A different mode now raises `DALConfigError`.

### Changed
- Documents corrected after an independent check: order of the steps, incomplete
  sources, quote currencies, `dqf_config`, troubleshooting commands.

## [0.4.0] — 2026-12-27

`assembly_hash` changes for every stream: handoffs from 0.3.0 and earlier are no
longer comparable. The versioning policy calls this a major change; the number
stays below 1.0.0 because the package is still alpha.

### Fixed
- `assembly_hash` is `mif-hash-v2`, computed on values instead of Parquet bytes.
  The MIF-UID no longer depends on pandas or pyarrow, and is the one mif-dqf
  gives alone (#17).
- Dukascopy: volumes are requested. Without them, dukascopy-node adds flat
  Saturday bars and every forex series longer than a week was `VOID`.
- Dukascopy: works on Windows, and a missing Node.js raises an explicit error
  instead of a silent `failed` (#19). `npx` runs with `--yes`, and dukascopy-node
  retries three times.
- Dukascopy: no 365-day truncation by default (#20).
- Yahoo and Dukascopy include the requested end date.
- Integer OHLCV columns become float64 before hashing (#11).

### Added
- `YahooAdapter`: 27 US stocks and ETFs, and `extra_symbols` (#18). The
  unadjusted `requests` fallback stays limited to crypto.
- `BinanceAdapter`, `BitfinexAdapter` and `compare_streams` (#21).
- Dukascopy: `NZD-USD`, `USD-CAD`, `XAU-USD`, `XAG-USD`.

### Changed
- Require `mif-dqf>=3.0.0,<4.0.0`.

## [0.3.0] — 2026-12-24

### Added
- Dukascopy adapter supports forex majors: `EUR-USD`, `GBP-USD`, `USD-JPY`, `USD-CHF` and `AUD-USD` (calendar `FOREX_245`).
- `NasdaqDataLinkAdapter`: daily US equity prices from `WIKI/PRICES` (free, ends 2018-03-27) or `SHARADAR/SEP` (subscription/current data); key in `NASDAQ_DATA_LINK_API_KEY` or `~/.nasdaq/data_link_apikey`, sent only as `X-Api-Token`; adjusted prices; synthetic tests and an optional `network` smoke test (no real prices committed).
- Coverage for daily tabulated venues and forex counts exchange sessions, not civil days; `SourceFetchError(..., retryable=False)` stops retries on definitive errors.

### Changed (DQF 2.1.0 compatibility, lot 3)
- Require `mif-dqf>=2.1.0,<3.0.0`; DQF 2.1.0 certifies daily (`1D`) bars for NYSE, LSE, EURONEXT, TSE, HKEX, SSE, FOREX_245 and CRYPTO_247.
- `assemble_handoff()` receives a mandatory DAL `timeframe`; `DAL.get_certified_stream()` / `get_diagnostic_stream()` accept `timeframe="1D"` and forward it. Explicit DAL→DQF map (`1M→1m`, `1Mo→1mo`, `1D→1d`, etc.), never `.lower()`.
- DQF 2.0.0 status handling: `report.verify()` false → `DALHandoffError(reason="DQF_SIGNATURE")` (checked first); `FAIL` → `DQF_FAIL`; `UNCERTIFIED` → `DQF_UNCERTIFIED`; `VOID` → `DQF_VOID`; all carry `dqf_report`.
- `get_certified_stream()` produces a certified `PASS` for CRYPTO_247 and for daily (`1D`) certifiable venue/forex calendars; intraday venue/forex returns `DQF_UNCERTIFIED`.
- README badges now use the CI workflow/PyPI dynamic block.

### Known issues
- `assembly_hash` is still computed with Parquet and depends on pandas/pyarrow versions; DAL-sourced MIF-UIDs are not yet reproducible across those versions (canonical `mif-hash-v2` adoption pending).

## [0.2.2] — 2026-12-24

> Release 0.2.1 was tagged (`v0.2.1`) but **never published on PyPI**: unpinned hatchling 1.33.0 generated
> `Metadata-Version: 2.5`, rejected by the pinned PyPI publish action (twine 6.1.0). 0.2.2 contains the same
> C1/C2 fixes plus the build metadata fixes below.

### Fixed
- **Build** : bound `hatchling>=1.27,<1.32` so the wheel/sdist metadata remains accepted by the pinned PyPI action (Metadata-Version 2.4).
- **CI/publication** : check built distributions with `twine check --strict` in a dedicated venv using `twine==6.1.0` and `packaging==25.0` (before upload in the publish workflow).
- **C2** : declare runtime dependencies `packaging>=21.0` and `requests>=2.31`; the wheel can import `dal` and run without the `dev` extras.
- **C1** : declare `pyarrow>=14.0.0,<26.0.0` (compatible with the pinned `numpy<2`) instead of relying on an undeclared/incompatible transitive pyarrow; remove `pytest` and `pytest-cov` from runtime dependencies.
- **CI** : add a cold-start wheel job on Python 3.11 and 3.12 and run the same check before publishing to PyPI.

### Known issues
- Remaining P0 (not fixed in this hotfix): A1 internal gaps invisible in completeness/AQI, A3 Dukascopy imputes a 0.0 volume, A4 `assembly_hash` depends on pandas/pyarrow versions. Follow-up: canonical serialization and the remaining audit findings.

## [0.2.0] — 2026-08-03

### Added
- `DAL.get_certified_stream()` / `get_diagnostic_stream()` accept an optional
  `dqf_config: DQFConfig | None = None`, passed through to `assemble_handoff()`,
  exposing DQF threshold configuration (e.g. `c4_warn_threshold`) on the public
  API (#7)

### Fixed
- `resolve_and_fetch()` now falls back to the next source in
  `source_preference` when a source reports `status="failed"` without
  raising, instead of returning that empty/degraded result as if it were a
  success (#4)
- `start`/`end` are validated before reaching pandas or an adapter: an
  unparseable date or `start > end` now raises a clear `DALConfigError`
  instead of a raw pandas exception or an opaque `DALHandoffError(reason="DQF_VOID")` (#6)

### Documentation
- Fixed the broken README Quick Start example: `DAL(config)` →
  `DAL(config, sources=(KrakenAdapter(), YahooAdapter()))` (#3)
- Fixed the same broken `DAL(config)` example in `docs/API.md`, and the dead
  `docs/TROUBLESHOOTING.md` link → `TROUBLESHOOTING.md` (#5)
- Documented the hash-reproducibility trap when revalidating a certification
  manually outside mif-dal: `raw_data_hash=handoff.assembly_hash` is required
  to reproduce the original `MIF-UID` (#8)

## [0.1.0] — 2026-07-09

### Added
- `DALHandoff` — frozen dataclass, 15 fields, `assembly_hash`, AQI
- Exception hierarchy: `DALError`, `DALConfigError`, `DALVersionError`,
  `DALHandoffError`
- `DALConfig` (cache_dir, request_timeout)
- `pipeline.assemble_handoff()` — S3 hash + S4 DQF gate + S5 emission
- `resolve_and_fetch()` — S1 source resolution + retry/fallback +
  S2 completeness + AQI calculation with floor
- `KrakenAdapter` — public REST API, OHLCV daily, PAXG/BTC
- `YahooAdapter` — yfinance ≥ 1.3.0, MultiIndex handling
- `DukascopyAdapter` — subprocess, detection via `--help`
- `InMemorySource` — deterministic adapter for tests, failure simulation
- `validate_environment.py` — GO/NO-GO for NixOS / Colab / Windows
- `validate_dal_state.py` — GO/NO-GO 5-check script

### Fixed
- DQF has no FAIL status — mapping corrected to VOID + `case _` guard
- AQI floor `max(0, ...)` — formula could produce negative values
- `DALHandoff frozen=True` — `source_manifest` as `tuple`, not `list`
- `calendar` required in `get_diagnostic_stream` (DALHandoff invariant)
- Dukascopy detection via `--help` (not `--version` — upstream exit-1 bug)

### Known issues
- TD-008: AQI gravities (0.20/0.10/0.05/0.30) not empirically calibrated
- TD-012: dukascopy-node PATH unstable in NixOS nix-shell (test xfail)
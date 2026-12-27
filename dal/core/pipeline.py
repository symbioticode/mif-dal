"""S3 + S4 + S5: assembly hash, DQF gate, handoff emission.

Spec: docs/DAL_SPECIFICATION_v1.0.md §S3, §S4, §S5.
Decisions: D-DAL-002 (single transfer object), D-DAL-005 (DQF gate),
           D-DAL-006 (raw-bytes hash anchored both sides).
"""

from __future__ import annotations

from datetime import UTC, datetime
from importlib.metadata import version as _pkg_version
from typing import TYPE_CHECKING, Any

import pandas as pd
from dqf import DQFConfig, DQFMode, DQFValidator, canonical_hash
from packaging.version import Version

from dal import __version__ as _DAL_VERSION
from dal.core.handoff import DALHandoff
from dal.exceptions import DALConfigError, DALHandoffError, DALVersionError

if TYPE_CHECKING:
    from dqf import DQFReport


_DQF_STATUS_TO_DAL: dict[str, str] = {
    "CERTIFIED": "PASS",
    "WARNING": "WARNING",
}

# Explicit DAL → DQF cadence table. Never use .lower(): DAL 1M is one minute
# while 1Mo is one month; 1D is daily.
DAL_TO_DQF_TIMEFRAME: dict[str, str] = {
    "1M": "1m",
    "2M": "2m",
    "5M": "5m",
    "15M": "15m",
    "30M": "30m",
    "90M": "90m",
    "1H": "1h",
    "4H": "4h",
    "1D": "1d",
    "5D": "5d",
    "1W": "1w",
    "1Mo": "1mo",
    "3Mo": "3mo",
}


def to_dqf_timeframe(timeframe: str) -> str:
    """Convert a DAL timeframe code to the closed lowercase DQF code."""
    try:
        return DAL_TO_DQF_TIMEFRAME[timeframe]
    except KeyError as exc:
        accepted = ", ".join(sorted(DAL_TO_DQF_TIMEFRAME))
        raise DALConfigError(
            f"Unsupported timeframe {timeframe!r}; accepted DAL codes: {accepted}"
        ) from exc


def assemble_handoff(
    *,
    raw_stream: pd.DataFrame,
    asset_id: str,
    calendar: str,
    timeframe: str,
    dqf_mode: DQFMode,
    dqf_version_target: str,
    source_manifest: tuple[dict[str, Any], ...],
    coverage: str,
    truncated_days: int,
    aqi: float,
    dqf_config: DQFConfig | None = None,
) -> DALHandoff:
    """Run S3+S4+S5: hash raw data, certify via DQF, emit DALHandoff or raise.

    Raises:
        DALConfigError: unknown DAL timeframe code.
        DALVersionError: installed `mif-dqf` < `dqf_version_target`.
        DALHandoffError: DQF returned VOID/FAIL/UNCERTIFIED, an invalid
            signature, or an unrecognised status.
    """
    dqf_timeframe = to_dqf_timeframe(timeframe)
    _check_dqf_version(dqf_version_target)

    raw_stream = _as_float64(raw_stream)
    assembly_hash = _hash_raw_stream(raw_stream)

    config = dqf_config or DQFConfig(mode=dqf_mode)
    validator = DQFValidator(config)
    report = validator.validate(
        raw_stream,
        calendar=calendar,
        # No hash: DQF finds the stream unhashable too and returns VOID
        raw_data_hash=f"sha256:{assembly_hash}" if assembly_hash else None,
        timeframe=dqf_timeframe,
    )

    dqf_status = _map_dqf_status(report, asset_id)

    return DALHandoff(
        stream=report.cleaned_data,
        asset_id=asset_id,
        calendar=calendar,
        assembly_hash=assembly_hash,
        handoff_timestamp=datetime.now(UTC),
        dal_version=_DAL_VERSION,
        source_manifest=source_manifest,
        coverage=coverage,
        truncated_days=truncated_days,
        dqf_status=dqf_status,
        dqf_mpi=report.purity_index,
        dqf_version=report.dqf_version,
        dqf_version_target=dqf_version_target,
        dqf_report=report,
        aqi=aqi,
    )


def _hash_raw_stream(raw_stream: pd.DataFrame) -> str:
    """mif-hash-v2: hash of the values, not of a file format.

    Same algorithm as mif-dqf, so the MIF-UID does not depend on the pandas or
    pyarrow version, nor on whether the caller went through DAL.
    """
    try:
        return canonical_hash(raw_stream).removeprefix("sha256:")
    except (TypeError, ValueError):
        return ""


def _as_float64(raw_stream: pd.DataFrame) -> pd.DataFrame:
    """Integer OHLCV columns become float64 when no digit is lost."""
    exact = {
        c: "float64"
        for c in raw_stream.columns
        if str(c).lower() in ("open", "high", "low", "close", "volume")
        and pd.api.types.is_integer_dtype(raw_stream[c])
        and (raw_stream[c].dropna().abs() <= 2**53).all()
    }
    return raw_stream.astype(exact) if exact else raw_stream


def _check_dqf_version(target: str) -> None:
    if not target:
        return
    installed = _pkg_version("mif-dqf")
    if Version(installed) < Version(target):
        raise DALVersionError(
            f"Installed mif-dqf {installed} is below required {target}",
            installed_version=installed,
            required_version=target,
        )


def _map_dqf_status(report: DQFReport, asset_id: str) -> str:
    # Signature is checked first: an unverifiable manifest is refused even if
    # its status field says CERTIFIED.
    if not report.verify():
        raise DALHandoffError(
            f"DQF manifest signature is invalid for {asset_id}.",
            reason="DQF_SIGNATURE",
            dqf_report=report,
        )
    status = report.overall_status
    if status in _DQF_STATUS_TO_DAL:
        return _DQF_STATUS_TO_DAL[status]
    if status == "VOID":
        raise DALHandoffError(
            f"DQF returned VOID for {asset_id} — certification cannot proceed.",
            reason="DQF_VOID",
            dqf_report=report,
        )
    if status == "FAIL":
        raise DALHandoffError(
            f"DQF returned FAIL for {asset_id} — advisory check failed.",
            reason="DQF_FAIL",
            dqf_report=report,
        )
    if status == "UNCERTIFIED":
        raise DALHandoffError(
            f"DQF returned UNCERTIFIED for {asset_id} — calendar not certifiable.",
            reason="DQF_UNCERTIFIED",
            dqf_report=report,
        )
    raise DALHandoffError(
        f"DQF returned unrecognised status {status!r} for {asset_id}.",
        reason="DQF_UNEXPECTED_STATUS",
        dqf_report=report,
    )

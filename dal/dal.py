"""DAL — public class wiring S1→S5 behind get_certified / get_diagnostic.

Spec: docs/DAL_SPECIFICATION_v1.0.md §7.
"""

from __future__ import annotations

import pandas as pd
from dqf import DQFConfig, DQFMode

from dal.core.config import DALConfig
from dal.core.handoff import DALHandoff
from dal.core.pipeline import assemble_handoff, to_dqf_timeframe
from dal.core.sources import resolve_and_fetch
from dal.exceptions import DALConfigError
from dal.interfaces.source import FetchRequest, Source


class DAL:
    """Entry point. Holds a registry of source adapters and the runtime config."""

    def __init__(self, config: DALConfig, sources: tuple[Source, ...]) -> None:
        self._config = config
        self._sources_by_id: dict[str, Source] = {}
        for source in sources:
            if source.source_id in self._sources_by_id:
                raise DALConfigError(
                    f"Duplicate source_id in registry: {source.source_id!r}"
                )
            self._sources_by_id[source.source_id] = source

    def get_certified_stream(
        self,
        *,
        asset_id: str,
        source_preference: list[str],
        start: str,
        end: str,
        calendar: str,
        dqf_version_target: str,
        timeframe: str = "1D",
        dqf_config: DQFConfig | None = None,
    ) -> DALHandoff:
        """CERTIFICATION mode — strict, deterministic, reproducible."""
        if not calendar:
            raise DALConfigError("calendar is mandatory in get_certified_stream")
        if not dqf_version_target:
            raise DALConfigError(
                "dqf_version_target is mandatory in get_certified_stream"
            )
        return self._run_pipeline(
            asset_id=asset_id,
            source_preference=source_preference,
            start=start,
            end=end,
            calendar=calendar,
            timeframe=timeframe,
            dqf_mode=DQFMode.CERTIFICATION,
            dqf_version_target=dqf_version_target,
            dqf_config=dqf_config,
        )

    def get_diagnostic_stream(
        self,
        *,
        asset_id: str,
        source_preference: list[str],
        start: str,
        end: str,
        calendar: str,
        dqf_version_target: str = "",
        timeframe: str = "1D",
        dqf_config: DQFConfig | None = None,
    ) -> DALHandoff:
        """DIAGNOSTIC mode — exploratory, advisory DQF result."""
        # Calendar required in v0.1 — DQF does not auto-detect (see TD-009).
        if not calendar:
            raise DALConfigError(
                "calendar is mandatory in get_diagnostic_stream "
                "(DQF does not auto-detect; see TD-009)"
            )
        return self._run_pipeline(
            asset_id=asset_id,
            source_preference=source_preference,
            start=start,
            end=end,
            calendar=calendar,
            timeframe=timeframe,
            dqf_mode=DQFMode.DIAGNOSTIC,
            dqf_version_target=dqf_version_target,
            dqf_config=dqf_config,
        )

    def _run_pipeline(
        self,
        *,
        asset_id: str,
        source_preference: list[str],
        start: str,
        end: str,
        calendar: str,
        timeframe: str,
        dqf_mode: DQFMode,
        dqf_version_target: str,
        dqf_config: DQFConfig | None = None,
    ) -> DALHandoff:
        if dqf_config is not None and dqf_config.mode != dqf_mode:
            raise DALConfigError(
                f"dqf_config mode is {dqf_config.mode.value}, "
                f"but this method runs in {dqf_mode.value} mode"
            )
        sources = self._resolve_sources(source_preference)
        self._validate_date_range(start, end)
        to_dqf_timeframe(timeframe)
        request = FetchRequest(
            asset_id=asset_id, start=start, end=end, timeframe=timeframe
        )
        resolution = resolve_and_fetch(
            request=request,
            sources=sources,
            config=self._config,
            calendar=calendar,
        )
        return assemble_handoff(
            raw_stream=resolution.raw_stream,
            asset_id=asset_id,
            calendar=calendar,
            timeframe=request.timeframe,
            dqf_mode=dqf_mode,
            dqf_version_target=dqf_version_target,
            source_manifest=resolution.source_manifest,
            coverage=resolution.coverage,
            truncated_days=resolution.truncated_days,
            aqi=resolution.aqi,
            dqf_config=dqf_config,
        )

    def _validate_date_range(self, start: str, end: str) -> None:
        try:
            start_ts = pd.Timestamp(start, tz="UTC")
        except (ValueError, TypeError) as exc:
            raise DALConfigError(
                f"start must be a valid date, got: {start!r}"
            ) from exc
        try:
            end_ts = pd.Timestamp(end, tz="UTC")
        except (ValueError, TypeError) as exc:
            raise DALConfigError(f"end must be a valid date, got: {end!r}") from exc
        if end_ts < start_ts:
            raise DALConfigError(
                f"end date must be after start date, got start={start!r} end={end!r}"
            )

    def _resolve_sources(self, preference: list[str]) -> tuple[Source, ...]:
        if not preference:
            raise DALConfigError("source_preference cannot be empty")
        missing = [s for s in preference if s not in self._sources_by_id]
        if missing:
            raise DALConfigError(
                f"Sources not registered: {missing}. "
                f"Available: {sorted(self._sources_by_id)}"
            )
        return tuple(self._sources_by_id[s] for s in preference)

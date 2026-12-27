"""Tests for dal/core/pipeline.py — assemble_handoff (S3+S4+S5)."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from dqf import DQFConfig, DQFMode, DQFValidator, canonical_hash

from dal.core.handoff import DALHandoff
from dal.core.pipeline import assemble_handoff
from dal.exceptions import DALHandoffError, DALVersionError


@pytest.fixture
def void_stream(sample_stream: pd.DataFrame) -> pd.DataFrame:
    """Stream that triggers a DQF CORE failure (negative price)."""
    s = sample_stream.copy()
    s.iloc[0, 0] = -100.0
    return s


@pytest.fixture
def base_kwargs(
    sample_stream: pd.DataFrame, sample_manifest_entry: dict[str, Any]
) -> dict[str, Any]:
    return {
        "raw_stream": sample_stream,
        "asset_id": "PAXG-USD",
        "calendar": "NYSE",
        "timeframe": "1D",
        "dqf_mode": DQFMode.DIAGNOSTIC,
        "dqf_version_target": "",
        "source_manifest": (sample_manifest_entry,),
        "coverage": "FULL",
        "truncated_days": 0,
        "aqi": 100.0,
    }


def _fake_report(status: str, mpi: float = 95.0) -> MagicMock:
    """Build a DQFReport-like mock with a real cleaned_data DataFrame."""
    fake = MagicMock()
    fake.overall_status = status
    fake.purity_index = mpi
    fake.dqf_version = "2.0.0"
    fake.verify.return_value = True
    fake.cleaned_data = pd.DataFrame(
        {
            "open": [100.0, 101.0],
            "high": [105.0, 106.0],
            "low": [98.0, 99.0],
            "close": [103.0, 104.0],
            "volume": [1000.0, 1100.0],
        },
        index=pd.date_range("2024-01-01", periods=2, freq="D", tz="UTC"),
    )
    return fake


class TestHappyPath:
    def test_certified_returns_handoff_with_pass(
        self, base_kwargs: dict[str, Any]
    ) -> None:
        h = assemble_handoff(**base_kwargs)
        assert isinstance(h, DALHandoff)
        assert h.dqf_status == "PASS"
        assert h.asset_id == "PAXG-USD"
        assert h.calendar == "NYSE"

    def test_handoff_carries_cleaned_data(self, base_kwargs: dict[str, Any]) -> None:
        h = assemble_handoff(**base_kwargs)
        assert h.stream is h.dqf_report.cleaned_data

    def test_dqf_mpi_from_purity_index(self, base_kwargs: dict[str, Any]) -> None:
        h = assemble_handoff(**base_kwargs)
        assert h.dqf_mpi == h.dqf_report.purity_index

    def test_dqf_version_from_report(self, base_kwargs: dict[str, Any]) -> None:
        h = assemble_handoff(**base_kwargs)
        assert h.dqf_version == h.dqf_report.dqf_version

    def test_aqi_passed_through(self, base_kwargs: dict[str, Any]) -> None:
        base_kwargs["aqi"] = 80.0
        h = assemble_handoff(**base_kwargs)
        assert h.aqi == 80.0

    def test_coverage_passed_through(self, base_kwargs: dict[str, Any]) -> None:
        base_kwargs["coverage"] = "PARTIAL"
        base_kwargs["truncated_days"] = 5
        h = assemble_handoff(**base_kwargs)
        assert h.coverage == "PARTIAL"
        assert h.truncated_days == 5


class TestAssemblyHash:
    def test_hash_is_the_canonical_hash_of_dqf(
        self, base_kwargs: dict[str, Any], sample_stream: pd.DataFrame
    ) -> None:
        h = assemble_handoff(**base_kwargs)
        assert f"sha256:{h.assembly_hash}" == canonical_hash(sample_stream)

    def test_uid_is_the_same_with_or_without_dal(
        self, base_kwargs: dict[str, Any], sample_stream: pd.DataFrame
    ) -> None:
        h = assemble_handoff(**base_kwargs)
        alone = DQFValidator(DQFConfig(mode=base_kwargs["dqf_mode"])).validate(
            sample_stream, calendar=base_kwargs["calendar"], timeframe="1d"
        )
        assert h.dqf_report.mif_uid == alone.mif_uid

    def test_reference_hash_is_constant(self, base_kwargs: dict[str, Any]) -> None:
        """Same constant in every CI environment, and in the mif-dqf CI."""
        o = [100.0, 101.0, 102.0, 103.0, 104.0]
        stream = pd.DataFrame(
            {
                "open": o,
                "high": [x + 1 for x in o],
                "low": [x - 1 for x in o],
                "close": o,
                "volume": 10.0,
            },
            index=pd.date_range("2024-01-01", periods=5, tz="UTC"),
        )
        h = assemble_handoff(**{**base_kwargs, "raw_stream": stream})
        assert h.assembly_hash == (
            "124ad2ca65b596ccf0bcc0a8044b3afeb7ac72b2004badc21bf04807a807abfc"
        )

    def test_integer_volume_is_accepted_with_the_same_hash(
        self, base_kwargs: dict[str, Any], sample_stream: pd.DataFrame
    ) -> None:
        whole = sample_stream.assign(volume=sample_stream["volume"].round())
        a = assemble_handoff(**{**base_kwargs, "raw_stream": whole})
        integers = whole.astype({"volume": "int64"})
        b = assemble_handoff(**{**base_kwargs, "raw_stream": integers})
        assert b.stream["volume"].dtype == "float64"
        assert a.assembly_hash == b.assembly_hash

    def test_raw_data_hash_passed_to_validator(
        self, base_kwargs: dict[str, Any]
    ) -> None:
        from dal.core import pipeline as p

        with patch.object(p, "DQFValidator") as MockValidator:
            instance = MockValidator.return_value
            instance.validate.return_value = _fake_report("CERTIFIED")
            assemble_handoff(**base_kwargs)
            call = instance.validate.call_args
            expected_hash = canonical_hash(base_kwargs["raw_stream"])
            assert call.kwargs["raw_data_hash"] == expected_hash
            assert call.kwargs["calendar"] == "NYSE"
            assert call.kwargs["timeframe"] == "1d"


class TestVoidPath:
    def test_void_raises_handoff_error(
        self, base_kwargs: dict[str, Any], void_stream: pd.DataFrame
    ) -> None:
        base_kwargs["raw_stream"] = void_stream
        base_kwargs["dqf_mode"] = DQFMode.CERTIFICATION
        with pytest.raises(DALHandoffError) as exc:
            assemble_handoff(**base_kwargs)
        assert exc.value.reason == "DQF_VOID"
        assert exc.value.dqf_report is not None


class TestUnexpectedStatus:
    def test_unrecognised_status_raises(self, base_kwargs: dict[str, Any]) -> None:
        from dal.core import pipeline as p

        with patch.object(p, "DQFValidator") as MockValidator:
            instance = MockValidator.return_value
            instance.validate.return_value = _fake_report("WEIRD")
            with pytest.raises(DALHandoffError) as exc:
                assemble_handoff(**base_kwargs)
            assert exc.value.reason == "DQF_UNEXPECTED_STATUS"
            assert "WEIRD" in str(exc.value)


class TestWarningPath:
    def test_warning_emits_handoff_with_warning_status(
        self, base_kwargs: dict[str, Any]
    ) -> None:
        from dal.core import pipeline as p

        with patch.object(p, "DQFValidator") as MockValidator:
            instance = MockValidator.return_value
            instance.validate.return_value = _fake_report("WARNING", mpi=70.0)
            h = assemble_handoff(**base_kwargs)
            assert h.dqf_status == "WARNING"
            assert h.dqf_mpi == 70.0


class TestVersionGate:
    def test_target_below_installed_passes(self, base_kwargs: dict[str, Any]) -> None:
        base_kwargs["dqf_version_target"] = "1.0.0"
        h = assemble_handoff(**base_kwargs)
        assert h.dqf_version_target == "1.0.0"

    def test_target_above_installed_raises(self, base_kwargs: dict[str, Any]) -> None:
        base_kwargs["dqf_version_target"] = "99.0.0"
        with pytest.raises(DALVersionError) as exc:
            assemble_handoff(**base_kwargs)
        assert exc.value.required_version == "99.0.0"
        assert exc.value.installed_version  # non-empty

    def test_empty_target_skips_check(self, base_kwargs: dict[str, Any]) -> None:
        base_kwargs["dqf_version_target"] = ""
        h = assemble_handoff(**base_kwargs)
        assert h.dqf_version_target == ""


class TestReviewLot3Refusals:
    def test_fail_status_raises_dqf_fail(self, base_kwargs: dict[str, Any]) -> None:
        from dal.core import pipeline as p

        with patch.object(p, "DQFValidator") as MockValidator:
            instance = MockValidator.return_value
            fake = _fake_report("FAIL")
            instance.validate.return_value = fake
            with pytest.raises(DALHandoffError) as exc:
                assemble_handoff(**base_kwargs)
            assert exc.value.reason == "DQF_FAIL"
            assert exc.value.dqf_report is fake

    def test_uncertified_status_raises_dqf_uncertified(
        self, base_kwargs: dict[str, Any]
    ) -> None:
        from dal.core import pipeline as p

        with patch.object(p, "DQFValidator") as MockValidator:
            instance = MockValidator.return_value
            fake = _fake_report("UNCERTIFIED")
            instance.validate.return_value = fake
            with pytest.raises(DALHandoffError) as exc:
                assemble_handoff(**base_kwargs)
            assert exc.value.reason == "DQF_UNCERTIFIED"
            assert exc.value.dqf_report is fake

    def test_invalid_signature_is_checked_first(
        self, base_kwargs: dict[str, Any]
    ) -> None:
        from dal.core import pipeline as p

        with patch.object(p, "DQFValidator") as MockValidator:
            instance = MockValidator.return_value
            fake = _fake_report("VOID")
            fake.verify.return_value = False
            instance.validate.return_value = fake
            with pytest.raises(DALHandoffError) as exc:
                assemble_handoff(**base_kwargs)
            assert exc.value.reason == "DQF_SIGNATURE"
            assert exc.value.dqf_report is fake

    def test_unknown_timeframe_rejected_before_validation(
        self, base_kwargs: dict[str, Any]
    ) -> None:
        from dal.core import pipeline as p
        from dal.exceptions import DALConfigError

        base_kwargs["timeframe"] = "1X"
        with patch.object(p, "DQFValidator") as MockValidator:
            with pytest.raises(DALConfigError, match="timeframe"):
                assemble_handoff(**base_kwargs)
            MockValidator.assert_not_called()

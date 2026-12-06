"""Verified frozen-ledger to canonical statistical-study report mapping."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Final, cast

from analysis.statistical_experiments import compare_paired_samples
from experiments.statistical_design import (
    FrozenStudy,
    canonical_json_bytes,
)
from experiments.statistical_ledger import (
    LEDGER_SCHEMA,
    LedgerState,
    StatisticalLedgerEntry,
    StatisticalLedgerSnapshot,
    ledger_digest,
)

__all__ = [
    "STATISTICAL_REPORT_SCHEMA",
    "StatisticalStudyReport",
    "build_statistical_report",
]

STATISTICAL_REPORT_SCHEMA: Final[str] = "statistical-study-report-v1"

_LIMITATIONS: Final[tuple[str, ...]] = (
    "Intervals are pointwise and not adjusted for multiplicity across levels.",
    "Missing assignments may bias retained-seed estimates.",
    "Interpretation is conditional on the declared seed list and matched "
    "configuration.",
    "This report makes no emergence, capacity, or universal V4 qualification claim.",
)
_METHODS: Final[tuple[str, ...]] = (
    "paired_student_t",
    "pointwise",
    "not_multiplicity_adjusted",
    "conditional_on_matched_coverage",
)


@dataclass(frozen=True, slots=True)
class StatisticalStudyReport:
    """Canonical report document plus its immutable identity."""

    study_digest: str
    ledger_digest: str
    provisional: bool
    document: dict[str, object]

    def to_document(self) -> dict[str, object]:
        return dict(self.document)

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.document)

    def report_digest(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


def _validate_ledger(
    study: FrozenStudy, snapshot: StatisticalLedgerSnapshot
) -> None:
    if type(study) is not FrozenStudy:
        raise TypeError("study must be FrozenStudy")
    if type(snapshot) is not StatisticalLedgerSnapshot:
        super_type = type(snapshot).__name__
        raise TypeError(f"snapshot must be StatisticalLedgerSnapshot, got {super_type}")
    if snapshot.schema != LEDGER_SCHEMA:
        raise ValueError("unsupported ledger schema")
    if snapshot.study_digest != study.study_digest:
        raise ValueError("ledger study digest mismatch")
    if len(snapshot.entries) != len(study.roster):
        raise ValueError("ledger roster size mismatch")
    for entry, row in zip(snapshot.entries, study.roster, strict=True):
        if entry.run_id != row.run_id:
            raise ValueError("ledger roster order mismatch")
        if entry.arm_id != row.arm_id or entry.seed != row.seed:
            raise ValueError("ledger roster identity mismatch")
        if entry.config_fingerprint != row.config_fingerprint:
            raise ValueError("ledger config fingerprint mismatch")
    expected = ledger_digest(study.study_digest, snapshot.entries)
    if snapshot.ledger_digest != expected:
        raise ValueError("ledger digest mismatch")


def _entry_document(entry: StatisticalLedgerEntry) -> dict[str, object]:
    return entry.to_document()


def _drop_side(
    entry: StatisticalLedgerEntry | None,
) -> dict[str, object]:
    if entry is None:
        return {
            "run_id": None,
            "state": "missing",
            "reason_code": "roster_missing",
        }
    reason = entry.exclusion_code or entry.state.value
    return {
        "run_id": entry.run_id,
        "state": entry.state.value,
        "reason_code": reason,
    }


def build_statistical_report(
    study: FrozenStudy, ledger_snapshot: StatisticalLedgerSnapshot
) -> StatisticalStudyReport:
    """Join one verified ledger snapshot to ordered level contrasts."""

    _validate_ledger(study, ledger_snapshot)
    provisional = any(
        entry.state in {LedgerState.PENDING, LedgerState.INTERRUPTED}
        for entry in ledger_snapshot.entries
    )
    by_key = {
        (entry.arm_id, entry.seed): entry
        for entry in ledger_snapshot.entries
    }
    endpoint = study.descriptor.endpoint
    contrasts: list[dict[str, object]] = []
    for level in study.spec.levels:
        treatment_arm = f"treatment-{level}"
        pairs: list[tuple[float, float]] = []
        retained_seeds: list[int] = []
        control_values: list[object] = []
        treatment_values: list[object] = []
        dropped: list[dict[str, object]] = []
        for seed in study.spec.seeds:
            control = by_key.get(("control", seed))
            treatment = by_key.get((treatment_arm, seed))
            if (
                control is not None
                and treatment is not None
                and control.state is LedgerState.INCLUDED
                and treatment.state is LedgerState.INCLUDED
            ):
                if control.scalar is None or treatment.scalar is None:
                    raise ValueError("included ledger row without scalar")
                pairs.append((float(control.scalar), float(treatment.scalar)))
                retained_seeds.append(seed)
                control_values.append(control.scalar)
                treatment_values.append(treatment.scalar)
                continue
            dropped.append(
                {
                    "seed": seed,
                    "control": _drop_side(control),
                    "treatment": _drop_side(treatment),
                }
            )
        comparison = compare_paired_samples(
            pairs,
            confidence=study.spec.confidence,
            standardized_effect=endpoint.effect_size == "paired_dz",
            is_final=not provisional,
        )
        contrasts.append(
            {
                "level_id": level,
                "arm_id": treatment_arm,
                "planned_seeds": len(study.spec.seeds),
                "retained_seeds": len(retained_seeds),
                "dropped_seeds": len(dropped),
                "usable_seed_ids": retained_seeds,
                "dropped": dropped,
                "n": comparison.n,
                "control_values": control_values,
                "treatment_values": treatment_values,
                "differences": list(comparison.differences),
                "control_mean": comparison.control_mean,
                "treatment_mean": comparison.treatment_mean,
                "difference_mean": comparison.difference_mean,
                "difference_sample_sd": comparison.difference_sample_sd,
                "difference_standard_error": comparison.difference_standard_error,
                "degrees_of_freedom": comparison.degrees_of_freedom,
                "interval_low": comparison.interval_low,
                "interval_high": comparison.interval_high,
                "interval_status": comparison.interval_status,
                "status": comparison.status,
                "control_ecdf": comparison.control_ecdf.to_document(),
                "treatment_ecdf": comparison.treatment_ecdf.to_document(),
                "wasserstein_distance": comparison.wasserstein_distance,
                "standardized_effect": comparison.standardized_effect,
                "standardized_effect_status": comparison.standardized_effect_status,
            }
        )

    retained_total = sum(
        cast(int, contrast["retained_seeds"]) for contrast in contrasts
    )
    dropped_total = sum(
        cast(int, contrast["dropped_seeds"]) for contrast in contrasts
    )
    planned_total = len(study.spec.levels) * len(study.spec.seeds)
    document: dict[str, object] = {
        "schema": STATISTICAL_REPORT_SCHEMA,
        "study_digest": study.study_digest,
        "ledger_digest": ledger_snapshot.ledger_digest,
        "preset": {
            "preset_id": study.descriptor.preset_id,
            "preset_revision": study.descriptor.preset_revision,
            "factor_id": study.descriptor.factor_id,
            "control_value": study.descriptor.control_value,
            "levels": list(study.spec.levels),
        },
        "endpoint": endpoint.to_document(),
        "confidence": study.spec.confidence,
        "methods": list(_METHODS),
        "provisional": provisional,
        "status": "provisional" if provisional else "final",
        "source_versions": study.provenance.to_document(),
        "coverage": {
            "planned_pairs": planned_total,
            "retained_pairs": retained_total,
            "dropped_pairs": dropped_total,
        },
        "dispositions": [
            _entry_document(entry) for entry in ledger_snapshot.entries
        ],
        "contrasts": contrasts,
        "limitations": list(_LIMITATIONS),
    }
    return StatisticalStudyReport(
        study_digest=study.study_digest,
        ledger_digest=ledger_snapshot.ledger_digest,
        provisional=provisional,
        document=document,
    )

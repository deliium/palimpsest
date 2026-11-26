"""Canonical institutional-network report and strict codec.

Pure analysis: frozen report shapes plus encode/decode under a 2 MiB cap.
No experiments, persistence, or API imports.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from analysis.institution_networks import (
    INSTITUTION_NETWORK_POLICY_ID,
    INSTITUTION_NETWORK_WINDOW_TICKS,
    InstitutionCascade,
    InstitutionCascadeMode,
    InstitutionDependenceSummary,
    InstitutionNetworkBaseline,
    build_institution_network,
    simulate_institution_cascade,
    summarize_institution_dependence,
)
from analysis.institution_networks_evidence import (
    InstitutionNetworkEvidence,
    InstitutionNetworkEvidenceError,
)

__all__ = [
    "INSTITUTION_NETWORK_REPORT_SCHEMA",
    "MAX_INSTITUTION_NETWORK_OBSERVED_SCENARIOS",
    "MAX_INSTITUTION_NETWORK_REPORT_BYTES",
    "InstitutionNetworkReport",
    "InstitutionNetworkReportCodecError",
    "InstitutionNetworkScenario",
    "baseline_digest",
    "build_institution_network_report",
    "decode_institution_network_report",
    "encode_institution_network_report",
    "scenario_digest",
]

_LOG: Final[logging.Logger] = logging.getLogger("analysis.institution_networks_report")

INSTITUTION_NETWORK_REPORT_SCHEMA: Final[str] = "institution-network-report-v1"
MAX_INSTITUTION_NETWORK_REPORT_BYTES: Final[int] = 2 * 1024 * 1024
MAX_INSTITUTION_NETWORK_OBSERVED_SCENARIOS: Final[int] = 16

_FORBIDDEN_KEYS: Final[frozenset[str]] = frozenset(
    {
        "civilization_collapsed",
        "CivilizationCollapsed",
        "composite_score",
        "universal_score",
        "score",
        "ranking",
        "recommendation",
        "authority",
    }
)

_ROOT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "policy_version",
        "run_id",
        "config_fingerprint",
        "window_ticks",
        "committed_through",
        "captured_through",
        "capture_status",
        "capture_reason",
        "selected_baseline_end",
        "baseline_digest",
        "rejected_baselines",
        "lane_coverage",
        "nodes",
        "slots",
        "edges",
        "dependence",
        "scenarios",
        "observed_eligible_count",
        "observed_emitted_count",
        "observed_truncated",
        "study_slot_inventory",
    }
)


class InstitutionNetworkReportCodecError(ValueError):
    """Closed codec failure with a stable reason code."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True, slots=True)
class InstitutionNetworkScenario:
    """One hypothetical or observed cascade attached to a baseline."""

    scenario_digest: str
    mode: InstitutionCascadeMode
    seed_ids: tuple[str, ...]
    observed_tick: int | None
    cascade: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class InstitutionNetworkReport:
    """Canonical programmatic artifact for institutional networks."""

    schema_version: str
    policy_version: str
    run_id: str
    config_fingerprint: str
    window_ticks: int
    committed_through: int
    captured_through: int
    capture_status: str
    capture_reason: str | None
    selected_baseline_end: int | None
    baseline_digest: str | None
    rejected_baselines: tuple[Mapping[str, Any], ...]
    lane_coverage: tuple[Mapping[str, Any], ...]
    nodes: tuple[Mapping[str, Any], ...]
    slots: tuple[Mapping[str, Any], ...]
    edges: tuple[Mapping[str, Any], ...]
    dependence: tuple[Mapping[str, Any], ...]
    scenarios: tuple[InstitutionNetworkScenario, ...]
    observed_eligible_count: int
    observed_emitted_count: int
    observed_truncated: bool
    study_slot_inventory: tuple[str, ...] = ()


def baseline_digest(baseline: InstitutionNetworkBaseline) -> str:
    """Stable digest over baseline identity, graph and coverage."""

    payload = {
        "run_id": baseline.run_id,
        "config_fingerprint": baseline.config_fingerprint,
        "policy_id": baseline.policy_id,
        "baseline_end": baseline.baseline_end,
        "window_start": baseline.window_start,
        "nodes": [node.node_id for node in baseline.nodes],
        "slots": [
            {
                "consumer_id": slot.consumer_id,
                "lane": slot.lane.value,
                "requirement_key": slot.requirement_key,
                "qualification": slot.qualification.value,
                "provider_ids": list(slot.provider_ids),
                "self_provider": slot.self_provider,
                "alternatives": slot.alternatives.value,
                "lane_coverage": slot.lane_coverage.value,
            }
            for slot in baseline.slots
        ],
        "edges": [
            {
                "provider_id": edge.provider_id,
                "consumer_id": edge.consumer_id,
                "lane": edge.lane.value,
                "requirement_key": edge.requirement_key,
                "support": edge.support.value,
                "use_keys": list(edge.use_keys),
                "first_tick": edge.first_tick,
                "last_tick": edge.last_tick,
                "use_count": edge.use_count,
                "eligible": edge.eligible,
            }
            for edge in baseline.edges
        ],
        "lane_coverage": [
            {
                "lane": row.lane.value,
                "status": row.status.value,
                "reasons": [reason.value for reason in row.reasons],
                "interval_start": row.interval_start,
                "interval_end": row.interval_end,
            }
            for row in baseline.lane_coverage
        ],
        "study_slot_inventory": list(baseline.study_slot_inventory),
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def scenario_digest(
    *,
    baseline_digest_value: str,
    mode: InstitutionCascadeMode,
    seed_ids: Sequence[str],
    observed_tick: int | None,
) -> str:
    """Stable digest binding a cascade scenario to its baseline."""

    payload = {
        "baseline_digest": baseline_digest_value,
        "mode": mode.value,
        "seed_ids": list(seed_ids),
        "observed_tick": observed_tick,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _cascade_dict(cascade: InstitutionCascade) -> dict[str, Any]:
    return {
        "baseline_end": cascade.baseline_end,
        "mode": cascade.mode.value,
        "seed_ids": list(cascade.seed_ids),
        "max_wave": cascade.max_wave,
        "unresolved_exposure_count": cascade.unresolved_exposure_count,
        "waves": [
            {
                "wave_index": wave.wave_index,
                "impacted_node_ids": list(wave.impacted_node_ids),
                "exhausted_slot_keys": list(wave.exhausted_slot_keys),
                "unresolved_slot_keys": list(wave.unresolved_slot_keys),
                "withdrawn_output_keys": list(wave.withdrawn_output_keys),
                "study_workflow_assumption": wave.study_workflow_assumption,
            }
            for wave in cascade.waves
        ],
    }


def _dependence_dict(row: InstitutionDependenceSummary) -> dict[str, Any]:
    return {
        "provider_id": row.provider_id,
        "direct_consumer_count": row.direct_consumer_count,
        "indirect_reachable_count": row.indirect_reachable_count,
        "observed_network_exposure": row.observed_network_exposure,
        "systemic_exposure": row.systemic_exposure.value,
        "systemic_projected_loss": row.systemic_projected_loss.value,
        "wave_1_count": row.wave_1_count,
        "later_wave_count": row.later_wave_count,
        "max_wave": row.max_wave,
        "unresolved_exposure_count": row.unresolved_exposure_count,
        "covered_slot_denominator": row.covered_slot_denominator,
        "covered_node_denominator": row.covered_node_denominator,
    }


def build_institution_network_report(
    evidence: InstitutionNetworkEvidence,
    *,
    committed_through: int,
    captured_through: int,
    capture_status: str,
    capture_reason: str | None = None,
    baseline_end: int | None = None,
    seed_ids: Sequence[str] = (),
    study_slot_inventory: Sequence[str] = (),
    bundle_bindings: Sequence[tuple[str, Sequence[str], Sequence[str]]] = (),
    observed_losses: Sequence[tuple[int, Sequence[str]]] = (),
) -> InstitutionNetworkReport:
    """Compose one report from sealed evidence and optional study inputs."""

    if type(evidence) is not InstitutionNetworkEvidence:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")

    # Candidate ends follow committed finalized ticks; each candidate still
    # requires evidence high-water >= end - 1 inside build_institution_network.
    candidates = list(
        range(
            INSTITUTION_NETWORK_WINDOW_TICKS * 2,
            committed_through + 1,
            INSTITUTION_NETWORK_WINDOW_TICKS,
        )
    )
    rejected: list[dict[str, Any]] = []
    usable: list[InstitutionNetworkBaseline] = []
    inventory = tuple(study_slot_inventory)
    for end in candidates:
        try:
            baseline = build_institution_network(
                evidence,
                baseline_end=end,
                study_slot_inventory=inventory,
                bundle_bindings=bundle_bindings,
            )
        except InstitutionNetworkEvidenceError as exc:
            rejected.append({"baseline_end": end, "reason": exc.reason_code})
            continue
        usable.append(baseline)

    selected: InstitutionNetworkBaseline | None = None
    if baseline_end is not None:
        matched = [row for row in usable if row.baseline_end == baseline_end]
        if not matched:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_invalid_integer"
            )
        selected = matched[0]
    elif usable:
        selected = usable[-1]

    if selected is None:
        return InstitutionNetworkReport(
            schema_version=INSTITUTION_NETWORK_REPORT_SCHEMA,
            policy_version=INSTITUTION_NETWORK_POLICY_ID,
            run_id=evidence.run_id,
            config_fingerprint=evidence.config_fingerprint,
            window_ticks=INSTITUTION_NETWORK_WINDOW_TICKS,
            committed_through=committed_through,
            captured_through=captured_through,
            capture_status="unavailable",
            capture_reason=capture_reason or "no_usable_baseline",
            selected_baseline_end=None,
            baseline_digest=None,
            rejected_baselines=tuple(rejected),
            lane_coverage=tuple(
                {
                    "lane": row.lane.value,
                    "status": row.status.value,
                    "reasons": [reason.value for reason in row.reasons],
                    "interval_start": row.interval_start,
                    "interval_end": row.interval_end,
                }
                for row in evidence.lane_coverage
            ),
            nodes=(),
            slots=(),
            edges=(),
            dependence=(),
            scenarios=(),
            observed_eligible_count=0,
            observed_emitted_count=0,
            observed_truncated=False,
            study_slot_inventory=inventory,
        )

    digest = baseline_digest(selected)
    scenarios: list[InstitutionNetworkScenario] = []
    if seed_ids:
        cascade = simulate_institution_cascade(
            selected,
            seed_ids=seed_ids,
            mode=InstitutionCascadeMode.HYPOTHETICAL,
        )
        scenarios.append(
            InstitutionNetworkScenario(
                scenario_digest=scenario_digest(
                    baseline_digest_value=digest,
                    mode=InstitutionCascadeMode.HYPOTHETICAL,
                    seed_ids=cascade.seed_ids,
                    observed_tick=None,
                ),
                mode=InstitutionCascadeMode.HYPOTHETICAL,
                seed_ids=cascade.seed_ids,
                observed_tick=None,
                cascade=_cascade_dict(cascade),
            )
        )

    observed_eligible = 0
    observed_emitted = 0
    truncated = False
    for tick, loss_seeds in sorted(observed_losses, key=lambda item: item[0]):
        if tick < selected.baseline_end:
            continue
        node_ids = {node.node_id for node in selected.nodes}
        seeds = tuple(
            sorted({str(item) for item in loss_seeds if str(item) in node_ids})
        )
        if not seeds:
            continue
        observed_eligible += 1
        if observed_emitted >= MAX_INSTITUTION_NETWORK_OBSERVED_SCENARIOS:
            truncated = True
            continue
        cascade = simulate_institution_cascade(
            selected,
            seed_ids=seeds,
            mode=InstitutionCascadeMode.OBSERVED,
        )
        candidate = InstitutionNetworkScenario(
            scenario_digest=scenario_digest(
                baseline_digest_value=digest,
                mode=InstitutionCascadeMode.OBSERVED,
                seed_ids=cascade.seed_ids,
                observed_tick=tick,
            ),
            mode=InstitutionCascadeMode.OBSERVED,
            seed_ids=cascade.seed_ids,
            observed_tick=tick,
            cascade=_cascade_dict(cascade),
        )
        trial = InstitutionNetworkReport(
            schema_version=INSTITUTION_NETWORK_REPORT_SCHEMA,
            policy_version=INSTITUTION_NETWORK_POLICY_ID,
            run_id=evidence.run_id,
            config_fingerprint=evidence.config_fingerprint,
            window_ticks=INSTITUTION_NETWORK_WINDOW_TICKS,
            committed_through=committed_through,
            captured_through=captured_through,
            capture_status=capture_status,
            capture_reason=capture_reason,
            selected_baseline_end=selected.baseline_end,
            baseline_digest=digest,
            rejected_baselines=tuple(rejected),
            lane_coverage=_lane_coverage(selected),
            nodes=_nodes(selected),
            slots=_slots(selected),
            edges=_edges(selected),
            dependence=tuple(
                _dependence_dict(row)
                for row in summarize_institution_dependence(selected)
            ),
            scenarios=tuple([*scenarios, candidate]),
            observed_eligible_count=observed_eligible,
            observed_emitted_count=observed_emitted + 1,
            observed_truncated=False,
            study_slot_inventory=inventory,
        )
        encoded = encode_institution_network_report(trial)
        if len(encoded) > MAX_INSTITUTION_NETWORK_REPORT_BYTES:
            truncated = True
            break
        scenarios.append(candidate)
        observed_emitted += 1

    report = InstitutionNetworkReport(
        schema_version=INSTITUTION_NETWORK_REPORT_SCHEMA,
        policy_version=INSTITUTION_NETWORK_POLICY_ID,
        run_id=evidence.run_id,
        config_fingerprint=evidence.config_fingerprint,
        window_ticks=INSTITUTION_NETWORK_WINDOW_TICKS,
        committed_through=committed_through,
        captured_through=captured_through,
        capture_status=capture_status,
        capture_reason=capture_reason,
        selected_baseline_end=selected.baseline_end,
        baseline_digest=digest,
        rejected_baselines=tuple(rejected),
        lane_coverage=_lane_coverage(selected),
        nodes=_nodes(selected),
        slots=_slots(selected),
        edges=_edges(selected),
        dependence=tuple(
            _dependence_dict(row) for row in summarize_institution_dependence(selected)
        ),
        scenarios=tuple(scenarios),
        observed_eligible_count=observed_eligible,
        observed_emitted_count=observed_emitted,
        observed_truncated=truncated,
        study_slot_inventory=inventory,
    )
    encoded = encode_institution_network_report(report)
    if len(encoded) > MAX_INSTITUTION_NETWORK_REPORT_BYTES:
        raise InstitutionNetworkReportCodecError("report_budget")
    return report


def _lane_coverage(baseline: InstitutionNetworkBaseline) -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "lane": row.lane.value,
            "status": row.status.value,
            "reasons": [reason.value for reason in row.reasons],
            "interval_start": row.interval_start,
            "interval_end": row.interval_end,
        }
        for row in baseline.lane_coverage
    )


def _nodes(baseline: InstitutionNetworkBaseline) -> tuple[dict[str, Any], ...]:
    return tuple({"node_id": node.node_id} for node in baseline.nodes)


def _slots(baseline: InstitutionNetworkBaseline) -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "consumer_id": slot.consumer_id,
            "lane": slot.lane.value,
            "requirement_key": slot.requirement_key,
            "qualification": slot.qualification.value,
            "provider_ids": list(slot.provider_ids),
            "self_provider": slot.self_provider,
            "alternatives": slot.alternatives.value,
            "source_requirement_keys": list(slot.source_requirement_keys),
            "lane_coverage": slot.lane_coverage.value,
        }
        for slot in baseline.slots
    )


def _edges(baseline: InstitutionNetworkBaseline) -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "provider_id": edge.provider_id,
            "consumer_id": edge.consumer_id,
            "lane": edge.lane.value,
            "requirement_key": edge.requirement_key,
            "support": edge.support.value,
            "use_keys": list(edge.use_keys),
            "first_tick": edge.first_tick,
            "last_tick": edge.last_tick,
            "use_count": edge.use_count,
            "eligible": edge.eligible,
        }
        for edge in baseline.edges
    )


def _reject_duplicates(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise InstitutionNetworkReportCodecError("institution_report_duplicate_key")
        if key in _FORBIDDEN_KEYS:
            raise InstitutionNetworkReportCodecError(
                "institution_report_forbidden_field"
            )
        out[key] = value
    return out


def _require_keys(document: Mapping[str, Any], keys: frozenset[str], code: str) -> None:
    if frozenset(document) != keys:
        raise InstitutionNetworkReportCodecError(code)


def _exact_int(value: object, code: str) -> int:
    if isinstance(value, bool) or type(value) is not int:
        raise InstitutionNetworkReportCodecError(code)
    return value


def encode_institution_network_report(report: InstitutionNetworkReport) -> bytes:
    """Encode one report as canonical UTF-8 JSON bytes."""

    if type(report) is not InstitutionNetworkReport:
        raise InstitutionNetworkReportCodecError("institution_report_invalid_input")
    document = {
        "schema_version": report.schema_version,
        "policy_version": report.policy_version,
        "run_id": report.run_id,
        "config_fingerprint": report.config_fingerprint,
        "window_ticks": report.window_ticks,
        "committed_through": report.committed_through,
        "captured_through": report.captured_through,
        "capture_status": report.capture_status,
        "capture_reason": report.capture_reason,
        "selected_baseline_end": report.selected_baseline_end,
        "baseline_digest": report.baseline_digest,
        "rejected_baselines": [dict(row) for row in report.rejected_baselines],
        "lane_coverage": [dict(row) for row in report.lane_coverage],
        "nodes": [dict(row) for row in report.nodes],
        "slots": [dict(row) for row in report.slots],
        "edges": [dict(row) for row in report.edges],
        "dependence": [dict(row) for row in report.dependence],
        "scenarios": [
            {
                "scenario_digest": scenario.scenario_digest,
                "mode": scenario.mode.value,
                "seed_ids": list(scenario.seed_ids),
                "observed_tick": scenario.observed_tick,
                "cascade": dict(scenario.cascade),
            }
            for scenario in report.scenarios
        ],
        "observed_eligible_count": report.observed_eligible_count,
        "observed_emitted_count": report.observed_emitted_count,
        "observed_truncated": report.observed_truncated,
        "study_slot_inventory": list(report.study_slot_inventory),
    }
    _require_keys(document, _ROOT_KEYS, "institution_report_schema")
    encoded = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    if len(encoded) > MAX_INSTITUTION_NETWORK_REPORT_BYTES:
        raise InstitutionNetworkReportCodecError("report_budget")
    return encoded


def decode_institution_network_report(payload: bytes) -> InstitutionNetworkReport:
    """Decode and validate canonical report bytes."""

    if type(payload) is not bytes:
        raise InstitutionNetworkReportCodecError("institution_report_invalid_input")
    if len(payload) > MAX_INSTITUTION_NETWORK_REPORT_BYTES:
        raise InstitutionNetworkReportCodecError("report_budget")
    try:
        document = json.loads(
            payload.decode("utf-8"), object_pairs_hook=_reject_duplicates
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InstitutionNetworkReportCodecError(
            "institution_report_invalid_json"
        ) from exc
    if type(document) is not dict:
        raise InstitutionNetworkReportCodecError("institution_report_schema")
    _require_keys(document, _ROOT_KEYS, "institution_report_schema")
    if document["schema_version"] != INSTITUTION_NETWORK_REPORT_SCHEMA:
        raise InstitutionNetworkReportCodecError("institution_report_schema")
    if document["policy_version"] != INSTITUTION_NETWORK_POLICY_ID:
        raise InstitutionNetworkReportCodecError("institution_report_schema")
    scenarios = []
    for row in document["scenarios"]:
        if type(row) is not dict:
            raise InstitutionNetworkReportCodecError("institution_report_schema")
        mode = InstitutionCascadeMode(row["mode"])
        scenarios.append(
            InstitutionNetworkScenario(
                scenario_digest=str(row["scenario_digest"]),
                mode=mode,
                seed_ids=tuple(str(item) for item in row["seed_ids"]),
                observed_tick=row["observed_tick"],
                cascade=dict(row["cascade"]),
            )
        )
    report = InstitutionNetworkReport(
        schema_version=str(document["schema_version"]),
        policy_version=str(document["policy_version"]),
        run_id=str(document["run_id"]),
        config_fingerprint=str(document["config_fingerprint"]),
        window_ticks=_exact_int(document["window_ticks"], "institution_report_integer"),
        committed_through=_exact_int(
            document["committed_through"], "institution_report_integer"
        ),
        captured_through=_exact_int(
            document["captured_through"], "institution_report_integer"
        ),
        capture_status=str(document["capture_status"]),
        capture_reason=document["capture_reason"],
        selected_baseline_end=document["selected_baseline_end"],
        baseline_digest=document["baseline_digest"],
        rejected_baselines=tuple(dict(row) for row in document["rejected_baselines"]),
        lane_coverage=tuple(dict(row) for row in document["lane_coverage"]),
        nodes=tuple(dict(row) for row in document["nodes"]),
        slots=tuple(dict(row) for row in document["slots"]),
        edges=tuple(dict(row) for row in document["edges"]),
        dependence=tuple(dict(row) for row in document["dependence"]),
        scenarios=tuple(scenarios),
        observed_eligible_count=_exact_int(
            document["observed_eligible_count"], "institution_report_integer"
        ),
        observed_emitted_count=_exact_int(
            document["observed_emitted_count"], "institution_report_integer"
        ),
        observed_truncated=bool(document["observed_truncated"]),
        study_slot_inventory=tuple(
            str(item) for item in document["study_slot_inventory"]
        ),
    )
    round_trip = encode_institution_network_report(report)
    if round_trip != payload:
        raise InstitutionNetworkReportCodecError("institution_report_canonical")
    return report

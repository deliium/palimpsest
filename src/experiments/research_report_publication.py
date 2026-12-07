"""Build detached research-report views from finalized native evidence.

The single-run driver in this module composes the five standalone capture
collectors over one runner lifecycle. It never uses the generational
``boundary_observer`` path and never analyzes on read.
"""

from __future__ import annotations

import hashlib
import json
import logging
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final, NoReturn

from analysis.collapse_recovery_report_codec import (
    encode_collapse_recovery_report,
)
from analysis.institution_networks_report import (
    encode_institution_network_report,
)
from analysis.resilience_report_codec import encode_resilience_report
from experiments.collapse_recovery_capture import CollapseReportCollector
from experiments.ideology_like_systems_capture import IdeologyLikeReportCollector
from experiments.institution_networks_capture import (
    InstitutionNetworkReportCollector,
)
from experiments.religion_like_systems_capture import ReligionLikeReportCollector
from experiments.resilience_capture import ResilienceReportCollector
from simulation.ideology_belief_evidence import BeliefThemeCodebook
from simulation.religion_like_evidence import ReligionLikeStudy
from simulation.research_report_views import (
    RESEARCH_REPORT_VIEW_SCHEMA,
    ResearchReportEvidenceClass,
    ResearchReportFamily,
    ResearchReportRow,
    ResearchReportSection,
    ResearchReportView,
    research_report_view_revision,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    SimulationRunnerResult,
    is_failure_stop_reason,
)

__all__ = [
    "MAX_RESEARCH_REPORT_SECTION_ROWS",
    "ResearchReportCaptureOutcome",
    "ResearchReportCaptureResult",
    "ResearchReportPublicationError",
    "build_research_report_view",
    "capture_research_report_views",
    "selected_research_report_families",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.research_report_publication"
)

MAX_RESEARCH_REPORT_SECTION_ROWS: Final[int] = 256

_FAMILY_ORDER: Final[tuple[ResearchReportFamily, ...]] = (
    ResearchReportFamily.RESILIENCE,
    ResearchReportFamily.COLLAPSE_RECOVERY,
    ResearchReportFamily.INSTITUTION_NETWORKS,
    ResearchReportFamily.IDEOLOGY_LIKE,
    ResearchReportFamily.RELIGION_LIKE,
)

_ANCHOR_INVALID_REASONS: Final[frozenset[str]] = frozenset(
    {
        "batch_missing",
        "batch_required",
        "batch_revision_mismatch",
        "batch_tick_mismatch",
        "capture_gap",
        "codebook_mismatch",
        "history_append_mismatch",
        "run_mismatch",
        "sequence_mismatch",
        "study_mismatch",
        "terminal_anchor_mismatch",
        "tick_mismatch",
    }
)


class ResearchReportPublicationError(ValueError):
    """Fail-closed publication/driver error with a stable reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "research_report_publication_invalid"
        return str(self.args[0])


def _fail(code: str) -> NoReturn:
    raise ResearchReportPublicationError(code)


@dataclass(frozen=True, slots=True)
class ResearchReportCaptureOutcome:
    """One selected family's status and optional detached view."""

    family: ResearchReportFamily
    status: str
    reason_code: str | None
    view: ResearchReportView | None
    report: object | None


@dataclass(frozen=True, slots=True)
class ResearchReportCaptureResult:
    """Original runner result plus one outcome per selected family."""

    result: SimulationRunnerResult
    outcomes: tuple[ResearchReportCaptureOutcome, ...]

    @property
    def views(self) -> tuple[ResearchReportView, ...]:
        return tuple(
            outcome.view for outcome in self.outcomes if outcome.view is not None
        )

    def outcome(
        self, family: ResearchReportFamily
    ) -> ResearchReportCaptureOutcome | None:
        for outcome in self.outcomes:
            if outcome.family is family:
                return outcome
        return None


@dataclass(frozen=True, slots=True)
class _Projection:
    report_schema: str
    report_digest: str
    dataset_versions: tuple[tuple[str, str], ...]
    dataset_digests: tuple[str, ...]
    window_start: int
    window_end: int
    coverage_reason: str | None
    sections: tuple[ResearchReportSection, ...]


@dataclass(frozen=True, slots=True)
class _FinalizedFamily:
    status: str
    reason_code: str | None
    report: object | None


def _stable_row_id(value: object) -> str:
    text = _safe_text(value, fallback="row")
    if len(text) <= 128:
        return text
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
    return f"{text[:95]}:{digest}"


def _safe_text(value: object, *, fallback: str = "value") -> str:
    text = str(value)
    text = "".join(
        char for char in text if unicodedata.category(char) != "Cc"
    ).strip()
    if not text:
        text = fallback
    return text[:500]


def _as_tick(value: object, *, default: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        return default
    try:
        if isinstance(value, int):
            number = value
        elif isinstance(value, float):
            number = int(value)
        elif isinstance(value, str):
            number = int(value)
        else:
            return default
    except (TypeError, ValueError):
        return default
    return number if number >= 0 else default


def _bounded_end(value: object, *, boundary: int, start: int) -> int:
    end = min(_as_tick(value, default=boundary), boundary)
    return end if end >= start else start


def _row(
    row_id: object,
    label: object,
    values: Sequence[tuple[object, object]],
    *,
    window_start: object,
    window_end: object,
    boundary: int,
    coverage_reason: str | None = None,
) -> ResearchReportRow:
    start = min(_as_tick(window_start), boundary)
    end = _bounded_end(window_end, boundary=boundary, start=start)
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for key, value in values:
        name = _safe_text(key, fallback="value")
        if name in seen:
            continue
        seen.add(name)
        pairs.append((name, _safe_text(value, fallback="none")))
    return ResearchReportRow(
        row_id=_stable_row_id(row_id),
        label=_safe_text(label, fallback="row"),
        values=tuple(pairs),
        window_start=start,
        window_end=end,
        coverage_reason=coverage_reason,
    )


def _section(
    section_id: str,
    *,
    evidence_class: ResearchReportEvidenceClass,
    method_id: str,
    method_version: str,
    unit: str,
    boundary: int,
    window_start: object,
    window_end: object,
    eligible: int | None,
    observed: int | None,
    excluded: int | None,
    coverage_reason: str | None,
    rows: Sequence[ResearchReportRow],
) -> ResearchReportSection:
    start = min(_as_tick(window_start), boundary)
    end = _bounded_end(window_end, boundary=boundary, start=start)
    bounded = tuple(rows[:MAX_RESEARCH_REPORT_SECTION_ROWS])
    truncated = len(rows) > MAX_RESEARCH_REPORT_SECTION_ROWS
    return ResearchReportSection(
        section_id=section_id,
        evidence_class=evidence_class,
        method_id=method_id,
        method_version=method_version,
        unit=unit,
        window_start=start,
        window_end=end,
        eligible=eligible,
        observed=observed,
        excluded=excluded,
        coverage_reason="row_cap" if truncated else coverage_reason,
        rows=bounded,
    )


def _digest_json(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _anchor_digest(
    *,
    run_id: str,
    family: ResearchReportFamily,
    boundary: int,
    last_anchor: int | None,
    anchors: Sequence[int],
) -> str:
    return _digest_json(
        {
            "run_id": run_id,
            "family": family.value,
            "boundary": boundary,
            "last_anchor": last_anchor,
            "anchors": list(anchors),
        }
    )


def selected_research_report_families(
    families: Sequence[ResearchReportFamily | str],
) -> tuple[ResearchReportFamily, ...]:
    """Deduplicate closed family IDs and return them in fixed family order."""

    if not isinstance(families, Sequence) or isinstance(families, str):
        _fail("families_invalid")
    selected: set[ResearchReportFamily] = set()
    for item in families:
        try:
            family = ResearchReportFamily(item)
        except ValueError:
            _fail("family_unknown")
        selected.add(family)
    if not selected:
        _fail("families_empty")
    return tuple(family for family in _FAMILY_ORDER if family in selected)


def _reason_code(exc: Exception) -> str:
    code = getattr(exc, "reason_code", None)
    if isinstance(code, str) and code:
        return code
    return "capture_failed"


def _anchor_problem(
    collector: Any, result: SimulationRunnerResult
) -> str | None:
    last_anchor = collector.last_anchor
    boundary = result.ticks_committed
    if last_anchor is None:
        return "no_retained_anchor"
    if last_anchor > boundary:
        return "terminal_anchor_mismatch"
    if last_anchor < boundary and not collector.sealed:
        return "terminal_anchor_mismatch"
    reason = collector.seal_reason
    if isinstance(reason, str) and reason in _ANCHOR_INVALID_REASONS:
        return reason
    return None


def _new_collector(
    family: ResearchReportFamily,
    runner: SimulationRunner,
    *,
    codebook: BeliefThemeCodebook | None,
    religion_study: ReligionLikeStudy | None,
    institution_baseline_end: int | None,
    institution_seed_ids: Sequence[str],
    institution_study: object | None,
) -> Any:
    if family is ResearchReportFamily.RESILIENCE:
        return ResilienceReportCollector(runner)
    if family is ResearchReportFamily.COLLAPSE_RECOVERY:
        return CollapseReportCollector(runner)
    if family is ResearchReportFamily.INSTITUTION_NETWORKS:
        return InstitutionNetworkReportCollector(
            runner,
            baseline_end=institution_baseline_end,
            seed_ids=institution_seed_ids,
            study=institution_study,
        )
    if family is ResearchReportFamily.IDEOLOGY_LIKE:
        if codebook is None:
            _fail("codebook_required")
        if type(codebook) is not BeliefThemeCodebook:
            _fail("codebook_invalid")
        return IdeologyLikeReportCollector(runner, codebook=codebook)
    if religion_study is None:
        _fail("study_required")
    if type(religion_study) is not ReligionLikeStudy:
        _fail("study_invalid")
    return ReligionLikeReportCollector(runner, study=religion_study)


async def _sample_safely(
    collector: Any, *, expect_batch: bool, stage: str
) -> None:
    try:
        await collector.sample(expect_batch=expect_batch)
    except Exception as exc:
        collector.seal(_reason_code(exc), stage=stage)


def _finalize_resilience(
    collector: ResilienceReportCollector, result: SimulationRunnerResult
) -> _FinalizedFamily:
    evidence = collector.seal_evidence(result=result)
    report = collector.build_report(evidence)
    return _FinalizedFamily(collector.status, collector.seal_reason, report)


def _finalize_collapse(
    collector: CollapseReportCollector, result: SimulationRunnerResult
) -> _FinalizedFamily:
    sealed = collector.seal_evidence(result=result)
    if sealed is None:
        return _FinalizedFamily(
            collector.status, collector.seal_reason, None
        )
    report = collector.build_report(sealed)
    return _FinalizedFamily(collector.status, collector.seal_reason, report)


def _finalize_institution(
    collector: InstitutionNetworkReportCollector,
    result: SimulationRunnerResult,
) -> _FinalizedFamily:
    evidence = collector.seal_evidence(result=result)
    if evidence is None:
        return _FinalizedFamily(
            collector.status, collector.seal_reason, None
        )
    report = collector.build_report(evidence, result=result)
    return _FinalizedFamily(collector.status, collector.seal_reason, report)


def _finalize_ideology(
    collector: IdeologyLikeReportCollector, result: SimulationRunnerResult
) -> _FinalizedFamily:
    sealed = collector.seal_inputs(result=result)
    if sealed is None:
        return _FinalizedFamily(
            collector.status, collector.reason_code, None
        )
    report = collector.build_report(sealed)
    return _FinalizedFamily(collector.status, collector.reason_code, report)


def _finalize_religion(
    collector: ReligionLikeReportCollector, result: SimulationRunnerResult
) -> _FinalizedFamily:
    sealed = collector.seal_inputs(result=result)
    if sealed is None:
        return _FinalizedFamily(
            collector.status, collector.reason_code, None
        )
    report = collector.build_report(sealed)
    return _FinalizedFamily(collector.status, collector.reason_code, report)


def _transmission_values(totals: Any) -> tuple[tuple[str, object], ...]:
    return (
        ("supported", totals.supported),
        ("delivery_only", totals.delivery_only),
        ("already_held", totals.already_held),
        ("unknown", totals.unknown),
        ("right_censored", totals.right_censored),
        ("repeats", totals.repeats),
        ("relay_count", totals.relay_count),
        ("uptake_rate_milli", totals.uptake_rate_milli),
    )


def _ideology_document(report: Any) -> dict[str, object]:
    return {
        "format_version": report.format_version,
        "run_id": report.run_id,
        "codebook_digest": report.codebook_digest,
        "captured_prefix_ticks": report.captured_prefix_ticks,
        "analyzed_prefix_ticks": report.analyzed_prefix_ticks,
        "uncovered_tail_ticks": report.uncovered_tail_ticks,
        "coverage_status": report.coverage_status,
        "coverage_reason_codes": list(report.coverage_reason_codes),
        "windows": [
            {
                "window_start": window.window_start,
                "window_end": window.window_end,
                "structure_coverage": window.structure_coverage,
                "living_count": window.living_count,
                "observed_count": window.observed_count,
                "contested_issue_count": window.contested_issue_count,
                "totals": dict(_transmission_values(window.totals)),
                "clusters": [
                    {
                        "cluster_id": cluster.cluster.cluster_id,
                        "window_start": cluster.cluster.window_start,
                        "window_end": cluster.cluster.window_end,
                        "owner_ids": list(cluster.cluster.owner_ids),
                        "atom_count": cluster.cluster.atom_count,
                        "theme_count": cluster.cluster.theme_count,
                        "owner_count": cluster.cluster.owner_count,
                        "coherence_milli": cluster.cluster.coherence_milli,
                        "transmission_status": cluster.transmission_status,
                        "episode_id": cluster.episode_id,
                        "persistence_count": cluster.persistence_count,
                        "persistence_span_ticks": cluster.persistence_span_ticks,
                    }
                    for cluster in window.clusters
                ],
            }
            for window in report.windows
        ],
        "transitions": [
            {
                "from_window_end": row.from_window_end,
                "to_window_end": row.to_window_end,
                "from_cluster_id": row.from_cluster_id,
                "to_cluster_id": row.to_cluster_id,
                "kind": row.kind,
                "common_atom_count": row.common_atom_count,
                "union_atom_count": row.union_atom_count,
                "jaccard_milli": row.jaccard_milli,
                "member_jaccard_milli": row.member_jaccard_milli,
            }
            for row in report.transitions
        ],
        "censored_transitions": [
            {
                "from_window_end": row.from_window_end,
                "to_window_end": row.to_window_end,
                "reason_code": row.reason_code,
            }
            for row in report.censored_transitions
        ],
        "persistence_episodes": [
            {
                "episode_id": row.episode_id,
                "cluster_ids": list(row.cluster_ids),
                "start_window_end": row.start_window_end,
                "end_window_end": row.end_window_end,
                "count": row.count,
                "span_ticks": row.span_ticks,
                "start_censored": row.start_censored,
                "end_censored": row.end_censored,
            }
            for row in report.persistence_episodes
        ],
    }


def _religion_document(report: Any) -> dict[str, object]:
    return {
        "version": report.version,
        "run_id": report.run_id,
        "study_digest": report.study_digest,
        "final_committed_tick": report.final_committed_tick,
        "last_boundary_tick": report.last_boundary_tick,
        "trailing_ticks": report.trailing_ticks,
        "seal_reason": report.seal_reason,
        "coverage_status": report.coverage_status,
        "coverage_reason_codes": list(report.coverage_reason_codes),
        "profile_windows": [
            window.canonical_payload() for window in report.profile_windows
        ],
    }


def _project_resilience(
    report: Any,
    *,
    result: SimulationRunnerResult,
    collector: ResilienceReportCollector,
    config_fingerprint: str,
) -> _Projection:
    boundary = result.ticks_committed
    window_end = _bounded_end(
        report.capture_through, boundary=boundary, start=0
    )
    coverage = collector.seal_reason
    if coverage is None and report.capture_status != "captured":
        coverage = report.capture_status
    schedule_rows: list[ResearchReportRow] = []
    for row in report.schedule:
        tick = _as_tick(row.get("tick"))
        schedule_rows.append(
            _row(
                f"schedule:{tick}:{row.get('rule_id')}",
                row.get("rule_id"),
                (
                    ("status", row.get("status")),
                    ("outcome", row.get("outcome") or "none"),
                    (
                        "receipt_event_id",
                        row.get("receipt_event_id") or "none",
                    ),
                ),
                window_start=tick,
                window_end=tick + 1,
                boundary=boundary,
            )
        )
    episode_rows: list[ResearchReportRow] = []
    for index, episode in enumerate(report.episodes):
        shock = _as_tick(episode.get("shock_tick"))
        episode_rows.append(
            _row(
                f"episode:{shock}:{index}",
                f"episode-{shock}",
                (
                    ("shock_tick", shock),
                    ("panel_count", len(episode.get("panels", ()))),
                    ("window_count", len(episode.get("windows", ()))),
                ),
                window_start=shock,
                window_end=shock + 1,
                boundary=boundary,
            )
        )
    coverage_rows = [
        _row(
            "coverage:run",
            "run",
            (
                ("capture_status", report.capture_status),
                ("shock_status", report.shock_status),
                (
                    "non_applied_total",
                    sum(report.non_applied_counts.values()),
                ),
                ("finalized_through", report.finalized_through),
                ("capture_through", report.capture_through),
            ),
            window_start=0,
            window_end=window_end,
            boundary=boundary,
        )
    ]
    digest = hashlib.sha256(encode_resilience_report(report)).hexdigest()
    anchor = _anchor_digest(
        run_id=report.run_id,
        family=ResearchReportFamily.RESILIENCE,
        boundary=boundary,
        last_anchor=collector.last_anchor,
        anchors=collector.anchors,
    )
    sections = (
        _section(
            "schedule",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="societal-resilience",
            method_version=report.policy_id,
            unit="schedule_entry",
            boundary=boundary,
            window_start=0,
            window_end=window_end,
            eligible=len(report.schedule),
            observed=len(schedule_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=schedule_rows,
        ),
        _section(
            "episodes",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="societal-resilience",
            method_version=report.policy_id,
            unit="episode",
            boundary=boundary,
            window_start=0,
            window_end=window_end,
            eligible=None,
            observed=len(episode_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=episode_rows,
        ),
        _section(
            "coverage",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="societal-resilience",
            method_version=report.policy_id,
            unit="run",
            boundary=boundary,
            window_start=0,
            window_end=window_end,
            eligible=None,
            observed=1,
            excluded=None,
            coverage_reason=coverage,
            rows=coverage_rows,
        ),
    )
    return _Projection(
        report_schema=report.schema_version,
        report_digest=digest,
        dataset_versions=(
            ("societal-resilience-report", report.schema_version),
            ("societal-resilience-policy", report.policy_id),
        ),
        dataset_digests=(config_fingerprint, anchor, digest),
        window_start=0,
        window_end=window_end,
        coverage_reason=coverage,
        sections=sections,
    )


def _project_collapse(
    report: Any,
    *,
    result: SimulationRunnerResult,
    collector: CollapseReportCollector,
    config_fingerprint: str,
) -> _Projection:
    boundary = result.ticks_committed
    window_end = _bounded_end(
        report.captured_through, boundary=boundary, start=0
    )
    coverage = report.capture_reason
    window_rows: list[ResearchReportRow] = []
    for index, window in enumerate(report.windows):
        start = _as_tick(window.get("start_tick"))
        end = _as_tick(window.get("end_tick"), default=window_end)
        scope = window.get("scope")
        window_rows.append(
            _row(
                f"window:{scope}:{start}:{index}",
                scope,
                (
                    ("start_tick", start),
                    ("end_tick", end),
                    ("complete", window.get("complete")),
                    ("axis_count", len(window.get("axes", ()))),
                    (
                        "technique_retained",
                        window.get("technique", {}).get("retained", 0),
                    ),
                ),
                window_start=start,
                window_end=end,
                boundary=boundary,
            )
        )
    episode_rows: list[ResearchReportRow] = []
    for index, episode in enumerate(report.episodes):
        onset = _as_tick(episode.get("onset_end"))
        last = _as_tick(episode.get("last_assessed_end"), default=onset)
        scope = episode.get("scope")
        episode_rows.append(
            _row(
                f"episode:{scope}:{onset}:{index}",
                scope,
                (
                    ("onset_end", onset),
                    ("confirmed_end", episode.get("confirmed_end")),
                    ("baseline_end", episode.get("baseline_end")),
                    ("disposition", episode.get("disposition")),
                    (
                        "contributing_axes",
                        ",".join(episode.get("contributing_axes", ())) or "none",
                    ),
                    ("censor_reason", episode.get("censor_reason") or "none"),
                ),
                window_start=onset,
                window_end=last,
                boundary=boundary,
            )
        )
    lineage = report.lineage
    node_rows: list[ResearchReportRow] = []
    for node in lineage.get("nodes", ()):
        start = _as_tick(node.get("window_start"))
        end = _as_tick(node.get("window_end"), default=start)
        node_rows.append(
            _row(
                f"node:{node.get('node_id')}",
                node.get("node_id"),
                (
                    ("window_start", start),
                    ("window_end", end),
                    ("member_count", node.get("member_count")),
                    ("end_living_count", node.get("end_living_count")),
                    ("lane_count", node.get("lane_count")),
                ),
                window_start=start,
                window_end=end,
                boundary=boundary,
            )
        )
    edge_rows: list[ResearchReportRow] = []
    for index, edge in enumerate(lineage.get("edges", ())):
        start = _as_tick(edge.get("from_window_end"))
        end = _as_tick(edge.get("to_window_start"), default=start)
        edge_rows.append(
            _row(
                f"edge:{index}:{edge.get('from_id')}:{edge.get('to_id')}",
                f"{edge.get('from_id')}->{edge.get('to_id')}",
                (
                    ("kind", edge.get("kind")),
                    ("from_window_end", start),
                    ("to_window_start", end),
                    (
                        "unambiguous_shared_count",
                        edge.get("unambiguous_shared_count"),
                    ),
                ),
                window_start=start,
                window_end=end,
                boundary=boundary,
            )
        )
    digest = hashlib.sha256(
        encode_collapse_recovery_report(report)
    ).hexdigest()
    anchor = _anchor_digest(
        run_id=report.run_id,
        family=ResearchReportFamily.COLLAPSE_RECOVERY,
        boundary=boundary,
        last_anchor=collector.last_anchor,
        anchors=collector.anchors,
    )
    complete_windows = sum(
        1 for window in report.windows if window.get("complete") is True
    )
    sections = (
        _section(
            "windows",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="collapse-recovery",
            method_version=report.policy_version,
            unit="window",
            boundary=boundary,
            window_start=0,
            window_end=window_end,
            eligible=len(report.windows),
            observed=complete_windows,
            excluded=len(report.windows) - complete_windows,
            coverage_reason=coverage,
            rows=window_rows,
        ),
        _section(
            "episodes",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="collapse-recovery",
            method_version=report.policy_version,
            unit="episode",
            boundary=boundary,
            window_start=0,
            window_end=window_end,
            eligible=None,
            observed=len(episode_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=episode_rows,
        ),
        _section(
            "lineage-nodes",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="collapse-recovery",
            method_version=report.policy_version,
            unit="node",
            boundary=boundary,
            window_start=0,
            window_end=window_end,
            eligible=None,
            observed=len(node_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=node_rows,
        ),
        _section(
            "lineage-edges",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="collapse-recovery",
            method_version=report.policy_version,
            unit="edge",
            boundary=boundary,
            window_start=0,
            window_end=window_end,
            eligible=None,
            observed=len(edge_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=edge_rows,
        ),
    )
    return _Projection(
        report_schema=report.schema_version,
        report_digest=digest,
        dataset_versions=(
            ("collapse-recovery-report", report.schema_version),
            ("collapse-recovery-policy", report.policy_version),
        ),
        dataset_digests=(config_fingerprint, anchor, digest),
        window_start=0,
        window_end=window_end,
        coverage_reason=coverage,
        sections=sections,
    )


def _project_institution(
    report: Any,
    *,
    result: SimulationRunnerResult,
    collector: InstitutionNetworkReportCollector,
    config_fingerprint: str,
) -> _Projection:
    boundary = result.ticks_committed
    window_end = _bounded_end(
        report.captured_through, boundary=boundary, start=0
    )
    baseline = report.selected_baseline_end
    window_start = (
        max(0, _as_tick(baseline) - _as_tick(report.window_ticks))
        if baseline is not None
        else 0
    )
    window_start = min(window_start, window_end)
    coverage = report.capture_reason
    coverage_rows: list[ResearchReportRow] = []
    for row in report.lane_coverage:
        interval_start = _as_tick(row.get("interval_start"))
        interval_end = _as_tick(
            row.get("interval_end"), default=window_end
        )
        coverage_rows.append(
            _row(
                f"lane:{row.get('lane')}",
                row.get("lane"),
                (
                    ("status", row.get("status")),
                    (
                        "reasons",
                        ",".join(row.get("reasons", ())) or "none",
                    ),
                    ("interval_start", interval_start),
                    ("interval_end", interval_end),
                ),
                window_start=interval_start,
                window_end=interval_end,
                boundary=boundary,
            )
        )
    node_rows = [
        _row(
            f"node:{row.get('node_id')}",
            row.get("node_id"),
            (("node_id", row.get("node_id")),),
            window_start=window_start,
            window_end=window_end,
            boundary=boundary,
        )
        for row in report.nodes
    ]
    edge_rows: list[ResearchReportRow] = []
    for index, row in enumerate(report.edges):
        start = _as_tick(row.get("first_tick"))
        end = _as_tick(row.get("last_tick"), default=start)
        edge_rows.append(
            _row(
                f"edge:{index}:{row.get('provider_id')}:{row.get('consumer_id')}",
                f"{row.get('provider_id')}->{row.get('consumer_id')}",
                (
                    ("lane", row.get("lane")),
                    ("requirement_key", row.get("requirement_key")),
                    ("support", row.get("support")),
                    ("use_count", row.get("use_count")),
                    ("eligible", row.get("eligible")),
                ),
                window_start=start,
                window_end=end,
                boundary=boundary,
            )
        )
    dependence_rows = [
        _row(
            f"dependence:{row.get('provider_id')}",
            row.get("provider_id"),
            (
                ("direct_consumer_count", row.get("direct_consumer_count")),
                (
                    "indirect_reachable_count",
                    row.get("indirect_reachable_count"),
                ),
                ("max_wave", row.get("max_wave")),
                (
                    "covered_slot_denominator",
                    row.get("covered_slot_denominator"),
                ),
            ),
            window_start=window_start,
            window_end=window_end,
            boundary=boundary,
        )
        for row in report.dependence
    ]
    scenario_rows = [
        _row(
            f"scenario:{row.scenario_digest}",
            row.scenario_digest,
            (
                ("mode", row.mode.value),
                ("observed_tick", row.observed_tick),
                ("seed_count", len(row.seed_ids)),
            ),
            window_start=window_start,
            window_end=window_end,
            boundary=boundary,
        )
        for row in report.scenarios
    ]
    digest = hashlib.sha256(
        encode_institution_network_report(report)
    ).hexdigest()
    anchor = _anchor_digest(
        run_id=report.run_id,
        family=ResearchReportFamily.INSTITUTION_NETWORKS,
        boundary=boundary,
        last_anchor=collector.last_anchor,
        anchors=collector.anchors,
    )
    dataset_digests = [config_fingerprint, anchor, digest]
    if isinstance(report.baseline_digest, str):
        dataset_digests.append(report.baseline_digest)
    sections = (
        _section(
            "lane-coverage",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="institution-networks",
            method_version=report.policy_version,
            unit="lane",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(coverage_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=coverage_rows,
        ),
        _section(
            "nodes",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="institution-networks",
            method_version=report.policy_version,
            unit="node",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(node_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=node_rows,
        ),
        _section(
            "edges",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="institution-networks",
            method_version=report.policy_version,
            unit="edge",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(edge_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=edge_rows,
        ),
        _section(
            "dependence",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="institution-networks",
            method_version=report.policy_version,
            unit="provider",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(dependence_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=dependence_rows,
        ),
        _section(
            "scenarios",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="institution-networks",
            method_version=report.policy_version,
            unit="scenario",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=report.observed_eligible_count,
            observed=report.observed_emitted_count,
            excluded=None,
            coverage_reason=coverage,
            rows=scenario_rows,
        ),
    )
    return _Projection(
        report_schema=report.schema_version,
        report_digest=digest,
        dataset_versions=(
            ("institution-network-report", report.schema_version),
            ("institution-network-policy", report.policy_version),
        ),
        dataset_digests=tuple(dataset_digests),
        window_start=window_start,
        window_end=window_end,
        coverage_reason=coverage,
        sections=sections,
    )


def _project_ideology(
    report: Any,
    *,
    result: SimulationRunnerResult,
    collector: IdeologyLikeReportCollector,
    config_fingerprint: str,
) -> _Projection:
    boundary = result.ticks_committed
    window_end = _bounded_end(
        report.analyzed_prefix_ticks, boundary=boundary, start=0
    )
    window_start = min(
        (_as_tick(window.window_start) for window in report.windows),
        default=0,
    )
    window_start = min(window_start, window_end)
    coverage = (
        report.coverage_reason_codes[0]
        if report.coverage_reason_codes
        else (
            None
            if report.coverage_status == "complete"
            else report.coverage_status
        )
    )
    window_rows: list[ResearchReportRow] = []
    cluster_rows: list[ResearchReportRow] = []
    observed_living = 0
    observed_count = 0
    for window in report.windows:
        start = _as_tick(window.window_start)
        end = _as_tick(window.window_end, default=start)
        observed_living += window.living_count
        observed_count += window.observed_count
        window_rows.append(
            _row(
                f"window:{start}:{end}",
                f"window-{start}-{end}",
                (
                    ("structure_coverage", window.structure_coverage),
                    ("living_count", window.living_count),
                    ("observed_count", window.observed_count),
                    ("contested_issue_count", window.contested_issue_count),
                    ("cluster_count", len(window.clusters)),
                    (
                        "uptake_rate_milli",
                        window.totals.uptake_rate_milli,
                    ),
                ),
                window_start=start,
                window_end=end,
                boundary=boundary,
            )
        )
        for cluster in window.clusters:
            cluster_rows.append(
                _row(
                    f"cluster:{end}:{cluster.cluster.cluster_id}",
                    cluster.cluster.cluster_id,
                    (
                        ("transmission_status", cluster.transmission_status),
                        ("episode_id", cluster.episode_id or "none"),
                        ("owner_count", cluster.cluster.owner_count),
                        ("atom_count", cluster.cluster.atom_count),
                        ("theme_count", cluster.cluster.theme_count),
                        (
                            "coherence_milli",
                            cluster.cluster.coherence_milli,
                        ),
                        (
                            "uptake_rate_milli",
                            cluster.transmission.uptake_rate_milli,
                        ),
                    ),
                    window_start=start,
                    window_end=end,
                    boundary=boundary,
                )
            )
    transition_rows = [
        _row(
            (
                f"transition:{row.from_window_end}:{row.to_window_end}:"
                f"{row.from_cluster_id or 'none'}:{row.to_cluster_id or 'none'}"
            ),
            f"transition-{row.from_window_end}-{row.to_window_end}",
            (
                ("kind", row.kind),
                ("common_atom_count", row.common_atom_count),
                ("union_atom_count", row.union_atom_count),
                ("jaccard_milli", row.jaccard_milli),
                ("member_jaccard_milli", row.member_jaccard_milli),
            ),
            window_start=row.from_window_end,
            window_end=row.to_window_end,
            boundary=boundary,
        )
        for row in report.transitions
    ]
    persistence_rows = [
        _row(
            f"persistence:{row.episode_id}",
            row.episode_id,
            (
                ("start_window_end", row.start_window_end),
                ("end_window_end", row.end_window_end),
                ("count", row.count),
                ("span_ticks", row.span_ticks),
                ("start_censored", row.start_censored),
                ("end_censored", row.end_censored),
            ),
            window_start=row.start_window_end,
            window_end=row.end_window_end,
            boundary=boundary,
        )
        for row in report.persistence_episodes
    ]
    digest = _digest_json(_ideology_document(report))
    anchor = _anchor_digest(
        run_id=report.run_id,
        family=ResearchReportFamily.IDEOLOGY_LIKE,
        boundary=boundary,
        last_anchor=collector.last_anchor,
        anchors=collector.anchors,
    )
    sections = (
        _section(
            "windows",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="ideology-like-systems",
            method_version=report.format_version,
            unit="window",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=observed_living,
            observed=observed_count,
            excluded=max(0, observed_living - observed_count),
            coverage_reason=coverage,
            rows=window_rows,
        ),
        _section(
            "clusters",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="ideology-like-systems",
            method_version=report.format_version,
            unit="cluster",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(cluster_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=cluster_rows,
        ),
        _section(
            "transitions",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="ideology-like-systems",
            method_version=report.format_version,
            unit="transition",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(transition_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=transition_rows,
        ),
        _section(
            "persistence",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="ideology-like-systems",
            method_version=report.format_version,
            unit="episode",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(persistence_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=persistence_rows,
        ),
    )
    return _Projection(
        report_schema=report.format_version,
        report_digest=digest,
        dataset_versions=(
            ("ideology-like-systems-report", report.format_version),
        ),
        dataset_digests=(
            report.codebook_digest,
            config_fingerprint,
            anchor,
            digest,
        ),
        window_start=window_start,
        window_end=window_end,
        coverage_reason=coverage,
        sections=sections,
    )


def _project_religion(
    report: Any,
    *,
    result: SimulationRunnerResult,
    collector: ReligionLikeReportCollector,
    config_fingerprint: str,
) -> _Projection:
    boundary = result.ticks_committed
    window_end = _bounded_end(
        report.last_boundary_tick, boundary=boundary, start=0
    )
    window_start = min(
        (
            _as_tick(window.start_tick)
            for window in report.profile_windows
        ),
        default=0,
    )
    window_start = min(window_start, window_end)
    coverage = (
        report.coverage_reason_codes[0]
        if report.coverage_reason_codes
        else (
            None
            if report.coverage_status == "complete"
            else report.coverage_status
        )
    )
    window_rows: list[ResearchReportRow] = []
    support_rows: list[ResearchReportRow] = []
    variant_rows: list[ResearchReportRow] = []
    for window in report.profile_windows:
        start = _as_tick(window.start_tick)
        end = _as_tick(window.end_tick, default=start)
        window_rows.append(
            _row(
                f"profile-window:{window.profile_id}:{start}",
                window.profile_id,
                (
                    ("outcome", window.outcome),
                    ("coverage_complete", window.coverage_complete),
                    (
                        "endpoint_owner_count",
                        len(window.endpoint_owner_ids),
                    ),
                    (
                        "excluded_earlier_owners",
                        window.excluded_earlier_owners,
                    ),
                    ("variant_count", len(window.variants)),
                    (
                        "qualified_variant_count",
                        len(window.qualified_variants),
                    ),
                    ("start_tick", start),
                    ("end_tick", end),
                ),
                window_start=start,
                window_end=end,
                boundary=boundary,
            )
        )
        for support in window.atom_support:
            support_rows.append(
                _row(
                    (
                        f"support:{window.profile_id}:{start}:"
                        f"{support.lane}:{support.selector_id}"
                    ),
                    f"{support.lane}:{support.selector_id}",
                    (
                        (
                            "total_positive_owners",
                            support.total_positive_owners,
                        ),
                        (
                            "complete_case_positive_owners",
                            support.complete_case_positive_owners,
                        ),
                        ("eligible_owners", support.eligible_owners),
                        (
                            "complete_case_owners",
                            support.complete_case_owners,
                        ),
                        (
                            "complete_case_fraction_milli",
                            support.complete_case_fraction_milli,
                        ),
                    ),
                    window_start=start,
                    window_end=end,
                    boundary=boundary,
                )
            )
        for variant in window.variants:
            variant_rows.append(
                _row(
                    f"variant:{variant.node_id}",
                    variant.node_id,
                    (
                        ("profile_id", variant.profile_id),
                        ("status", variant.status),
                        ("owner_count", variant.owner_count),
                        ("signature_size", len(variant.signature)),
                    ),
                    window_start=start,
                    window_end=end,
                    boundary=boundary,
                )
            )
    digest = _digest_json(_religion_document(report))
    anchor = _anchor_digest(
        run_id=report.run_id,
        family=ResearchReportFamily.RELIGION_LIKE,
        boundary=boundary,
        last_anchor=collector.last_anchor,
        anchors=collector.anchors,
    )
    sections = (
        _section(
            "profile-windows",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="religion-like-systems",
            method_version=report.version,
            unit="profile_window",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(window_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=window_rows,
        ),
        _section(
            "atom-support",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="religion-like-systems",
            method_version=report.version,
            unit="owner",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(support_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=support_rows,
        ),
        _section(
            "variants",
            evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
            method_id="religion-like-systems",
            method_version=report.version,
            unit="variant",
            boundary=boundary,
            window_start=window_start,
            window_end=window_end,
            eligible=None,
            observed=len(variant_rows),
            excluded=None,
            coverage_reason=coverage,
            rows=variant_rows,
        ),
    )
    return _Projection(
        report_schema=report.version,
        report_digest=digest,
        dataset_versions=(("religion-like-systems-report", report.version),),
        dataset_digests=(
            report.study_digest,
            config_fingerprint,
            anchor,
            digest,
        ),
        window_start=window_start,
        window_end=window_end,
        coverage_reason=coverage,
        sections=sections,
    )


_PROJECTORS: Final[
    dict[ResearchReportFamily, Callable[..., _Projection]]
] = {
    ResearchReportFamily.RESILIENCE: _project_resilience,
    ResearchReportFamily.COLLAPSE_RECOVERY: _project_collapse,
    ResearchReportFamily.INSTITUTION_NETWORKS: _project_institution,
    ResearchReportFamily.IDEOLOGY_LIKE: _project_ideology,
    ResearchReportFamily.RELIGION_LIKE: _project_religion,
}

_FINALIZERS: Final[
    dict[ResearchReportFamily, Callable[..., _FinalizedFamily]]
] = {
    ResearchReportFamily.RESILIENCE: _finalize_resilience,
    ResearchReportFamily.COLLAPSE_RECOVERY: _finalize_collapse,
    ResearchReportFamily.INSTITUTION_NETWORKS: _finalize_institution,
    ResearchReportFamily.IDEOLOGY_LIKE: _finalize_ideology,
    ResearchReportFamily.RELIGION_LIKE: _finalize_religion,
}


async def capture_research_report_views(
    runner: SimulationRunner,
    *,
    families: Sequence[ResearchReportFamily | str],
    codebook: BeliefThemeCodebook | None = None,
    religion_study: ReligionLikeStudy | None = None,
    institution_baseline_end: int | None = None,
    institution_seed_ids: Sequence[str] = (),
    institution_study: object | None = None,
) -> ResearchReportCaptureResult:
    """Run once and capture all selected detached report families."""

    from simulation.runner_serialization import runner_config_fingerprint

    selected = selected_research_report_families(families)
    collectors: list[Any] = []
    for family in selected:
        try:
            collector = _new_collector(
                family,
                runner,
                codebook=codebook,
                religion_study=religion_study,
                institution_baseline_end=institution_baseline_end,
                institution_seed_ids=institution_seed_ids,
                institution_study=institution_study,
            )
        except ResearchReportPublicationError:
            raise
        except (TypeError, ValueError) as exc:
            raise ResearchReportPublicationError(
                "family_inputs_invalid"
            ) from exc
        supported, reason = collector.supported()
        if not supported:
            raise ResearchReportPublicationError(reason or "family_unsupported")
        collectors.append(collector)

    config_fingerprint = runner_config_fingerprint(runner.config)
    await runner.initialize_finalized_boundary()

    for family, collector in zip(selected, collectors, strict=True):
        await _sample_safely(collector, expect_batch=False, stage="baseline")
        if family is ResearchReportFamily.COLLAPSE_RECOVERY:
            collector.begin_baseline_coverage()

    stop_reason: RunnerStopReasonCode | None = None
    aborted = False
    while stop_reason is None:
        receipt = await runner.run_tick()
        if receipt.status is RunnerAttemptStatus.ABORTED:
            aborted = True
            stop_reason = (
                receipt.stop_reason
                if receipt.stop_reason is not None
                else RunnerStopReasonCode.AUTHORITY_FAILURE
            )
            break
        stop_reason = receipt.stop_reason
        if (
            stop_reason is None
            and runner.ticks_committed >= runner.config.stop_policy.max_ticks
        ):
            stop_reason = RunnerStopReasonCode.MAX_TICKS
        if stop_reason is not None:
            continue
        for collector in collectors:
            if collector.sealed:
                continue
            await _sample_safely(
                collector, expect_batch=True, stage="tick"
            )

    result = await runner.finish_run(stop_reason)
    result_stop = getattr(result, "stop_reason", None)
    if aborted or (
        type(result_stop) is RunnerStopReasonCode
        and is_failure_stop_reason(result_stop)
    ):
        outcomes = tuple(
            ResearchReportCaptureOutcome(
                family=family,
                status="aborted",
                reason_code="scientific_abort",
                view=None,
                report=None,
            )
            for family in selected
        )
        return ResearchReportCaptureResult(result=result, outcomes=outcomes)

    for collector in collectors:
        if collector.sealed:
            continue
        if collector.needs_terminal(result):
            await _sample_safely(
                collector, expect_batch=True, stage="terminal"
            )

    outcomes_list: list[ResearchReportCaptureOutcome] = []
    for family, collector in zip(selected, collectors, strict=True):
        problem = _anchor_problem(collector, result)
        if problem is not None:
            outcomes_list.append(
                ResearchReportCaptureOutcome(
                    family=family,
                    status="unavailable",
                    reason_code=problem,
                    view=None,
                    report=None,
                )
            )
            continue
        finalized = _FINALIZERS[family](collector, result)
        if finalized.report is None:
            outcomes_list.append(
                ResearchReportCaptureOutcome(
                    family=family,
                    status=finalized.status,
                    reason_code=finalized.reason_code,
                    view=None,
                    report=None,
                )
            )
            continue
        projection = _PROJECTORS[family](
            finalized.report,
            result=result,
            collector=collector,
            config_fingerprint=config_fingerprint,
        )
        view = build_research_report_view(
            run_id=result.run_id.value,
            family=family,
            boundary=result.ticks_committed,
            report_schema=projection.report_schema,
            report_digest=projection.report_digest,
            dataset_versions=projection.dataset_versions,
            dataset_digests=projection.dataset_digests,
            audit_report_digest=None,
            window_start=projection.window_start,
            window_end=projection.window_end,
            coverage_reason=projection.coverage_reason,
            sections=projection.sections,
        )
        outcomes_list.append(
            ResearchReportCaptureOutcome(
                family=family,
                status=finalized.status,
                reason_code=finalized.reason_code,
                view=view,
                report=finalized.report,
            )
        )
    _LOG.info(
        "research_report_capture_complete run_id=%s families=%s views=%s",
        result.run_id.value,
        ",".join(family.value for family in selected),
        sum(1 for outcome in outcomes_list if outcome.view is not None),
    )
    return ResearchReportCaptureResult(
        result=result, outcomes=tuple(outcomes_list)
    )


def build_research_report_view(
    *,
    run_id: str,
    family: ResearchReportFamily,
    boundary: int,
    report_schema: str,
    report_digest: str,
    dataset_versions: tuple[tuple[str, str], ...],
    dataset_digests: tuple[str, ...],
    audit_report_digest: str | None,
    window_start: int,
    window_end: int,
    coverage_reason: str | None,
    sections: tuple[ResearchReportSection, ...],
) -> ResearchReportView:
    """Build one canonical view; the caller supplies native section rows."""

    draft = ResearchReportView(
        schema_version=RESEARCH_REPORT_VIEW_SCHEMA,
        revision="0" * 64,
        run_id=run_id,
        family=family,
        boundary=boundary,
        report_schema=report_schema,
        report_digest=report_digest,
        dataset_versions=dataset_versions,
        dataset_digests=dataset_digests,
        audit_report_digest=audit_report_digest,
        window_start=window_start,
        window_end=window_end,
        coverage_reason=coverage_reason,
        sections=sections,
    )
    return replace(draft, revision=research_report_view_revision(draft))

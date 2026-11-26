"""Canonical organization-politics report and strict codec.

Pure analysis: compose Task 4/5 findings into bounded windows, then
encode/decode under a 2 MiB cap. No experiments, persistence, or API imports.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

from analysis.organization_politics_factions import (
    PoliticsAttributedHelp,
    PoliticsPatternRow,
    derive_organization_politics_patterns,
    derive_politics_pattern_id,
)
from analysis.organization_politics_issues import (
    ANALYSIS_WORK_BUDGET,
    ORGANIZATION_POLITICS_WINDOW_TICKS,
    OrganizationPoliticsAnalysisError,
    OrganizationPoliticsCalculatorInputs,
    OrganizationPoliticsClassification,
    PoliticsCoverageRow,
    PoliticsIssueRow,
    attribute_organization_politics_help,
    classify_organization_politics,
    derive_politics_issue_id,
)
from simulation.organization_politics_evidence import PoliticsReceipt
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "MAX_ORGANIZATION_POLITICS_ISSUE_PATTERN_ROWS",
    "MAX_ORGANIZATION_POLITICS_PATTERN_PEOPLE",
    "MAX_ORGANIZATION_POLITICS_REPORT_BYTES",
    "MAX_ORGANIZATION_POLITICS_REPORT_WINDOWS",
    "MAX_ORGANIZATION_POLITICS_WITNESSES",
    "MIN_ORGANIZATION_POLITICS_PATTERN_PEOPLE",
    "ORGANIZATION_POLITICS_POLICY_VERSION",
    "ORGANIZATION_POLITICS_REPORT_SCHEMA",
    "OrganizationPoliticsReport",
    "OrganizationPoliticsReportCodecError",
    "OrganizationPoliticsReportWindow",
    "build_organization_politics_report",
    "decode_organization_politics_report",
    "encode_organization_politics_report",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "analysis.organization_politics_report"
)

ORGANIZATION_POLITICS_REPORT_SCHEMA: Final[str] = "organization-politics-report-v1"
ORGANIZATION_POLITICS_POLICY_VERSION: Final[str] = "organization-politics.v1"
MAX_ORGANIZATION_POLITICS_REPORT_BYTES: Final[int] = 2 * 1024 * 1024
MAX_ORGANIZATION_POLITICS_REPORT_WINDOWS: Final[int] = 16
MAX_ORGANIZATION_POLITICS_WITNESSES: Final[int] = 32_768
MAX_ORGANIZATION_POLITICS_ISSUE_PATTERN_ROWS: Final[int] = 4_096
MIN_ORGANIZATION_POLITICS_PATTERN_PEOPLE: Final[int] = 2
MAX_ORGANIZATION_POLITICS_PATTERN_PEOPLE: Final[int] = 128

_EVIDENCE_BASIS: Final[str] = "committed_receipts"
_COVERAGE_STATUS: Final[frozenset[str]] = frozenset({"complete", "partial"})
_WITNESS_FAMILIES: Final[frozenset[str]] = frozenset(
    {"agency", "operation", "help", "death"}
)
_ISSUE_KINDS: Final[tuple[str, ...]] = (
    "competing_proposals",
    "role_competition",
    "resource_dispute",
    "succession_dispute",
    "procedural_conflict",
)
_COVERAGE_LANES: Final[tuple[str, ...]] = (*_ISSUE_KINDS, "faction_patterns")
_GAP_REASONS: Final[frozenset[str]] = frozenset(
    {
        "pruned_context",
        "analysis_work_limit",
        "unresolved_anchor",
        "unresolved_revision",
    }
)
_FACTION_EXCLUSION_REASONS: Final[frozenset[str]] = frozenset(
    {"alliance_only", "alignment_only"}
)

_ROOT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "policy_version",
        "run_id",
        "evidence_basis",
        "ticks_committed",
        "uncovered_tail_ticks",
        "windows",
    }
)
_WINDOW_KEYS: Final[frozenset[str]] = frozenset(
    {
        "start_tick",
        "end_tick",
        "coverage",
        "witnesses",
        "issues",
        "patterns",
    }
)
_COVERAGE_KEYS: Final[frozenset[str]] = frozenset(
    {"lane", "status", "eligible_count", "excluded_by_reason"}
)
_EXCLUSION_KEYS: Final[frozenset[str]] = frozenset({"reason", "count"})
_WITNESS_KEYS: Final[frozenset[str]] = frozenset(
    {"event_id", "family", "tick", "actor_id"}
)
_WITNESS_REF_KEYS: Final[frozenset[str]] = frozenset({"event_id", "family"})
_ISSUE_KEYS: Final[frozenset[str]] = frozenset(
    {
        "id",
        "organization_id",
        "kind",
        "comparison_key",
        "first_tick",
        "last_tick",
        "witness_refs",
    }
)
_PATTERN_KEYS: Final[frozenset[str]] = frozenset(
    {
        "id",
        "organization_id",
        "actor_ids",
        "proposition_keys",
        "pair_witnesses",
    }
)
_PAIR_KEYS: Final[frozenset[str]] = frozenset(
    {"actor_ids", "help_refs", "position_refs"}
)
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
        "party",
        "faction_score",
        "roster",
    }
)

CoverageStatus = Literal["complete", "partial"]


class OrganizationPoliticsReportCodecError(ValueError):
    """Closed codec failure with a stable reason code."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsReportWindow:
    """One sealed 32-tick politics window, including known-empty coverage."""

    start_tick: int
    end_tick: int
    coverage: tuple[Mapping[str, Any], ...]
    witnesses: tuple[Mapping[str, Any], ...]
    issues: tuple[Mapping[str, Any], ...]
    patterns: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsReport:
    """Canonical programmatic artifact for organization politics."""

    schema_version: str
    policy_version: str
    run_id: str
    evidence_basis: str
    ticks_committed: int
    uncovered_tail_ticks: int
    windows: tuple[OrganizationPoliticsReportWindow, ...]


def build_organization_politics_report(
    inputs: OrganizationPoliticsCalculatorInputs,
    *,
    work_budget: int = ANALYSIS_WORK_BUDGET,
    classification: OrganizationPoliticsClassification | None = None,
    help_rows: Sequence[PoliticsAttributedHelp] = (),
    patterns: Sequence[PoliticsPatternRow] | None = None,
    alliance_only_excluded: int = 0,
    alignment_only_excluded: int = 0,
    help_coverage: Sequence[PoliticsCoverageRow] = (),
) -> OrganizationPoliticsReport:
    """Compose Task 4/5 rows into a bounded multi-window report.

    When ``classification`` / ``patterns`` are omitted, derive them from the
    sealed calculator inputs. Callers may inject precomputed rows for tests.
    """

    if type(inputs) is not OrganizationPoliticsCalculatorInputs:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_input"
        )
    budget = require_exact_nonneg_int("work_budget", work_budget)

    resolved_classification = classification
    resolved_help_coverage = tuple(help_coverage)
    if resolved_classification is None:
        try:
            resolved_classification = classify_organization_politics(
                inputs, work_budget=budget
            )
        except OrganizationPoliticsAnalysisError as exc:
            raise OrganizationPoliticsReportCodecError(exc.reason_code) from exc
    if resolved_classification.report_error is not None:
        raise OrganizationPoliticsReportCodecError(
            resolved_classification.report_error
        )

    attributed_help = tuple(help_rows)
    if not attributed_help and patterns is None:
        try:
            help_attr = attribute_organization_politics_help(
                inputs, work_budget=budget
            )
        except OrganizationPoliticsAnalysisError as exc:
            raise OrganizationPoliticsReportCodecError(exc.reason_code) from exc
        if help_attr.report_error is not None:
            raise OrganizationPoliticsReportCodecError(help_attr.report_error)
        attributed_help = tuple(
            PoliticsAttributedHelp(
                organization_id=row.organization_id,
                window_start=row.window_start,
                giver_id=row.giver_id,
                recipient_id=row.recipient_id,
                event_id=row.event_id,
                tick=row.tick,
            )
            for row in help_attr.help_rows
        )
        resolved_help_coverage = help_attr.coverage

    if patterns is None:
        derived = derive_organization_politics_patterns(
            run_id=inputs.run_id,
            classification=resolved_classification,
            help_rows=attributed_help,
            work_budget=budget,
        )
        if derived.report_error is not None:
            raise OrganizationPoliticsReportCodecError(derived.report_error)
        pattern_rows = derived.patterns
        alliance_only = derived.alliance_only_excluded
        alignment_only = derived.alignment_only_excluded
    else:
        pattern_rows = tuple(patterns)
        alliance_only = require_exact_nonneg_int(
            "alliance_only_excluded", alliance_only_excluded
        )
        alignment_only = require_exact_nonneg_int(
            "alignment_only_excluded", alignment_only_excluded
        )

    report = _assemble_report(
        inputs=inputs,
        classification=resolved_classification,
        pattern_rows=pattern_rows,
        alliance_only=alliance_only,
        alignment_only=alignment_only,
        help_coverage=resolved_help_coverage,
        attributed_help=attributed_help,
    )
    encoded = encode_organization_politics_report(report)
    if len(encoded) > MAX_ORGANIZATION_POLITICS_REPORT_BYTES:
        raise OrganizationPoliticsReportCodecError("report_budget")
    _LOG.debug(
        "organization_politics_report_built run_id=%s windows=%s issues=%s "
        "patterns=%s witnesses=%s",
        report.run_id,
        len(report.windows),
        sum(len(window.issues) for window in report.windows),
        sum(len(window.patterns) for window in report.windows),
        sum(len(window.witnesses) for window in report.windows),
    )
    return report


def encode_organization_politics_report(report: OrganizationPoliticsReport) -> bytes:
    """Encode one report as canonical UTF-8 JSON bytes."""

    if type(report) is not OrganizationPoliticsReport:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_input"
        )
    _validate_report_shape(report)
    document = _report_document(report)
    encoded = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    if len(encoded) > MAX_ORGANIZATION_POLITICS_REPORT_BYTES:
        raise OrganizationPoliticsReportCodecError("report_budget")
    return encoded


def decode_organization_politics_report(payload: bytes) -> OrganizationPoliticsReport:
    """Decode and validate canonical report bytes."""

    if type(payload) is not bytes:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_input"
        )
    if len(payload) > MAX_ORGANIZATION_POLITICS_REPORT_BYTES:
        raise OrganizationPoliticsReportCodecError("report_budget")
    try:
        document = json.loads(
            payload.decode("utf-8"), object_pairs_hook=_reject_duplicates
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_json"
        ) from exc
    if type(document) is not dict:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    report = _parse_report_document(document)
    round_trip = encode_organization_politics_report(report)
    if round_trip != payload:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_canonical"
        )
    return report


def _assemble_report(
    *,
    inputs: OrganizationPoliticsCalculatorInputs,
    classification: OrganizationPoliticsClassification,
    pattern_rows: Sequence[PoliticsPatternRow],
    alliance_only: int,
    alignment_only: int,
    help_coverage: Sequence[PoliticsCoverageRow],
    attributed_help: Sequence[PoliticsAttributedHelp],
) -> OrganizationPoliticsReport:
    covered = inputs.ticks_committed - inputs.uncovered_tail_ticks
    if covered < 0 or covered % ORGANIZATION_POLITICS_WINDOW_TICKS != 0:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_input"
        )
    window_count = covered // ORGANIZATION_POLITICS_WINDOW_TICKS
    if window_count > MAX_ORGANIZATION_POLITICS_REPORT_WINDOWS:
        raise OrganizationPoliticsReportCodecError("report_window_cap")

    receipt_index = _receipt_index(inputs.boundaries)
    issues_by_window: dict[int, list[PoliticsIssueRow]] = defaultdict(list)
    for issue_row in classification.issues:
        issues_by_window[issue_row.window_start].append(issue_row)
    patterns_by_window: dict[int, list[PoliticsPatternRow]] = defaultdict(list)
    for pattern_row in pattern_rows:
        patterns_by_window[pattern_row.window_start].append(pattern_row)

    coverage_by_window: dict[int, list[PoliticsCoverageRow]] = defaultdict(list)
    for coverage_row in (*classification.coverage, *help_coverage):
        coverage_by_window[coverage_row.window_start].append(coverage_row)

    # Distribute alliance/alignment exclusions into windows that have pattern
    # candidates; when none, attach to window 0 if present.
    faction_pair_totals = _faction_pair_totals(
        pattern_rows=pattern_rows,
        attributed_help=attributed_help,
        positions=classification.positions,
        alliance_only=alliance_only,
        alignment_only=alignment_only,
    )

    windows: list[OrganizationPoliticsReportWindow] = []
    total_witnesses = 0
    total_issue_pattern = 0
    for window_index in range(window_count):
        start = window_index * ORGANIZATION_POLITICS_WINDOW_TICKS
        end = start + ORGANIZATION_POLITICS_WINDOW_TICKS
        window_issues = tuple(
            sorted(
                issues_by_window.get(start, ()),
                key=lambda row: (
                    row.organization_id,
                    row.kind,
                    row.comparison_key,
                    row.issue_id,
                ),
            )
        )
        window_patterns = tuple(
            sorted(
                patterns_by_window.get(start, ()),
                key=lambda row: (
                    row.organization_id,
                    row.actor_ids,
                    row.proposition_keys,
                    row.pattern_id,
                ),
            )
        )
        for pattern in window_patterns:
            people = len(pattern.actor_ids)
            if (
                people < MIN_ORGANIZATION_POLITICS_PATTERN_PEOPLE
                or people > MAX_ORGANIZATION_POLITICS_PATTERN_PEOPLE
            ):
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_pattern_size"
                )
        total_issue_pattern += len(window_issues) + len(window_patterns)
        if total_issue_pattern > MAX_ORGANIZATION_POLITICS_ISSUE_PATTERN_ROWS:
            raise OrganizationPoliticsReportCodecError("report_row_cap")

        issue_dicts, pattern_dicts, witnesses = _window_rows(
            run_id=inputs.run_id,
            start=start,
            end=end,
            issues=window_issues,
            patterns=window_patterns,
            receipt_index=receipt_index,
        )
        total_witnesses += len(witnesses)
        if total_witnesses > MAX_ORGANIZATION_POLITICS_WITNESSES:
            raise OrganizationPoliticsReportCodecError("report_witness_cap")

        coverage = _window_coverage(
            start=start,
            issues=window_issues,
            patterns=window_patterns,
            coverage_rows=coverage_by_window.get(start, ()),
            faction_totals=faction_pair_totals.get(start),
        )
        windows.append(
            OrganizationPoliticsReportWindow(
                start_tick=start,
                end_tick=end,
                coverage=coverage,
                witnesses=witnesses,
                issues=issue_dicts,
                patterns=pattern_dicts,
            )
        )

    return OrganizationPoliticsReport(
        schema_version=ORGANIZATION_POLITICS_REPORT_SCHEMA,
        policy_version=ORGANIZATION_POLITICS_POLICY_VERSION,
        run_id=require_stable_id("run_id", inputs.run_id),
        evidence_basis=_EVIDENCE_BASIS,
        ticks_committed=require_exact_nonneg_int(
            "ticks_committed", inputs.ticks_committed
        ),
        uncovered_tail_ticks=require_exact_nonneg_int(
            "uncovered_tail_ticks", inputs.uncovered_tail_ticks
        ),
        windows=tuple(windows),
    )


def _faction_pair_totals(
    *,
    pattern_rows: Sequence[PoliticsPatternRow],
    attributed_help: Sequence[PoliticsAttributedHelp],
    positions: Sequence[Any],
    alliance_only: int,
    alignment_only: int,
) -> dict[int, tuple[int, int, int]]:
    """Return window_start -> (eligible_pairs, alliance_only, alignment_only)."""

    qualified_pairs: dict[int, set[tuple[str, str, str]]] = defaultdict(set)
    for pattern in pattern_rows:
        for pair in pattern.pair_witnesses:
            qualified_pairs[pattern.window_start].add(
                (pattern.organization_id, pair.actor_ids[0], pair.actor_ids[1])
            )

    # Attach global exclusion counters to the earliest window that has any
    # faction-related activity; otherwise window 0.
    active_windows = sorted(
        {
            *[row.window_start for row in pattern_rows],
            *[row.window_start for row in attributed_help],
            *[
                row.window_start
                for row in positions
                if getattr(row, "stance", None) in {"support", "oppose"}
            ],
        }
    )
    target = active_windows[0] if active_windows else 0
    out: dict[int, tuple[int, int, int]] = {}
    for window_start, pairs in qualified_pairs.items():
        local_alliance = alliance_only if window_start == target else 0
        local_alignment = alignment_only if window_start == target else 0
        out[window_start] = (
            len(pairs) + local_alliance + local_alignment,
            local_alliance,
            local_alignment,
        )
    if target not in out and (alliance_only or alignment_only or not active_windows):
        out[target] = (alliance_only + alignment_only, alliance_only, alignment_only)
    elif target in out:
        pass
    return out


def _window_coverage(
    *,
    start: int,
    issues: Sequence[PoliticsIssueRow],
    patterns: Sequence[PoliticsPatternRow],
    coverage_rows: Sequence[PoliticsCoverageRow],
    faction_totals: tuple[int, int, int] | None,
) -> tuple[dict[str, Any], ...]:
    exclusions: dict[str, dict[str, int]] = {lane: {} for lane in _COVERAGE_LANES}
    gap_lanes: set[str] = set()
    for row in coverage_rows:
        lanes: tuple[str, ...]
        if row.kind == "all":
            lanes = _COVERAGE_LANES
        elif row.kind in _COVERAGE_LANES:
            lanes = (row.kind,)
        else:
            continue
        for lane in lanes:
            exclusions[lane][row.reason] = (
                exclusions[lane].get(row.reason, 0) + row.count
            )
            if row.reason in _GAP_REASONS:
                gap_lanes.add(lane)

    issue_counts = {kind: 0 for kind in _ISSUE_KINDS}
    for issue in issues:
        issue_counts[issue.kind] = issue_counts.get(issue.kind, 0) + 1

    rows: list[dict[str, Any]] = []
    for lane in _COVERAGE_LANES:
        if lane == "faction_patterns":
            base_eligible = 0
            alliance_only = 0
            alignment_only = 0
            if faction_totals is not None:
                base_eligible, alliance_only, alignment_only = faction_totals
            if alliance_only:
                exclusions[lane]["alliance_only"] = (
                    exclusions[lane].get("alliance_only", 0) + alliance_only
                )
            if alignment_only:
                exclusions[lane]["alignment_only"] = (
                    exclusions[lane].get("alignment_only", 0) + alignment_only
                )
            finding_pairs = sum(len(pattern.pair_witnesses) for pattern in patterns)
            # Denominator: qualified pairs (or base eligible) plus non-pair gaps.
            gap_exclusions = sum(
                count
                for reason, count in exclusions[lane].items()
                if reason not in _FACTION_EXCLUSION_REASONS
            )
            if faction_totals is None:
                eligible = finding_pairs + sum(exclusions[lane].values())
            else:
                eligible = base_eligible + gap_exclusions
            status: CoverageStatus = (
                "partial" if lane in gap_lanes else "complete"
            )
            rows.append(
                {
                    "lane": lane,
                    "status": status,
                    "eligible_count": eligible,
                    "excluded_by_reason": _exclusion_rows(exclusions[lane]),
                }
            )
            continue
        excluded_total = sum(exclusions[lane].values())
        eligible = issue_counts.get(lane, 0) + excluded_total
        status = "partial" if lane in gap_lanes else "complete"
        rows.append(
            {
                "lane": lane,
                "status": status,
                "eligible_count": eligible,
                "excluded_by_reason": _exclusion_rows(exclusions[lane]),
            }
        )
    return tuple(rows)


def _exclusion_rows(counts: Mapping[str, int]) -> list[dict[str, Any]]:
    return [
        {"reason": reason, "count": counts[reason]}
        for reason in sorted(counts)
        if counts[reason] > 0
    ]


def _window_rows(
    *,
    run_id: str,
    start: int,
    end: int,
    issues: Sequence[PoliticsIssueRow],
    patterns: Sequence[PoliticsPatternRow],
    receipt_index: Mapping[tuple[str, str], PoliticsReceipt],
) -> tuple[
    tuple[dict[str, Any], ...],
    tuple[dict[str, Any], ...],
    tuple[dict[str, Any], ...],
]:
    needed: set[tuple[str, str]] = set()
    issue_dicts: list[dict[str, Any]] = []
    for issue in issues:
        expected_id = derive_politics_issue_id(
            run_id=run_id,
            organization_id=issue.organization_id,
            window_start=start,
            kind=issue.kind,
            comparison_key=issue.comparison_key,
        )
        if issue.issue_id != expected_id:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_id"
            )
        if not (start <= issue.first_tick <= issue.last_tick < end):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_tick"
            )
        refs = []
        for event_id, family in issue.witness_refs:
            if family not in _WITNESS_FAMILIES:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_invalid_family"
                )
            needed.add((event_id, family))
            refs.append({"event_id": event_id, "family": family})
        refs.sort(key=lambda item: (item["event_id"], item["family"]))
        issue_dicts.append(
            {
                "id": issue.issue_id,
                "organization_id": issue.organization_id,
                "kind": issue.kind,
                "comparison_key": list(issue.comparison_key),
                "first_tick": issue.first_tick,
                "last_tick": issue.last_tick,
                "witness_refs": refs,
            }
        )

    pattern_dicts: list[dict[str, Any]] = []
    for pattern in patterns:
        expected_id = derive_politics_pattern_id(
            run_id=run_id,
            organization_id=pattern.organization_id,
            window_start=start,
            actor_ids=pattern.actor_ids,
            proposition_keys=pattern.proposition_keys,
        )
        if pattern.pattern_id != expected_id:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_id"
            )
        if pattern.window_start != start:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_tick"
            )
        pair_rows: list[dict[str, Any]] = []
        for pair in pattern.pair_witnesses:
            for event_id in pair.help_refs:
                needed.add((event_id, "help"))
            for event_id in pair.position_refs:
                needed.add((event_id, "agency"))
            pair_rows.append(
                {
                    "actor_ids": list(pair.actor_ids),
                    "help_refs": list(pair.help_refs),
                    "position_refs": list(pair.position_refs),
                }
            )
        pair_rows.sort(key=lambda item: tuple(item["actor_ids"]))
        pattern_dicts.append(
            {
                "id": pattern.pattern_id,
                "organization_id": pattern.organization_id,
                "actor_ids": list(pattern.actor_ids),
                "proposition_keys": list(pattern.proposition_keys),
                "pair_witnesses": pair_rows,
            }
        )

    witnesses: list[dict[str, Any]] = []
    for event_id, family in sorted(needed):
        receipt = receipt_index.get((event_id, family))
        if receipt is None:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_dangling_ref"
            )
        if not (start <= receipt.tick < end):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_out_of_window"
            )
        witnesses.append(
            {
                "event_id": event_id,
                "family": family,
                "tick": receipt.tick,
                "actor_id": receipt.actor_id,
            }
        )

    for issue, issue_dict in zip(issues, issue_dicts, strict=True):
        for ref in issue_dict["witness_refs"]:
            receipt = receipt_index[(ref["event_id"], ref["family"])]
            if receipt.tick > issue.first_tick:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_witness_order"
                )

    return tuple(issue_dicts), tuple(pattern_dicts), tuple(witnesses)


def _receipt_index(
    boundaries: Sequence[Any],
) -> dict[tuple[str, str], PoliticsReceipt]:
    index: dict[tuple[str, str], PoliticsReceipt] = {}
    for boundary in boundaries:
        batch = boundary.batch
        if batch is None:
            continue
        for receipt in batch.receipts:
            key = (receipt.event_id, receipt.family)
            if key in index:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_duplicate_witness"
                )
            index[key] = receipt
    return index


def _report_document(report: OrganizationPoliticsReport) -> dict[str, Any]:
    return {
        "schema_version": report.schema_version,
        "policy_version": report.policy_version,
        "run_id": report.run_id,
        "evidence_basis": report.evidence_basis,
        "ticks_committed": report.ticks_committed,
        "uncovered_tail_ticks": report.uncovered_tail_ticks,
        "windows": [
            {
                "start_tick": window.start_tick,
                "end_tick": window.end_tick,
                "coverage": [dict(row) for row in window.coverage],
                "witnesses": [dict(row) for row in window.witnesses],
                "issues": [dict(row) for row in window.issues],
                "patterns": [dict(row) for row in window.patterns],
            }
            for window in report.windows
        ],
    }


def _validate_report_shape(report: OrganizationPoliticsReport) -> None:
    if report.schema_version != ORGANIZATION_POLITICS_REPORT_SCHEMA:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    if report.policy_version != ORGANIZATION_POLITICS_POLICY_VERSION:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    if report.evidence_basis != _EVIDENCE_BASIS:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    covered = report.ticks_committed - report.uncovered_tail_ticks
    if covered < 0 or covered % ORGANIZATION_POLITICS_WINDOW_TICKS != 0:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_input"
        )
    expected_windows = covered // ORGANIZATION_POLITICS_WINDOW_TICKS
    if len(report.windows) != expected_windows:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    if len(report.windows) > MAX_ORGANIZATION_POLITICS_REPORT_WINDOWS:
        raise OrganizationPoliticsReportCodecError("report_window_cap")
    total_witnesses = 0
    total_rows = 0
    seen_issue_ids: set[str] = set()
    seen_pattern_ids: set[str] = set()
    for index, window in enumerate(report.windows):
        start = index * ORGANIZATION_POLITICS_WINDOW_TICKS
        end = start + ORGANIZATION_POLITICS_WINDOW_TICKS
        if window.start_tick != start or window.end_tick != end:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_tick"
            )
        _validate_window_payload(window, run_id=report.run_id)
        total_witnesses += len(window.witnesses)
        total_rows += len(window.issues) + len(window.patterns)
        for issue in window.issues:
            issue_id = str(issue["id"])
            if issue_id in seen_issue_ids:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_duplicate_id"
                )
            seen_issue_ids.add(issue_id)
        for pattern in window.patterns:
            pattern_id = str(pattern["id"])
            if pattern_id in seen_pattern_ids:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_duplicate_id"
                )
            seen_pattern_ids.add(pattern_id)
            people = len(pattern["actor_ids"])
            if (
                people < MIN_ORGANIZATION_POLITICS_PATTERN_PEOPLE
                or people > MAX_ORGANIZATION_POLITICS_PATTERN_PEOPLE
            ):
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_pattern_size"
                )
    if total_witnesses > MAX_ORGANIZATION_POLITICS_WITNESSES:
        raise OrganizationPoliticsReportCodecError("report_witness_cap")
    if total_rows > MAX_ORGANIZATION_POLITICS_ISSUE_PATTERN_ROWS:
        raise OrganizationPoliticsReportCodecError("report_row_cap")


def _validate_window_payload(
    window: OrganizationPoliticsReportWindow, *, run_id: str
) -> None:
    if len(window.coverage) != len(_COVERAGE_LANES):
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    for expected_lane, row in zip(_COVERAGE_LANES, window.coverage, strict=True):
        if frozenset(row) != _COVERAGE_KEYS:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        if row["lane"] != expected_lane:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        if row["status"] not in _COVERAGE_STATUS:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_status"
            )
        if type(row["eligible_count"]) is not int or isinstance(
            row["eligible_count"], bool
        ):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_integer"
            )
        if row["eligible_count"] < 0:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_integer"
            )
        exclusions = row["excluded_by_reason"]
        if type(exclusions) is not list:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        seen_reasons: set[str] = set()
        previous = ""
        for item in exclusions:
            if type(item) is not dict or frozenset(item) != _EXCLUSION_KEYS:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_report_schema"
                )
            reason = item["reason"]
            count = item["count"]
            if type(reason) is not str or reason in seen_reasons:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_duplicate_key"
                )
            if reason < previous:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_report_canonical"
                )
            previous = reason
            seen_reasons.add(reason)
            if type(count) is not int or isinstance(count, bool) or count <= 0:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_invalid_integer"
                )

    witness_keys = {
        (str(row["event_id"]), str(row["family"])) for row in window.witnesses
    }
    if len(witness_keys) != len(window.witnesses):
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_duplicate_witness"
        )
    catalog: dict[tuple[str, str], Mapping[str, Any]] = {}
    previous_witness: tuple[str, str] | None = None
    for row in window.witnesses:
        if type(row) is not dict or frozenset(row) != _WITNESS_KEYS:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        event_id = require_stable_id("event_id", row["event_id"])
        family = str(row["family"])
        if family not in _WITNESS_FAMILIES:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_family"
            )
        key = (event_id, family)
        if previous_witness is not None and key < previous_witness:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_canonical"
            )
        previous_witness = key
        tick = row["tick"]
        if type(tick) is not int or isinstance(tick, bool):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_integer"
            )
        if not (window.start_tick <= tick < window.end_tick):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_out_of_window"
            )
        require_stable_id("actor_id", row["actor_id"])
        catalog[key] = row

    referenced: set[tuple[str, str]] = set()
    for issue in window.issues:
        if type(issue) is not dict or frozenset(issue) != _ISSUE_KEYS:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        kind = str(issue["kind"])
        if kind not in _ISSUE_KINDS:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_kind"
            )
        comparison_key = issue["comparison_key"]
        if type(comparison_key) is not list or any(
            type(item) is not str for item in comparison_key
        ):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        expected_id = derive_politics_issue_id(
            run_id=run_id,
            organization_id=str(issue["organization_id"]),
            window_start=window.start_tick,
            kind=kind,
            comparison_key=comparison_key,
        )
        if issue["id"] != expected_id:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_id"
            )
        first_tick = issue["first_tick"]
        last_tick = issue["last_tick"]
        if (
            type(first_tick) is not int
            or type(last_tick) is not int
            or isinstance(first_tick, bool)
            or isinstance(last_tick, bool)
        ):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_integer"
            )
        if not (
            window.start_tick <= first_tick <= last_tick < window.end_tick
        ):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_tick"
            )
        refs = issue["witness_refs"]
        if type(refs) is not list:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        for ref in refs:
            if type(ref) is not dict or frozenset(ref) != _WITNESS_REF_KEYS:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_report_schema"
                )
            key = (str(ref["event_id"]), str(ref["family"]))
            if key not in catalog:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_dangling_ref"
                )
            if catalog[key]["tick"] > first_tick:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_witness_order"
                )
            referenced.add(key)
            _check_issue_family(kind, key[1])

    for pattern in window.patterns:
        if type(pattern) is not dict or frozenset(pattern) != _PATTERN_KEYS:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        actor_ids = pattern["actor_ids"]
        proposition_keys = pattern["proposition_keys"]
        if type(actor_ids) is not list or type(proposition_keys) is not list:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        if list(actor_ids) != sorted(set(actor_ids)):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_actors"
            )
        if list(proposition_keys) != sorted(set(proposition_keys)) or not (
            proposition_keys
        ):
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_propositions"
            )
        expected_id = derive_politics_pattern_id(
            run_id=run_id,
            organization_id=str(pattern["organization_id"]),
            window_start=window.start_tick,
            actor_ids=actor_ids,
            proposition_keys=proposition_keys,
        )
        if pattern["id"] != expected_id:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_id"
            )
        pairs = pattern["pair_witnesses"]
        if type(pairs) is not list:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        expected_pairs = {
            (actor_ids[i], actor_ids[j])
            for i in range(len(actor_ids))
            for j in range(i + 1, len(actor_ids))
        }
        observed_pairs: set[tuple[str, str]] = set()
        for pair in pairs:
            if type(pair) is not dict or frozenset(pair) != _PAIR_KEYS:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_report_schema"
                )
            pair_actors = pair["actor_ids"]
            if (
                type(pair_actors) is not list
                or len(pair_actors) != 2
                or pair_actors[0] >= pair_actors[1]
            ):
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_invalid_pair"
                )
            left, right = str(pair_actors[0]), str(pair_actors[1])
            if left not in actor_ids or right not in actor_ids:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_invalid_actors"
                )
            observed_pairs.add((left, right))
            help_refs = pair["help_refs"]
            position_refs = pair["position_refs"]
            if (
                type(help_refs) is not list
                or len(help_refs) != 2
                or len(set(help_refs)) != 2
            ):
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_invalid_help"
                )
            if type(position_refs) is not list:
                raise OrganizationPoliticsReportCodecError(
                    "organization_politics_report_schema"
                )
            for event_id in help_refs:
                key = (str(event_id), "help")
                if key not in catalog:
                    raise OrganizationPoliticsReportCodecError(
                        "organization_politics_dangling_ref"
                    )
                referenced.add(key)
            for event_id in position_refs:
                key = (str(event_id), "agency")
                if key not in catalog:
                    raise OrganizationPoliticsReportCodecError(
                        "organization_politics_dangling_ref"
                    )
                referenced.add(key)
        if observed_pairs != expected_pairs:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_invalid_pairs"
            )

    if referenced != set(catalog):
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_unused_witness"
        )


def _check_issue_family(kind: str, family: str) -> None:
    if kind == "competing_proposals" and family != "agency":
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_family"
        )
    if kind in {
        "role_competition",
        "resource_dispute",
        "procedural_conflict",
    } and family != "operation":
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_family"
        )
    if kind == "succession_dispute" and family not in {"operation", "death"}:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_invalid_family"
        )


def _parse_report_document(document: Mapping[str, Any]) -> OrganizationPoliticsReport:
    _require_keys(document, _ROOT_KEYS, "organization_politics_report_schema")
    if document["schema_version"] != ORGANIZATION_POLITICS_REPORT_SCHEMA:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    if document["policy_version"] != ORGANIZATION_POLITICS_POLICY_VERSION:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    if document["evidence_basis"] != _EVIDENCE_BASIS:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    windows_raw = document["windows"]
    if type(windows_raw) is not list:
        raise OrganizationPoliticsReportCodecError(
            "organization_politics_report_schema"
        )
    windows: list[OrganizationPoliticsReportWindow] = []
    for row in windows_raw:
        if type(row) is not dict:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_report_schema"
            )
        _require_keys(row, _WINDOW_KEYS, "organization_politics_report_schema")
        coverage = tuple(dict(item) for item in row["coverage"])
        witnesses = tuple(dict(item) for item in row["witnesses"])
        issues = tuple(dict(item) for item in row["issues"])
        patterns = tuple(dict(item) for item in row["patterns"])
        windows.append(
            OrganizationPoliticsReportWindow(
                start_tick=_exact_int(
                    row["start_tick"], "organization_politics_invalid_integer"
                ),
                end_tick=_exact_int(
                    row["end_tick"], "organization_politics_invalid_integer"
                ),
                coverage=coverage,
                witnesses=witnesses,
                issues=issues,
                patterns=patterns,
            )
        )
    return OrganizationPoliticsReport(
        schema_version=str(document["schema_version"]),
        policy_version=str(document["policy_version"]),
        run_id=require_stable_id("run_id", document["run_id"]),
        evidence_basis=str(document["evidence_basis"]),
        ticks_committed=_exact_int(
            document["ticks_committed"], "organization_politics_invalid_integer"
        ),
        uncovered_tail_ticks=_exact_int(
            document["uncovered_tail_ticks"],
            "organization_politics_invalid_integer",
        ),
        windows=tuple(windows),
    )


def _reject_duplicates(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_duplicate_key"
            )
        if key in _FORBIDDEN_KEYS:
            raise OrganizationPoliticsReportCodecError(
                "organization_politics_forbidden_field"
            )
        out[key] = value
    return out


def _require_keys(document: Mapping[str, Any], keys: frozenset[str], code: str) -> None:
    if frozenset(document) != keys:
        raise OrganizationPoliticsReportCodecError(code)


def _exact_int(value: object, code: str) -> int:
    if isinstance(value, bool) or type(value) is not int:
        raise OrganizationPoliticsReportCodecError(code)
    if value < 0:
        raise OrganizationPoliticsReportCodecError(code)
    return value

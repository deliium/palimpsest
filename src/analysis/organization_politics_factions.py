"""Derive faction-like patterns from reciprocal help and issue alignment.

Pure analysis over Task 4 positions and attributed positive Helped receipts.
Does not import experiments. Logging emits DEBUG counts only.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from analysis.organization_politics_issues import (
    ANALYSIS_WORK_BUDGET,
    OrganizationPoliticsClassification,
    PoliticsPositionRow,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "ANALYSIS_WORK_BUDGET",
    "OrganizationPoliticsFactionError",
    "OrganizationPoliticsPatterns",
    "PoliticsAttributedHelp",
    "PoliticsPairWitnessRow",
    "PoliticsPatternRow",
    "derive_organization_politics_patterns",
    "derive_politics_pattern_id",
    "proposition_key_for_position",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "analysis.organization_politics_factions"
)

_HEX: Final[frozenset[str]] = frozenset("0123456789abcdef")

InputCoverageStatus = Literal["complete", "partial"]


class OrganizationPoliticsFactionError(ValueError):
    """Fail-closed faction analysis error; messages are stable codes only."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = require_stable_id("reason_code", reason_code)
        super().__init__(reason_code)


@dataclass
class _WorkBudget:
    remaining: int
    exhausted: bool = False

    def debit(self, amount: int = 1) -> bool:
        if self.exhausted:
            return False
        if amount < 0:
            raise OrganizationPoliticsFactionError(
                "organization_politics_invalid_budget"
            )
        if self.remaining < amount:
            self.remaining = 0
            self.exhausted = True
            return False
        self.remaining -= amount
        return True


def proposition_key_for_position(row: PoliticsPositionRow) -> str:
    """Canonical proposition key for one still-open revision stance."""

    return f"{row.proposal_ref}:{row.proposal_revision}"


def derive_politics_pattern_id(
    *,
    run_id: str,
    organization_id: str,
    window_start: int,
    actor_ids: Sequence[str],
    proposition_keys: Sequence[str],
) -> str:
    """Full lowercase SHA-256 of the canonical pattern identity tuple."""

    payload = json.dumps(
        {
            "run_id": require_stable_id("run_id", run_id),
            "organization_id": require_stable_id("organization_id", organization_id),
            "window_start": require_exact_nonneg_int("window_start", window_start),
            "actor_ids": list(actor_ids),
            "proposition_keys": list(proposition_keys),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PoliticsAttributedHelp:
    """One org-qualified positive Helped receipt inside a covered window."""

    organization_id: str
    window_start: int
    giver_id: str
    recipient_id: str
    event_id: str
    tick: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self,
            "window_start",
            require_exact_nonneg_int("window_start", self.window_start),
        )
        object.__setattr__(
            self, "giver_id", require_stable_id("giver_id", self.giver_id)
        )
        object.__setattr__(
            self,
            "recipient_id",
            require_stable_id("recipient_id", self.recipient_id),
        )
        object.__setattr__(
            self, "event_id", require_stable_id("event_id", self.event_id)
        )
        object.__setattr__(self, "tick", require_exact_nonneg_int("tick", self.tick))
        if self.giver_id == self.recipient_id:
            raise OrganizationPoliticsFactionError("organization_politics_invalid_help")


@dataclass(frozen=True, slots=True)
class PoliticsPairWitnessRow:
    """Canonical reciprocal-help and aligned-position witnesses for one pair."""

    actor_ids: tuple[str, str]
    help_refs: tuple[str, str]
    position_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        left, right = self.actor_ids
        object.__setattr__(
            self,
            "actor_ids",
            (
                require_stable_id("actor_id", left),
                require_stable_id("actor_id", right),
            ),
        )
        if self.actor_ids[0] >= self.actor_ids[1]:
            raise OrganizationPoliticsFactionError("organization_politics_invalid_pair")
        help_refs = tuple(
            require_stable_id("event_id", event_id) for event_id in self.help_refs
        )
        if len(help_refs) != 2 or len(set(help_refs)) != 2:
            raise OrganizationPoliticsFactionError("organization_politics_invalid_help")
        object.__setattr__(self, "help_refs", help_refs)
        object.__setattr__(
            self,
            "position_refs",
            tuple(
                require_stable_id("event_id", event_id)
                for event_id in self.position_refs
            ),
        )


@dataclass(frozen=True, slots=True)
class PoliticsPatternRow:
    """One observed complete-link faction-like pattern inside a window."""

    pattern_id: str
    organization_id: str
    window_start: int
    actor_ids: tuple[str, ...]
    proposition_keys: tuple[str, ...]
    pair_witnesses: tuple[PoliticsPairWitnessRow, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "pattern_id", require_stable_id("pattern_id", self.pattern_id)
        )
        if len(self.pattern_id) != 64 or any(
            char not in _HEX for char in self.pattern_id
        ):
            raise OrganizationPoliticsFactionError("organization_politics_invalid_id")
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self,
            "window_start",
            require_exact_nonneg_int("window_start", self.window_start),
        )
        actors = tuple(
            require_stable_id("actor_id", actor_id) for actor_id in self.actor_ids
        )
        if len(actors) < 2 or actors != tuple(sorted(set(actors))):
            raise OrganizationPoliticsFactionError(
                "organization_politics_invalid_actors"
            )
        object.__setattr__(self, "actor_ids", actors)
        keys = tuple(
            require_stable_id("proposition_key", key) for key in self.proposition_keys
        )
        if keys != tuple(sorted(set(keys))) or not keys:
            raise OrganizationPoliticsFactionError(
                "organization_politics_invalid_propositions"
            )
        object.__setattr__(self, "proposition_keys", keys)
        pairs = tuple(self.pair_witnesses)
        expected = {
            (actors[i], actors[j])
            for i in range(len(actors))
            for j in range(i + 1, len(actors))
        }
        observed = {row.actor_ids for row in pairs}
        if observed != expected:
            raise OrganizationPoliticsFactionError(
                "organization_politics_invalid_pairs"
            )
        object.__setattr__(
            self,
            "pair_witnesses",
            tuple(sorted(pairs, key=lambda row: row.actor_ids)),
        )


@dataclass(frozen=True, slots=True)
class OrganizationPoliticsPatterns:
    """Sorted patterns plus closed alliance/alignment exclusion counters."""

    patterns: tuple[PoliticsPatternRow, ...] = ()
    alliance_only_excluded: int = 0
    alignment_only_excluded: int = 0
    input_status: InputCoverageStatus = "complete"
    report_error: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "alliance_only_excluded",
            require_exact_nonneg_int(
                "alliance_only_excluded", self.alliance_only_excluded
            ),
        )
        object.__setattr__(
            self,
            "alignment_only_excluded",
            require_exact_nonneg_int(
                "alignment_only_excluded", self.alignment_only_excluded
            ),
        )
        if self.input_status not in {"complete", "partial"}:
            raise OrganizationPoliticsFactionError(
                "organization_politics_invalid_status"
            )
        if self.report_error is not None:
            object.__setattr__(
                self,
                "report_error",
                require_stable_id("report_error", self.report_error),
            )
        object.__setattr__(self, "patterns", tuple(self.patterns))


@dataclass(frozen=True, slots=True)
class _AllianceEdge:
    help_refs: tuple[str, str]


@dataclass(frozen=True, slots=True)
class _AlignmentEdge:
    proposition_keys: frozenset[str]
    position_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _QualifiedEdge:
    proposition_keys: frozenset[str]
    help_refs: tuple[str, str]
    position_refs: tuple[str, ...]


def derive_organization_politics_patterns(
    *,
    run_id: str,
    positions: Sequence[PoliticsPositionRow] = (),
    help_rows: Sequence[PoliticsAttributedHelp] = (),
    classification: OrganizationPoliticsClassification | None = None,
    work_budget: int = ANALYSIS_WORK_BUDGET,
) -> OrganizationPoliticsPatterns:
    """Derive complete-link patterns requiring both alliance and alignment lanes.

    ``help_rows`` must already be organization-qualified positive Helped
    receipts; agency declarations are never reused as help. When
    ``classification`` carries ``report_error``, no patterns are emitted.
    """

    stable_run = require_stable_id("run_id", run_id)
    if classification is not None and classification.report_error is not None:
        return OrganizationPoliticsPatterns(
            report_error=classification.report_error,
            input_status="partial",
        )

    resolved_positions = (
        tuple(classification.positions)
        if classification is not None and not positions
        else tuple(positions)
    )
    resolved_help = tuple(help_rows)
    input_status: InputCoverageStatus = (
        "partial"
        if classification is not None and classification.coverage
        else "complete"
    )

    budget = _WorkBudget(remaining=require_exact_nonneg_int("work_budget", work_budget))
    patterns: list[PoliticsPatternRow] = []
    alliance_only = 0
    alignment_only = 0

    partitions: set[tuple[str, int]] = set()
    for position_row in resolved_positions:
        partitions.add((position_row.organization_id, position_row.window_start))
    for help_row in resolved_help:
        partitions.add((help_row.organization_id, help_row.window_start))

    for organization_id, window_start in sorted(partitions):
        if budget.exhausted:
            break
        org_positions = [
            row
            for row in resolved_positions
            if row.organization_id == organization_id
            and row.window_start == window_start
            and row.stance in {"support", "oppose"}
        ]
        org_help = [
            row
            for row in resolved_help
            if row.organization_id == organization_id
            and row.window_start == window_start
        ]
        alliance = _alliance_edges(org_help)
        alignment = _alignment_edges(org_positions)
        qualified: dict[tuple[str, str], _QualifiedEdge] = {}
        for pair, alliance_edge in alliance.items():
            if not budget.debit():
                break
            alignment_edge = alignment.get(pair)
            if alignment_edge is None:
                alliance_only += 1
                continue
            qualified[pair] = _QualifiedEdge(
                proposition_keys=alignment_edge.proposition_keys,
                help_refs=alliance_edge.help_refs,
                position_refs=alignment_edge.position_refs,
            )
        for pair in alignment:
            if pair in alliance:
                continue
            if not budget.debit():
                break
            alignment_only += 1

        if budget.exhausted:
            break
        window_patterns = _complete_link_patterns(
            run_id=stable_run,
            organization_id=organization_id,
            window_start=window_start,
            edges=qualified,
            budget=budget,
        )
        patterns.extend(window_patterns)

    if budget.exhausted:
        _LOG.debug(
            "organization_politics_patterns_budget_exhausted partitions=%s",
            len(partitions),
        )
        return OrganizationPoliticsPatterns(
            report_error="analysis_work_limit",
            input_status="partial",
        )

    patterns.sort(
        key=lambda row: (
            row.window_start,
            row.organization_id,
            row.actor_ids,
            row.proposition_keys,
            row.pattern_id,
        )
    )
    _LOG.debug(
        "organization_politics_patterns patterns=%s alliance_only=%s "
        "alignment_only=%s status=%s",
        len(patterns),
        alliance_only,
        alignment_only,
        input_status,
    )
    return OrganizationPoliticsPatterns(
        patterns=tuple(patterns),
        alliance_only_excluded=alliance_only,
        alignment_only_excluded=alignment_only,
        input_status=input_status,
    )


def _alliance_edges(
    help_rows: Sequence[PoliticsAttributedHelp],
) -> dict[tuple[str, str], _AllianceEdge]:
    by_pair: dict[tuple[str, str], list[PoliticsAttributedHelp]] = defaultdict(list)
    for row in help_rows:
        actor_left, actor_right = sorted((row.giver_id, row.recipient_id))
        if actor_left == actor_right:
            continue
        by_pair[(actor_left, actor_right)].append(row)

    edges: dict[tuple[str, str], _AllianceEdge] = {}
    for pair, rows in by_pair.items():
        rows_sorted = sorted(rows, key=lambda item: (item.tick, item.event_id))
        forward_present = any(
            item.giver_id == pair[0] and item.recipient_id == pair[1]
            for item in rows_sorted
        )
        reverse_present = any(
            item.giver_id == pair[1] and item.recipient_id == pair[0]
            for item in rows_sorted
        )
        if not forward_present or not reverse_present:
            continue
        canonical: tuple[PoliticsAttributedHelp, PoliticsAttributedHelp] | None = None
        for index, first in enumerate(rows_sorted):
            for second in rows_sorted[index + 1 :]:
                if first.tick == second.tick:
                    continue
                first_dir = (first.giver_id, first.recipient_id)
                second_dir = (second.giver_id, second.recipient_id)
                if first_dir == second_dir:
                    continue
                if {first_dir, second_dir} != {
                    (pair[0], pair[1]),
                    (pair[1], pair[0]),
                }:
                    continue
                canonical = (first, second)
                break
            if canonical is not None:
                break
        if canonical is None:
            continue
        first_help, second_help = canonical
        edges[pair] = _AllianceEdge(
            help_refs=(first_help.event_id, second_help.event_id)
        )
    return edges


def _alignment_edges(
    positions: Sequence[PoliticsPositionRow],
) -> dict[tuple[str, str], _AlignmentEdge]:
    by_actor: dict[str, dict[str, PoliticsPositionRow]] = defaultdict(dict)
    for row in positions:
        if row.stance not in {"support", "oppose"}:
            continue
        key = proposition_key_for_position(row)
        by_actor[row.actor_id][key] = row

    actors = sorted(by_actor)
    edges: dict[tuple[str, str], _AlignmentEdge] = {}
    for left_i, left_actor in enumerate(actors):
        for right_actor in actors[left_i + 1 :]:
            left_map = by_actor[left_actor]
            right_map = by_actor[right_actor]
            shared = sorted(set(left_map) & set(right_map))
            aligned: list[str] = []
            mismatch = False
            refs: list[str] = []
            for key in shared:
                left_row = left_map[key]
                right_row = right_map[key]
                if left_row.stance == right_row.stance:
                    aligned.append(key)
                    refs.extend((left_row.event_id, right_row.event_id))
                else:
                    mismatch = True
                    break
            if mismatch or not aligned:
                continue
            edges[(left_actor, right_actor)] = _AlignmentEdge(
                proposition_keys=frozenset(aligned),
                position_refs=tuple(sorted(set(refs))),
            )
    return edges


def _complete_link_patterns(
    *,
    run_id: str,
    organization_id: str,
    window_start: int,
    edges: Mapping[tuple[str, str], _QualifiedEdge],
    budget: _WorkBudget,
) -> list[PoliticsPatternRow]:
    if not edges:
        return []
    vertices: set[str] = set()
    for left, right in edges:
        vertices.add(left)
        vertices.add(right)
    ordered = sorted(vertices)

    def edge_between(left: str, right: str) -> _QualifiedEdge | None:
        if left == right:
            return None
        key = (left, right) if left < right else (right, left)
        return edges.get(key)

    retained: list[tuple[frozenset[str], frozenset[str]]] = []
    for seed in ordered:
        if not budget.debit():
            return []
        candidate = [seed]
        intersection: frozenset[str] | None = None
        for other in ordered:
            if other == seed:
                continue
            if not budget.debit():
                return []
            if any(edge_between(other, member) is None for member in candidate):
                continue
            if len(candidate) == 1:
                seed_edge = edge_between(seed, other)
                if seed_edge is None:
                    continue
                new_intersection = frozenset(seed_edge.proposition_keys)
            else:
                assert intersection is not None
                new_intersection = intersection
                for member in candidate:
                    link = edge_between(other, member)
                    if link is None:
                        new_intersection = frozenset()
                        break
                    new_intersection &= link.proposition_keys
                    if not new_intersection:
                        break
            if not new_intersection:
                continue
            candidate.append(other)
            intersection = new_intersection
        if len(candidate) < 2 or intersection is None or not intersection:
            continue
        retained.append((frozenset(candidate), frozenset(intersection)))

    unique: dict[frozenset[str], frozenset[str]] = {}
    for members, keys in retained:
        existing = unique.get(members)
        if existing is None:
            unique[members] = keys
        else:
            unique[members] = existing & keys

    kept: list[tuple[frozenset[str], frozenset[str]]] = []
    for members, keys in sorted(
        unique.items(), key=lambda item: (-len(item[0]), sorted(item[0]))
    ):
        if any(members < other for other, _ in kept):
            continue
        kept.append((members, keys))

    rows: list[PoliticsPatternRow] = []
    for members, keys in kept:
        actors = tuple(sorted(members))
        proposition_keys = tuple(sorted(keys))
        pair_rows: list[PoliticsPairWitnessRow] = []
        for i, left in enumerate(actors):
            for right in actors[i + 1 :]:
                link = edge_between(left, right)
                if link is None:
                    raise OrganizationPoliticsFactionError(
                        "organization_politics_invalid_pairs"
                    )
                pair_rows.append(
                    PoliticsPairWitnessRow(
                        actor_ids=(left, right),
                        help_refs=link.help_refs,
                        position_refs=link.position_refs,
                    )
                )
        pattern_id = derive_politics_pattern_id(
            run_id=run_id,
            organization_id=organization_id,
            window_start=window_start,
            actor_ids=actors,
            proposition_keys=proposition_keys,
        )
        rows.append(
            PoliticsPatternRow(
                pattern_id=pattern_id,
                organization_id=organization_id,
                window_start=window_start,
                actor_ids=actors,
                proposition_keys=proposition_keys,
                pair_witnesses=tuple(pair_rows),
            )
        )
    return rows

"""Evidence-qualified institutional dependency graphs and cascade projection.

Pure analysis over sealed ``InstitutionNetworkEvidence``. No experiments or
runner imports. Logging is intentionally absent.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from analysis.institution_networks_evidence import (
    MAX_INSTITUTION_NETWORK_NODES,
    MAX_INSTITUTION_NETWORK_PROVIDER_SLOT_INCIDENCES,
    InstitutionCoverageStatus,
    InstitutionLane,
    InstitutionLaneCoverage,
    InstitutionLossBasis,
    InstitutionNetworkEvidence,
    InstitutionNetworkEvidenceError,
    InstitutionRequirementSupport,
    InstitutionRequirementWitness,
    InstitutionSourceCoverageReason,
    InstitutionUse,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "INSTITUTION_NETWORK_BASELINE_WINDOWS",
    "INSTITUTION_NETWORK_POLICY_ID",
    "INSTITUTION_NETWORK_WINDOW_TICKS",
    "InstitutionCascade",
    "InstitutionCascadeMode",
    "InstitutionCascadeWave",
    "InstitutionDependenceSummary",
    "InstitutionEdgeSupport",
    "InstitutionNetworkBaseline",
    "InstitutionNetworkEdge",
    "InstitutionNetworkNode",
    "InstitutionProviderEligibility",
    "InstitutionSlotQualification",
    "InstitutionSlotState",
    "InstitutionSystemicStatus",
    "build_institution_network",
    "simulate_institution_cascade",
    "summarize_institution_dependence",
]

INSTITUTION_NETWORK_POLICY_ID: Final[str] = "institution-networks.v1"
INSTITUTION_NETWORK_WINDOW_TICKS: Final[int] = 32
INSTITUTION_NETWORK_BASELINE_WINDOWS: Final[int] = 2


class InstitutionSlotQualification(StrEnum):
    """How a demand slot is classified in a frozen baseline."""

    USED = "used"
    REQUIRED = "required"
    CONTROLLED_REQUIRED = "controlled_required"


class InstitutionEdgeSupport(StrEnum):
    """Edge evidence class retained for inspection."""

    HISTORICAL = "historical"
    LATEST_WINDOW = "latest_window"
    SELF_FALLBACK = "self_fallback"


class InstitutionProviderEligibility(StrEnum):
    """Whether observed providers form a closed alternative set."""

    CLOSED = "closed"
    OPEN = "open"
    UNKNOWN = "unknown"


class InstitutionCascadeMode(StrEnum):
    """Cascade evaluation mode labels for composition wrapping."""

    HYPOTHETICAL = "hypothetical"
    OBSERVED = "observed"


class InstitutionSystemicStatus(StrEnum):
    """Explicit systemic evaluation status; never a silent false."""

    TRUE = "true"
    FALSE = "false"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class InstitutionNetworkNode:
    """One organization endpoint present in the baseline."""

    node_id: str


@dataclass(frozen=True, slots=True)
class InstitutionSlotState:
    """One consumer demand slot with qualification and provider coverage."""

    consumer_id: str
    lane: InstitutionLane
    requirement_key: str
    qualification: InstitutionSlotQualification
    provider_ids: tuple[str, ...]
    self_provider: bool
    alternatives: InstitutionProviderEligibility
    source_requirement_keys: tuple[str, ...]
    lane_coverage: InstitutionCoverageStatus


@dataclass(frozen=True, slots=True)
class InstitutionNetworkEdge:
    """One provider → consumer incidence for an exact requirement slot."""

    provider_id: str
    consumer_id: str
    lane: InstitutionLane
    requirement_key: str
    support: InstitutionEdgeSupport
    use_keys: tuple[str, ...]
    first_tick: int
    last_tick: int
    use_count: int
    eligible: bool


@dataclass(frozen=True, slots=True)
class InstitutionNetworkBaseline:
    """Frozen two-window institutional dependency baseline."""

    run_id: str
    config_fingerprint: str
    policy_id: str
    baseline_end: int
    window_start: int
    nodes: tuple[InstitutionNetworkNode, ...]
    slots: tuple[InstitutionSlotState, ...]
    edges: tuple[InstitutionNetworkEdge, ...]
    lane_coverage: tuple[InstitutionLaneCoverage, ...]
    study_slot_inventory: tuple[str, ...] = ()
    bundle_bindings: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = ()


@dataclass(frozen=True, slots=True)
class InstitutionCascadeWave:
    """One impact wave in a cascade evaluation."""

    wave_index: int
    impacted_node_ids: tuple[str, ...]
    exhausted_slot_keys: tuple[str, ...]
    unresolved_slot_keys: tuple[str, ...]
    withdrawn_output_keys: tuple[str, ...]
    study_workflow_assumption: bool


@dataclass(frozen=True, slots=True)
class InstitutionCascade:
    """Bounded provider-loss projection over a frozen baseline."""

    baseline_end: int
    mode: InstitutionCascadeMode
    seed_ids: tuple[str, ...]
    waves: tuple[InstitutionCascadeWave, ...]
    max_wave: int
    unresolved_exposure_count: int


@dataclass(frozen=True, slots=True)
class InstitutionDependenceSummary:
    """Structural exposure and conditional projected-loss summary."""

    provider_id: str
    direct_consumer_count: int
    indirect_reachable_count: int
    observed_network_exposure: int
    systemic_exposure: InstitutionSystemicStatus
    systemic_projected_loss: InstitutionSystemicStatus
    wave_1_count: int
    later_wave_count: int
    max_wave: int
    unresolved_exposure_count: int
    covered_slot_denominator: int
    covered_node_denominator: int


def build_institution_network(
    evidence: InstitutionNetworkEvidence,
    *,
    baseline_end: int,
    study_slot_inventory: Sequence[str] = (),
    bundle_bindings: Sequence[tuple[str, Sequence[str], Sequence[str]]] = (),
) -> InstitutionNetworkBaseline:
    """Fold sealed evidence into one frozen two-window baseline."""

    if type(evidence) is not InstitutionNetworkEvidence:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    end = require_exact_nonneg_int("baseline_end", baseline_end)
    if end % INSTITUTION_NETWORK_WINDOW_TICKS != 0:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_integer")
    if end < INSTITUTION_NETWORK_WINDOW_TICKS * INSTITUTION_NETWORK_BASELINE_WINDOWS:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_integer")
    if evidence.finalized_high_water_tick < end - 1:
        raise InstitutionNetworkEvidenceError("institution_networks_clock_mismatch")

    window_start = end - (
        INSTITUTION_NETWORK_WINDOW_TICKS * INSTITUTION_NETWORK_BASELINE_WINDOWS
    )
    latest_start = end - INSTITUTION_NETWORK_WINDOW_TICKS
    inventory = tuple(
        sorted({require_stable_id("slot", item) for item in study_slot_inventory})
    )
    bindings = tuple(
        (
            require_stable_id("node_id", node_id),
            tuple(sorted({require_stable_id("slot", s) for s in indispensable})),
            tuple(sorted({require_stable_id("out", s) for s in outgoing})),
        )
        for node_id, indispensable, outgoing in bundle_bindings
    )

    uses = [
        use
        for use in evidence.uses
        if use.last_source_tick < end and use.last_source_tick >= window_start
    ]
    requirements = [
        row
        for row in evidence.requirements
        if row.source_tick < end and row.source_tick >= window_start
    ]
    losses = [row for row in evidence.losses if row.tick < end]

    lost_before_end = {
        row.node_id
        for row in losses
        if row.basis
        in {
            InstitutionLossBasis.LAST_EXECUTOR_DEATH,
            InstitutionLossBasis.ORGANIZATION_WIDE_EXECUTOR_LOSS,
        }
        and row.tick < end
    }

    coverage_by_lane = {row.lane: row for row in evidence.lane_coverage}
    slot_map: dict[tuple[str, InstitutionLane, str], _SlotAcc] = {}
    for use in uses:
        key = (use.consumer_id, use.lane, use.requirement_key)
        acc = slot_map.setdefault(
            key,
            _SlotAcc(
                consumer_id=use.consumer_id,
                lane=use.lane,
                requirement_key=use.requirement_key,
            ),
        )
        acc.uses.append(use)

    for row in requirements:
        key = (row.consumer_id, row.lane, row.requirement_key)
        existing = slot_map.get(key)
        if existing is None:
            continue
        existing.requirements.append(row)

    slots: list[InstitutionSlotState] = []
    edges: list[InstitutionNetworkEdge] = []
    nodes: set[str] = set()

    for key, acc in sorted(
        slot_map.items(),
        key=lambda item: (item[0][0], item[0][1].value, item[0][2]),
    ):
        consumer_id, lane, requirement_key = key
        nodes.add(consumer_id)
        lane_cov = coverage_by_lane[lane]
        qualification = InstitutionSlotQualification.USED
        requirement_keys: list[str] = []
        if acc.requirements:
            supports = {row.support for row in acc.requirements}
            requirement_keys = sorted({row.witness_key for row in acc.requirements})
            if InstitutionRequirementSupport.OBSERVED_MISSING_INPUT in supports:
                qualification = InstitutionSlotQualification.REQUIRED
            elif InstitutionRequirementSupport.CONTROLLED_WITHHOLDING in supports:
                qualification = InstitutionSlotQualification.CONTROLLED_REQUIRED

        providers_latest: dict[str, list[InstitutionUse]] = defaultdict(list)
        providers_historical: dict[str, list[InstitutionUse]] = defaultdict(list)
        self_provider = False
        for use in acc.uses:
            nodes.add(use.provider_id)
            if use.provider_id == consumer_id:
                self_provider = True
                continue
            if use.last_source_tick >= latest_start:
                providers_latest[use.provider_id].append(use)
            else:
                providers_historical[use.provider_id].append(use)

        eligible_providers: list[str] = []
        for provider_id, provider_uses in sorted(providers_latest.items()):
            if provider_id in lost_before_end:
                continue
            eligible_providers.append(provider_id)
            edges.append(
                _edge_from_uses(
                    provider_id=provider_id,
                    consumer_id=consumer_id,
                    lane=lane,
                    requirement_key=requirement_key,
                    uses=provider_uses,
                    support=InstitutionEdgeSupport.LATEST_WINDOW,
                    eligible=True,
                )
            )
        for provider_id, provider_uses in sorted(providers_historical.items()):
            if provider_id in providers_latest and provider_id not in lost_before_end:
                continue
            edges.append(
                _edge_from_uses(
                    provider_id=provider_id,
                    consumer_id=consumer_id,
                    lane=lane,
                    requirement_key=requirement_key,
                    uses=provider_uses,
                    support=InstitutionEdgeSupport.HISTORICAL,
                    eligible=False,
                )
            )
        if self_provider:
            self_uses = [use for use in acc.uses if use.provider_id == consumer_id]
            edges.append(
                _edge_from_uses(
                    provider_id=consumer_id,
                    consumer_id=consumer_id,
                    lane=lane,
                    requirement_key=requirement_key,
                    uses=self_uses,
                    support=InstitutionEdgeSupport.SELF_FALLBACK,
                    eligible=consumer_id not in lost_before_end,
                )
            )

        alternatives = _alternatives(
            lane_cov=lane_cov,
            inventory=inventory,
            requirement_key=requirement_key,
            observed_providers=tuple(eligible_providers),
        )
        slots.append(
            InstitutionSlotState(
                consumer_id=consumer_id,
                lane=lane,
                requirement_key=requirement_key,
                qualification=qualification,
                provider_ids=tuple(eligible_providers),
                self_provider=self_provider and consumer_id not in lost_before_end,
                alternatives=alternatives,
                source_requirement_keys=tuple(requirement_keys),
                lane_coverage=lane_cov.status,
            )
        )

    if len(nodes) > MAX_INSTITUTION_NETWORK_NODES:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")
    incidence = sum(
        1 for edge in edges if edge.eligible and edge.provider_id != edge.consumer_id
    )
    if incidence > MAX_INSTITUTION_NETWORK_PROVIDER_SLOT_INCIDENCES:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    ordered_edges = tuple(
        sorted(
            edges,
            key=lambda edge: (
                edge.provider_id,
                edge.consumer_id,
                edge.lane.value,
                edge.requirement_key,
                edge.support.value,
            ),
        )
    )
    return InstitutionNetworkBaseline(
        run_id=evidence.run_id,
        config_fingerprint=evidence.config_fingerprint,
        policy_id=INSTITUTION_NETWORK_POLICY_ID,
        baseline_end=end,
        window_start=window_start,
        nodes=tuple(
            InstitutionNetworkNode(node_id=node_id) for node_id in sorted(nodes)
        ),
        slots=tuple(slots),
        edges=ordered_edges,
        lane_coverage=evidence.lane_coverage,
        study_slot_inventory=inventory,
        bundle_bindings=bindings,
    )


@dataclass
class _SlotAcc:
    consumer_id: str
    lane: InstitutionLane
    requirement_key: str
    uses: list[InstitutionUse]
    requirements: list[InstitutionRequirementWitness]

    def __init__(
        self,
        *,
        consumer_id: str,
        lane: InstitutionLane,
        requirement_key: str,
    ) -> None:
        self.consumer_id = consumer_id
        self.lane = lane
        self.requirement_key = requirement_key
        self.uses = []
        self.requirements = []


def _edge_from_uses(
    *,
    provider_id: str,
    consumer_id: str,
    lane: InstitutionLane,
    requirement_key: str,
    uses: Sequence[InstitutionUse],
    support: InstitutionEdgeSupport,
    eligible: bool,
) -> InstitutionNetworkEdge:
    ticks = [use.last_source_tick for use in uses]
    return InstitutionNetworkEdge(
        provider_id=provider_id,
        consumer_id=consumer_id,
        lane=lane,
        requirement_key=requirement_key,
        support=support,
        use_keys=tuple(sorted({use.use_key for use in uses})),
        first_tick=min(ticks),
        last_tick=max(ticks),
        use_count=len(uses),
        eligible=eligible,
    )


def _alternatives(
    *,
    lane_cov: InstitutionLaneCoverage,
    inventory: Sequence[str],
    requirement_key: str,
    observed_providers: Sequence[str],
) -> InstitutionProviderEligibility:
    if lane_cov.status is not InstitutionCoverageStatus.COMPLETE:
        return InstitutionProviderEligibility.OPEN
    if any(
        reason
        in {
            InstitutionSourceCoverageReason.AMBIGUOUS_ATTRIBUTION,
            InstitutionSourceCoverageReason.MISSING_SOURCE,
            InstitutionSourceCoverageReason.HISTORY_TRUNCATED,
            InstitutionSourceCoverageReason.BUDGET,
            InstitutionSourceCoverageReason.CAPTURE_FAILURE,
        }
        for reason in lane_cov.reasons
    ):
        return InstitutionProviderEligibility.OPEN
    if requirement_key not in inventory:
        return InstitutionProviderEligibility.UNKNOWN
    if not observed_providers:
        return InstitutionProviderEligibility.UNKNOWN
    return InstitutionProviderEligibility.CLOSED


def simulate_institution_cascade(
    baseline: InstitutionNetworkBaseline,
    *,
    seed_ids: Sequence[str],
    mode: InstitutionCascadeMode = InstitutionCascadeMode.HYPOTHETICAL,
) -> InstitutionCascade:
    """Propagate bounded provider loss over one frozen baseline."""

    if type(baseline) is not InstitutionNetworkBaseline:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    if type(mode) is not InstitutionCascadeMode:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
    if not seed_ids:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_seed")
    if len(tuple(seed_ids)) != len({str(item) for item in seed_ids}):
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_seed")
    seeds = tuple(sorted({require_stable_id("seed_id", item) for item in seed_ids}))
    node_ids = {node.node_id for node in baseline.nodes}
    if any(seed not in node_ids for seed in seeds):
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_seed")

    slot_by_key = {
        (slot.consumer_id, slot.lane, slot.requirement_key): slot
        for slot in baseline.slots
    }
    providers_by_slot: dict[tuple[str, InstitutionLane, str], set[str]] = {
        key: set(slot.provider_ids) for key, slot in slot_by_key.items()
    }
    for slot in baseline.slots:
        if slot.self_provider:
            providers_by_slot[(slot.consumer_id, slot.lane, slot.requirement_key)].add(
                slot.consumer_id
            )

    # Bundle bindings: outputs withdraw only when every indispensable slot is exhausted.
    bundles = tuple(
        (node_id, frozenset(indispensable), tuple(outgoing))
        for node_id, indispensable, outgoing in baseline.bundle_bindings
    )
    exhausted_requirement_keys: dict[str, set[str]] = defaultdict(set)

    withdrawn_supply: set[tuple[str, str]] = set()
    # (provider_id, requirement_key) withdrawn incidences
    pending_withdrawals: set[tuple[str, str]] = set()
    for seed in seeds:
        for slot in baseline.slots:
            if seed in slot.provider_ids or (
                slot.self_provider and seed == slot.consumer_id
            ):
                pending_withdrawals.add((seed, slot.requirement_key))

    impacted: dict[str, int] = {seed: 0 for seed in seeds}
    processed_slots: set[tuple[str, InstitutionLane, str]] = set()
    fired_bundles: set[tuple[str, frozenset[str]]] = set()
    waves: list[InstitutionCascadeWave] = [
        InstitutionCascadeWave(
            wave_index=0,
            impacted_node_ids=seeds,
            exhausted_slot_keys=(),
            unresolved_slot_keys=(),
            withdrawn_output_keys=tuple(
                sorted({f"{provider}:{slot}" for provider, slot in pending_withdrawals})
            ),
            study_workflow_assumption=False,
        )
    ]

    unresolved = 0
    wave_index = 0
    while pending_withdrawals:
        wave_index += 1
        current = pending_withdrawals
        pending_withdrawals = set()
        for item in current:
            withdrawn_supply.add(item)

        exhausted: list[str] = []
        unresolved_keys: list[str] = []
        newly_impacted: list[str] = []
        withdrawn_outputs: list[str] = []
        used_assumption = False

        for key, slot in slot_by_key.items():
            if key in processed_slots:
                continue
            if slot.qualification not in {
                InstitutionSlotQualification.REQUIRED,
                InstitutionSlotQualification.CONTROLLED_REQUIRED,
            }:
                continue
            providers = set(providers_by_slot.get(key, ()))
            if not providers:
                continue
            remaining = {
                provider
                for provider in providers
                if (provider, slot.requirement_key) not in withdrawn_supply
            }
            if remaining:
                continue
            slot_token = f"{slot.consumer_id}:{slot.lane.value}:{slot.requirement_key}"
            if slot.alternatives is not InstitutionProviderEligibility.CLOSED:
                unresolved += 1
                unresolved_keys.append(slot_token)
                processed_slots.add(key)
                continue
            exhausted.append(slot_token)
            processed_slots.add(key)
            exhausted_requirement_keys[slot.consumer_id].add(slot.requirement_key)
            if slot.consumer_id not in impacted:
                impacted[slot.consumer_id] = wave_index
                newly_impacted.append(slot.consumer_id)

        for node_id, indispensable, outgoing in bundles:
            bundle_key = (node_id, indispensable)
            if bundle_key in fired_bundles:
                continue
            held = exhausted_requirement_keys.get(node_id, set())
            if not indispensable.issubset(held):
                continue
            fired_bundles.add(bundle_key)
            for output in outgoing:
                used_assumption = True
                withdrawn_outputs.append(f"{node_id}:{output}")
                pending_withdrawals.add((node_id, output))

        if not exhausted and not unresolved_keys and not newly_impacted:
            break
        waves.append(
            InstitutionCascadeWave(
                wave_index=wave_index,
                impacted_node_ids=tuple(sorted(newly_impacted)),
                exhausted_slot_keys=tuple(sorted(exhausted)),
                unresolved_slot_keys=tuple(sorted(unresolved_keys)),
                withdrawn_output_keys=tuple(sorted(set(withdrawn_outputs))),
                study_workflow_assumption=used_assumption,
            )
        )
        if not pending_withdrawals:
            break

    return InstitutionCascade(
        baseline_end=baseline.baseline_end,
        mode=mode,
        seed_ids=seeds,
        waves=tuple(waves),
        max_wave=max((wave.wave_index for wave in waves), default=0),
        unresolved_exposure_count=unresolved,
    )


def summarize_institution_dependence(
    baseline: InstitutionNetworkBaseline,
) -> tuple[InstitutionDependenceSummary, ...]:
    """Summarize structural exposure and projected loss per eligible provider."""

    latest_edges = [
        edge
        for edge in baseline.edges
        if edge.support is InstitutionEdgeSupport.LATEST_WINDOW and edge.eligible
    ]
    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in latest_edges:
        adjacency[edge.provider_id].add(edge.consumer_id)

    providers = sorted({edge.provider_id for edge in latest_edges})
    required_slots = [
        slot
        for slot in baseline.slots
        if slot.qualification
        in {
            InstitutionSlotQualification.REQUIRED,
            InstitutionSlotQualification.CONTROLLED_REQUIRED,
        }
    ]
    summaries: list[InstitutionDependenceSummary] = []
    for provider_id in providers:
        direct = sorted(adjacency.get(provider_id, ()))
        indirect = _reachable_excluding_direct(adjacency, provider_id, set(direct))
        exposure = len(direct) + len(indirect)
        systemic_exposure = (
            InstitutionSystemicStatus.TRUE
            if exposure >= 2 and indirect
            else InstitutionSystemicStatus.FALSE
        )
        cascade = simulate_institution_cascade(baseline, seed_ids=(provider_id,))
        wave_1 = 0
        later = 0
        for wave in cascade.waves:
            if wave.wave_index == 1:
                wave_1 = len(wave.impacted_node_ids)
            elif wave.wave_index > 1:
                later += len(wave.impacted_node_ids)
        if any(
            slot.alternatives is InstitutionProviderEligibility.UNKNOWN
            for slot in required_slots
            if provider_id in slot.provider_ids
        ):
            projected = InstitutionSystemicStatus.UNKNOWN
        elif any(
            slot.lane_coverage is not InstitutionCoverageStatus.COMPLETE
            for slot in required_slots
            if provider_id in slot.provider_ids
        ):
            projected = InstitutionSystemicStatus.UNAVAILABLE
        elif cascade.max_wave >= 2 and (wave_1 + later) >= 2:
            projected = InstitutionSystemicStatus.TRUE
        else:
            projected = InstitutionSystemicStatus.FALSE
        summaries.append(
            InstitutionDependenceSummary(
                provider_id=provider_id,
                direct_consumer_count=len(direct),
                indirect_reachable_count=len(indirect),
                observed_network_exposure=exposure,
                systemic_exposure=systemic_exposure,
                systemic_projected_loss=projected,
                wave_1_count=wave_1,
                later_wave_count=later,
                max_wave=cascade.max_wave,
                unresolved_exposure_count=cascade.unresolved_exposure_count,
                covered_slot_denominator=len(required_slots),
                covered_node_denominator=len(baseline.nodes),
            )
        )
    return tuple(summaries)


def _reachable_excluding_direct(
    adjacency: Mapping[str, set[str]],
    seed: str,
    direct: set[str],
) -> tuple[str, ...]:
    seen: set[str] = {seed, *direct}
    queue: deque[str] = deque(direct)
    indirect: set[str] = set()
    while queue:
        node = queue.popleft()
        for nxt in adjacency.get(node, ()):
            if nxt in seen:
                continue
            seen.add(nxt)
            indirect.add(nxt)
            queue.append(nxt)
    return tuple(sorted(indirect))

"""Public replay and recovery orchestration for durable simulation runs.

Loads manifests/checkpoints/events, validates versions and hash-chain
continuity, and restores a ``WorldEngine`` at a target tick. Continuation is
allowed only at the durable head.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from simulation.clock import Tick
from simulation.engine import EventPrefixError, WorldEngine
from simulation.hierarchical_scheduler import (
    SchedulerTickDecision,
    validate_scheduler_tick_decision,
)
from simulation.journal import (
    PersistenceSerializationError,
    StreamedTickCommitVerifier,
    verify_commit_chain,
)
from simulation.lifecycle import EngineDiagnosticCode
from simulation.models import DERIVATION_VERSION, RunId
from simulation.observer_facts import ObjectiveScene, scene_from_facts
from simulation.observer_research_modes import (
    MAX_RESEARCH_RECEIPTS,
    ResearchBudgetExceeded,
    ResearchModeProjection,
    ResearchModeSelection,
)
from simulation.observer_v4_facts import (
    ObserverV4Facts,
    ObserverV4ReplayProof,
    ObserverV4ReplaySelection,
)
from simulation.persistence import (
    ACCEPTED_EVENT_SCHEMA_VERSIONS,
    ACCEPTED_PERSISTENCE_CODEC_VERSIONS,
    ACCEPTED_PROJECTOR_VERSIONS,
    EVENT_SCHEMA_VERSION,
    PERSISTENCE_CODEC_VERSION,
    PROJECTOR_VERSION,
    CommitHash,
    DurableHead,
    ReplayCommitPage,
    ReplayEventPage,
    ReplayFallbackPolicy,
    ReplayMode,
    ReplayRequest,
    ReplayResult,
    ReplayStatus,
    RunManifest,
    SimulationRunRepository,
    SnapshotId,
    SnapshotRepository,
    TickCommit,
    TickJournalRepository,
    VerifiedReplayBatch,
    WorldEvent,
    WorldSnapshot,
    resolve_durable_head,
    schema_projector_compatible,
)
from simulation.service import PersistentSimulationService

if TYPE_CHECKING:
    from simulation.new_agent_initialization import NewAgentInitializationSpec
    from simulation.runner_models import (
        KinshipSpec,
        PopulationLifecycleSpec,
        SimulationRunnerConfig,
    )

_LOGGER = logging.getLogger("simulation.replay")

__all__ = [
    "FoldedObjectiveHistory",
    "ObserverHistoryError",
    "ObserverReplayContext",
    "ReplayOutcome",
    "ReplayService",
    "replay_detached_suffix",
    "scene_at_tick",
    "scene_through_event",
]

_DEFAULT_PAGE_SIZE = 100
_MAX_PAGE_SIZE = 1000


def replay_detached_suffix(
    snapshot: WorldSnapshot,
    events: Sequence[WorldEvent],
    *,
    production_catalog: object | None = None,
    environmental_dynamics: object | None = None,
) -> object:
    """Fold one detached suffix onto a snapshot for research verification.

    This is the public read-side bridge used by V4-65 evidence checks. It does
    not write history, run cognition, or accept an agent command.
    """
    from simulation.bootstrap import _bootstrap_from_snapshot
    from world._replay import project_events
    from world._state import WorldState

    if type(snapshot) is not WorldSnapshot:
        raise TypeError("snapshot must be WorldSnapshot")
    if isinstance(events, (str, bytes)) or not isinstance(events, Sequence):
        raise TypeError("events must be an ordered sequence")
    bootstrap = _bootstrap_from_snapshot(snapshot)
    base_state = WorldState(
        snapshot.revision,
        locations=snapshot.locations,
        items=snapshot.items,
        resources=snapshot.resources,
        bodies=snapshot.bodies,
        weather=snapshot.weather,
        structures=snapshot.structures,
        production_jobs=snapshot.production_jobs,
        tool_marks=snapshot.tool_marks,
        active_hazards=snapshot.active_hazards,
        artifacts=snapshot.artifacts,
        repositories=snapshot.repositories,
        corpse_custody_item_ids=frozenset(snapshot.corpse_custody_item_ids),
        exchange_offers=tuple(snapshot.exchange_offers),
        collective_projects=tuple(snapshot.collective_projects),
        regions_migration=getattr(snapshot, "regions_migration", None),
        journeys=getattr(snapshot, "journeys", None),
        infrastructure=getattr(snapshot, "infrastructure", None),
        travel_network=getattr(snapshot, "travel_network", None),
        disease_state=bootstrap.disease_state,
        disease_require_living=False,
        ecological_resources=bootstrap.ecological_resources,
        ecological_policy_digest=bootstrap.ecological_policy_digest,
        disaster_state=bootstrap.disaster_state,
    )
    return project_events(
        base_state,
        tuple(events),
        expected_run_id=snapshot.run_id.value,
        expected_world_id=snapshot.world_id,
        production_catalog=production_catalog,  # type: ignore[arg-type]
        environmental_dynamics=environmental_dynamics,
    )


def _clamp_page_limit(limit: int) -> int:
    if isinstance(limit, bool) or type(limit) is not int or limit < 1:
        _LOGGER.error(
            "%s code=invalid_page_limit",
            EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
        )
        raise ValueError("invalid_page_limit")
    if limit > _MAX_PAGE_SIZE:
        _LOGGER.error(
            "%s code=page_limit_exceeded limit=%s maximum=%s",
            EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
            limit,
            _MAX_PAGE_SIZE,
        )
        raise ValueError("page_limit_exceeded")
    return limit


@dataclass(frozen=True, slots=True)
class ReplayOutcome:
    """Detached replay metadata plus an optional restored engine."""

    result: ReplayResult
    engine: WorldEngine | None
    predecessor_commit_hash: CommitHash | None

    def __post_init__(self) -> None:
        if type(self.result) is not ReplayResult:
            raise TypeError("ReplayOutcome.result must be ReplayResult")
        if self.engine is not None and type(self.engine) is not WorldEngine:
            raise TypeError("ReplayOutcome.engine must be WorldEngine or None")
        if (
            self.predecessor_commit_hash is not None
            and type(self.predecessor_commit_hash) is not CommitHash
        ):
            raise TypeError(
                "ReplayOutcome.predecessor_commit_hash must be CommitHash or None"
            )
        if self.result.status is ReplayStatus.OK and self.engine is None:
            raise ValueError("OK replay outcomes require an engine")
        if self.result.status is not ReplayStatus.OK and self.engine is not None:
            raise ValueError("failed replay outcomes must not include an engine")


class ObserverHistoryError(RuntimeError):
    """Replay could not produce a detached objective scene."""

    def __init__(self, reason_code: str, result: ReplayResult) -> None:
        self.reason_code = reason_code
        self.result = result
        super().__init__(reason_code)


@dataclass(frozen=True, slots=True)
class FoldedObjectiveHistory:
    """Detached fold. Never retains a ``WorldEngine``."""

    scene: ObjectiveScene
    events: tuple[WorldEvent, ...]
    result: ReplayResult
    snapshot_location_ids: tuple[str, ...]
    snapshot_body_locations: tuple[tuple[str, str], ...]
    v4_facts: ObserverV4Facts | None = None
    v4_proof: ObserverV4ReplayProof | None = None
    research_projection: ResearchModeProjection | None = None

    def __post_init__(self) -> None:
        if type(self.scene) is not ObjectiveScene:
            raise TypeError("FoldedObjectiveHistory.scene must be ObjectiveScene")
        if type(self.result) is not ReplayResult:
            raise TypeError("FoldedObjectiveHistory.result must be ReplayResult")
        if self.v4_facts is not None and self.v4_proof is None:
            raise ValueError("v4 facts require a cursor proof")
        if (
            self.research_projection is not None
            and type(self.research_projection) is not ResearchModeProjection
        ):
            raise TypeError(
                "research_projection must be ResearchModeProjection or None"
            )
        if (
            self.v4_proof is not None
            and type(self.v4_proof) is not ObserverV4ReplayProof
        ):
            raise TypeError("v4_proof must be ObserverV4ReplayProof or None")


@dataclass(frozen=True, slots=True)
class ObserverReplayContext:
    """Trusted in-process runner features needed to reconstruct historical facts.

    Missing specs remain ``None`` so legacy and feature-off runs replay without
    guessed defaults. They are never read from a live engine.
    """

    population_lifecycle: PopulationLifecycleSpec | None = None
    new_agent_initialization: NewAgentInitializationSpec | None = None
    kinship_spec: KinshipSpec | None = None


def _replay_request(
    run_id: RunId,
    *,
    target_tick: Tick | None,
    context: ObserverReplayContext | None,
) -> ReplayRequest:
    if context is None:
        return ReplayRequest(run_id=run_id, target_tick=target_tick)
    return ReplayRequest(
        run_id=run_id,
        target_tick=target_tick,
        population_lifecycle=context.population_lifecycle,
        new_agent_initialization=context.new_agent_initialization,
        kinship_spec=context.kinship_spec,
    )


async def scene_at_tick(
    service: ReplayService,
    run_id: RunId,
    *,
    target_tick: Tick | None,
    context: ObserverReplayContext | None = None,
    v4: ObserverV4ReplaySelection | None = None,
    research: ResearchModeSelection | None = None,
) -> FoldedObjectiveHistory:
    """Replay to a cursor, copy facts, and drop the restored engine."""
    if type(service) is not ReplayService:
        raise TypeError("scene_at_tick requires ReplayService")
    if type(run_id) is not RunId:
        raise TypeError("run_id must be RunId")
    if target_tick is not None and type(target_tick) is not Tick:
        raise TypeError("target_tick must be Tick or None")
    if context is not None and type(context) is not ObserverReplayContext:
        raise TypeError("context must be ObserverReplayContext or None")
    if v4 is not None and type(v4) is not ObserverV4ReplaySelection:
        raise TypeError("v4 must be ObserverV4ReplaySelection or None")
    if research is not None and type(research) is not ResearchModeSelection:
        raise TypeError("research must be ResearchModeSelection or None")
    started = time.perf_counter()
    outcome = await service.replay(
        _replay_request(run_id, target_tick=target_tick, context=context)
    )
    if outcome.result.status is not ReplayStatus.OK or outcome.engine is None:
        raise ObserverHistoryError(outcome.result.status.value, outcome.result)
    engine = outcome.engine
    proof: ObserverV4ReplayProof | None = None
    v4_facts: ObserverV4Facts | None = None
    if v4 is not None:
        proof = ObserverV4ReplayProof(
            resolved_tick=engine.tick.value,
            resolved_through_sequence=None,
            predecessor_commit_hash=(
                None
                if outcome.predecessor_commit_hash is None
                else outcome.predecessor_commit_hash.value
            ),
        )
        if v4.family is not None:
            v4_facts = engine.detached_observer_v4_facts(v4.family)
    research_projection: ResearchModeProjection | None = None
    if research is not None:
        import hashlib
        import json
        from dataclasses import asdict

        from simulation.observer_research_modes import (
            ObserverResearchAvailability,
            ObserverResearchFamily,
        )

        if research.family is not ObserverResearchFamily.EPIDEMIC_INFECTIONS:
            raise ValueError("research_scene_family_unsupported")
        rows = engine.detached_research_infections()
        if rows is None:
            projection_rows: tuple[object, ...] = ()
            availability = ObserverResearchAvailability.DISABLED
            reason = "feature_disabled"
        else:
            projection_rows = tuple(rows)
            availability = ObserverResearchAvailability.AVAILABLE
            reason = "none"
        fingerprint = hashlib.sha256(
            json.dumps(
                [asdict(row) for row in projection_rows],  # type: ignore[call-overload]
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        research_projection = ResearchModeProjection(
            availability=availability,
            reason=reason,
            rows=projection_rows,
            source_fingerprint=fingerprint,
        )
    scene = scene_from_facts(engine.detached_objective_facts())
    events = tuple(engine._snapshot.event_history)
    raw_locations = tuple(
        location.entity_id.value for location in engine._bootstrap.locations
    )
    raw_bodies = tuple(
        (body.entity_id.value, body.location_id.value)
        for body in engine._bootstrap.bodies
    )
    history = FoldedObjectiveHistory(
        scene=scene,
        events=events,
        result=outcome.result,
        snapshot_location_ids=raw_locations,
        snapshot_body_locations=raw_bodies,
        v4_facts=v4_facts,
        v4_proof=proof,
        research_projection=research_projection,
    )
    duration_ms = (time.perf_counter() - started) * 1000.0
    _LOGGER.debug(
        "[scale.profile] component=replay operation=scene_at_tick "
        "duration_ms=%.3f count=%s",
        duration_ms,
        len(history.events),
    )
    del engine
    return history


async def scene_through_event(
    service: ReplayService,
    run_id: RunId,
    *,
    tick: Tick,
    through_sequence: int,
    context: ObserverReplayContext | None = None,
    v4: ObserverV4ReplaySelection | None = None,
) -> FoldedObjectiveHistory:
    """Replay to the start of ``tick``, fold one event prefix, and drop the engine.

    Does not call ``open_durable`` and does not write a snapshot. A complete
    tick matches ``scene_at_tick`` of ``tick + 1``, including ``world.tick``.
    A shorter prefix keeps the start-of-tick clock.
    """
    if type(service) is not ReplayService:
        raise TypeError("scene_through_event requires ReplayService")
    if type(run_id) is not RunId:
        raise TypeError("run_id must be RunId")
    if type(tick) is not Tick:
        raise TypeError("tick must be Tick")
    if isinstance(through_sequence, bool) or type(through_sequence) is not int:
        raise TypeError("through_sequence must be int")
    if through_sequence < 0:
        raise ValueError("through_sequence must be >= 0")
    if context is not None and type(context) is not ObserverReplayContext:
        raise TypeError("context must be ObserverReplayContext or None")
    if v4 is not None and type(v4) is not ObserverV4ReplaySelection:
        raise TypeError("v4 must be ObserverV4ReplaySelection or None")

    outcome = await service.replay(
        _replay_request(run_id, target_tick=tick, context=context)
    )
    if outcome.result.status is not ReplayStatus.OK or outcome.engine is None:
        raise ObserverHistoryError(outcome.result.status.value, outcome.result)

    engine = outcome.engine
    try:
        commit = await service._journal.get_tick_commit(run_id, tick)
        if commit is None:
            _LOGGER.error(
                "%s code=observer_event_not_found run_id=%s tick=%s "
                "through_sequence=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
                tick.value,
                through_sequence,
            )
            raise ObserverHistoryError("observer_event_not_found", outcome.result)
        verifier = StreamedTickCommitVerifier(commit)
        prefix_events: list[WorldEvent] = []
        found = False
        try:
            async for page in service._iter_tick_event_pages(run_id, tick):
                for event in page:
                    verifier.feed(event)
                    if event.sequence <= through_sequence:
                        prefix_events.append(event)
                        if event.sequence == through_sequence:
                            found = True
            verifier.finish()
        except PersistenceSerializationError as exc:
            _LOGGER.error(
                "%s code=%s run_id=%s tick=%s through_sequence=%s",
                EngineDiagnosticCode.PROJECTION_FAILED.value,
                exc.code,
                run_id.value,
                tick.value,
                through_sequence,
            )
            raise ObserverHistoryError(
                "replay_payload_mismatch", outcome.result
            ) from exc
        if not found:
            _LOGGER.error(
                "%s code=observer_event_not_found run_id=%s tick=%s "
                "through_sequence=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
                tick.value,
                through_sequence,
            )
            raise ObserverHistoryError("observer_event_not_found", outcome.result)
        prefix = tuple(prefix_events)
        includes_last = through_sequence == commit.event_count - 1
        snapshot_next = outcome.result.snapshot_next_tick
        _LOGGER.debug(
            "observer_event_fold run_id=%s tick=%s through_sequence=%s "
            "event_count=%s tick_event_count=%s snapshot_next_tick=%s",
            run_id.value,
            tick.value,
            through_sequence,
            len(prefix),
            commit.event_count,
            None if snapshot_next is None else snapshot_next.value,
        )
        try:
            engine._apply_event_prefix(prefix, includes_last_event=includes_last)
        except EventPrefixError as exc:
            _LOGGER.error(
                "%s code=%s run_id=%s tick=%s through_sequence=%s",
                EngineDiagnosticCode.PROJECTION_FAILED.value,
                exc.code,
                run_id.value,
                tick.value,
                through_sequence,
            )
            raise ObserverHistoryError(exc.code, outcome.result) from exc
        scene = scene_from_facts(engine.detached_objective_facts())
        events = tuple(engine._snapshot.event_history)
        raw_locations = tuple(
            location.entity_id.value for location in engine._bootstrap.locations
        )
        raw_bodies = tuple(
            (body.entity_id.value, body.location_id.value)
            for body in engine._bootstrap.bodies
        )
        proof: ObserverV4ReplayProof | None = None
        v4_facts: ObserverV4Facts | None = None
        if v4 is not None:
            if includes_last:
                resolved_tick = tick.value + 1
                resolved_sequence = None
                predecessor = commit.commit_hash.value
            else:
                resolved_tick = tick.value
                resolved_sequence = through_sequence
                predecessor = None
            proof = ObserverV4ReplayProof(
                resolved_tick=resolved_tick,
                resolved_through_sequence=resolved_sequence,
                predecessor_commit_hash=predecessor,
            )
            if v4.family is not None:
                v4_facts = engine.detached_observer_v4_facts(v4.family)
        history = FoldedObjectiveHistory(
            scene=scene,
            events=events,
            result=outcome.result,
            snapshot_location_ids=raw_locations,
            snapshot_body_locations=raw_bodies,
            v4_facts=v4_facts,
            v4_proof=proof,
        )
    finally:
        del engine
    return history


async def project_research_mode_at_boundary(
    service: ReplayService,
    run_id: RunId,
    *,
    family: object,
    boundary: int,
    window_start: int,
    context: ObserverReplayContext | None = None,
) -> ResearchModeProjection:
    """Project one research family from verified history at an exact boundary.

    Snapshot families use the detached engine seam; receipt families verify the
    bounded half-open suffix against the same accepted predecessor before any
    row is returned.
    """

    import hashlib
    import json
    from dataclasses import asdict

    from simulation.observer_research_modes import (
        MAX_RESEARCH_WINDOW_TICKS,
        ObserverResearchAvailability,
        ObserverResearchFamily,
    )

    if type(service) is not ReplayService:
        raise TypeError("project_research_mode_at_boundary requires ReplayService")
    if type(run_id) is not RunId:
        raise TypeError("run_id must be RunId")
    try:
        typed_family = ObserverResearchFamily(family)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError("observer_research_family_invalid") from None
    if type(boundary) is not int or boundary < 0:
        raise ValueError("observer_research_boundary_invalid")
    if (
        type(window_start) is not int
        or window_start < 0
        or window_start > boundary
        or boundary - window_start > MAX_RESEARCH_WINDOW_TICKS
    ):
        raise ValueError("observer_research_window_invalid")
    if context is not None and type(context) is not ObserverReplayContext:
        raise TypeError("context must be ObserverReplayContext or None")

    if typed_family is ObserverResearchFamily.EPIDEMIC_INFECTIONS:
        history = await scene_at_tick(
            service,
            run_id,
            target_tick=Tick(boundary),
            context=context,
            research=ResearchModeSelection(family=typed_family),
        )
        projection = history.research_projection
        if projection is None:
            raise ValueError("observer_research_projection_missing")
        return projection

    from simulation.observer_v4_facts import (
        ObserverV4FactAvailability,
        ObserverV4FactFamily,
        ObserverV4ReplaySelection,
    )

    epidemic = typed_family in {
        ObserverResearchFamily.EPIDEMIC_SYMPTOMS,
        ObserverResearchFamily.EPIDEMIC_SPREAD,
    }
    history = await scene_at_tick(
        service,
        run_id,
        target_tick=Tick(boundary),
        context=context,
        v4=ObserverV4ReplaySelection(
            family=(
                ObserverV4FactFamily.DISEASE_RESEARCHER_STATE
                if epidemic
                else None
            )
        ),
    )
    proof = history.v4_proof
    if proof is None or proof.resolved_tick != boundary:
        raise ValueError("observer_research_boundary_unavailable")
    if epidemic and history.v4_facts is not None and (
        history.v4_facts.availability is ObserverV4FactAvailability.FEATURE_DISABLED
    ):
        return ResearchModeProjection(
            availability=ObserverResearchAvailability.DISABLED,
            reason="feature_disabled",
            rows=(),
            source_fingerprint=hashlib.sha256(
                f"disabled:{typed_family.value}:{boundary}".encode()
            ).hexdigest(),
        )

    events = await _verified_research_receipts(
        service,
        run_id,
        start_tick=window_start,
        boundary=boundary,
        expected_predecessor=proof.predecessor_commit_hash,
    )
    rows = _project_research_receipts(typed_family, events)
    material = json.dumps(
        [asdict(row) for row in rows],  # type: ignore[call-overload]
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return ResearchModeProjection(
        availability=ObserverResearchAvailability.AVAILABLE,
        reason="none",
        rows=rows,
        source_fingerprint=hashlib.sha256(
            material
            + f"|{typed_family.value}|{window_start}|{boundary}".encode()
        ).hexdigest(),
    )


async def _verified_research_receipts(
    service: ReplayService,
    run_id: RunId,
    *,
    start_tick: int,
    boundary: int,
    expected_predecessor: str | None,
) -> tuple[WorldEvent, ...]:
    """Verify a half-open receipt window and return its committed events."""

    if start_tick == boundary or boundary == 0:
        return ()
    if start_tick == 0:
        anchor = await service._journal.get_tick_commit(run_id, Tick(0))
        if anchor is None:
            raise PersistenceSerializationError(
                "research_window_anchor_missing", "$.tick"
            )
        predecessor = None
        revision = anchor.base_revision
    else:
        anchor = await service._journal.get_tick_commit(
            run_id, Tick(start_tick - 1)
        )
        if anchor is None:
            raise PersistenceSerializationError(
                "research_window_anchor_missing", "$.tick"
            )
        predecessor = anchor.commit_hash
        revision = anchor.resulting_revision
    counts = {"events": 0, "commits": 0, "commit_pages": 0}
    events: list[WorldEvent] = []
    expected_tick = Tick(start_tick)
    last_commit: TickCommit | None = None
    async for commit in service._iter_commit_range(
        run_id,
        from_tick=Tick(start_tick),
        through_tick=Tick(boundary - 1),
        counts=counts,
        page_limit=4,
    ):
        if commit.tick != expected_tick:
            raise PersistenceSerializationError("commit_chain_gap", "$.tick")
        if commit.predecessor_commit_hash != predecessor:
            raise PersistenceSerializationError(
                "predecessor_mismatch", "$.predecessor_commit_hash"
            )
        if commit.base_revision != revision:
            raise PersistenceSerializationError("revision_mismatch", "$.revision")
        verifier = StreamedTickCommitVerifier(commit)
        async for page in service._iter_tick_event_pages(run_id, commit.tick):
            for event in page:
                counts["events"] += 1
                if counts["events"] > MAX_RESEARCH_RECEIPTS:
                    raise ResearchBudgetExceeded()
                verifier.feed(event)
                events.append(event)
        verifier.finish()
        predecessor = commit.commit_hash
        revision = commit.resulting_revision
        expected_tick = Tick(expected_tick.value + 1)
        last_commit = commit
    if last_commit is None:
        raise PersistenceSerializationError("commit_chain_gap", "$.tick")
    if expected_predecessor is not None and (
        last_commit.commit_hash.value != expected_predecessor
    ):
        raise PersistenceSerializationError(
            "research_window_predecessor_mismatch", "$.commit_hash"
        )
    return tuple(events)


def _project_research_receipts(
    family: object, events: Sequence[WorldEvent]
) -> tuple[object, ...]:

    from simulation.observer_research_modes import (
        EcologyChangeRow,
        EcologyDisasterRow,
        EpidemicSpreadRow,
        EpidemicSymptomRow,
        ObserverResearchFamily,
    )
    from world.disasters import DisasterKind
    from world.events import (
        DisasterResolved,
        DiseaseStateChanged,
        EcologicalResourceChanged,
        ResourceNodeDepleted,
        ResourceNodeRecovered,
        ResourcePressureRecorded,
    )

    typed = ObserverResearchFamily(family)  # type: ignore[arg-type]
    counters: dict[int, int] = {}
    rows: list[object] = []

    def _ordinal(tick: int) -> int:
        value = counters.get(tick, 0)
        counters[tick] = value + 1
        return value

    if typed is ObserverResearchFamily.EPIDEMIC_SYMPTOMS:
        for event in events:
            details = event.details
            if not isinstance(details, DiseaseStateChanged):
                continue
            before = details.before
            after = details.after
            before_symptomatic = (
                before is not None
                and before.phase == "active"
                and before.symptomatic is True
            )
            after_symptomatic = (
                after is not None
                and after.phase == "active"
                and after.symptomatic is True
            )
            transition: str | None = None
            if after_symptomatic and not before_symptomatic:
                transition = "onset"
            elif before_symptomatic and after is None:
                transition = "state_removed"
            elif before_symptomatic and not after_symptomatic:
                transition = "end"
            if transition is None:
                continue
            rows.append(
                EpidemicSymptomRow(
                    row_id=(
                        f"{details.body_id.value}:{event.tick}:{_ordinal(event.tick)}"
                    ),
                    body_id=details.body_id.value,
                    transition=transition,
                    receipt_tick=int(event.tick),
                    location_id=None,
                )
            )
        return tuple(rows)

    if typed is ObserverResearchFamily.EPIDEMIC_SPREAD:
        grouped: dict[int, dict[str, int]] = {}
        for event in events:
            details = event.details
            if not isinstance(details, DiseaseStateChanged):
                continue
            before = details.before
            after = details.after
            bucket = grouped.setdefault(
                int(event.tick),
                {"new": 0, "activation": 0, "immunity": 0},
            )
            if before is None and after is not None and after.phase == "latent":
                bucket["new"] += 1
            elif (
                before is not None
                and before.phase == "latent"
                and after is not None
                and after.phase == "active"
            ):
                bucket["activation"] += 1
            elif (
                before is not None
                and before.phase == "active"
                and after is not None
                and after.phase == "immune"
            ):
                bucket["immunity"] += 1
        for tick in sorted(grouped):
            bucket = grouped[tick]
            rows.append(
                EpidemicSpreadRow(
                    row_id=f"spread:{tick:010d}",
                    receipt_tick=tick,
                    new_latent_count=bucket["new"],
                    activation_count=bucket["activation"],
                    immunity_count=bucket["immunity"],
                )
            )
        return tuple(rows)

    if typed is ObserverResearchFamily.ECOLOGY_CHANGES:
        for event in events:
            tick = int(event.tick)
            details = event.details
            if isinstance(details, ResourceNodeDepleted):
                rows.append(
                    EcologyChangeRow(
                        row_id=(
                            f"depleted:{details.resource_id.value}:{tick}:"
                            f"{_ordinal(tick)}"
                        ),
                        receipt_tick=tick,
                        resource_id=details.resource_id.value,
                        location_id=None,
                        change_kind="depleted",
                        resulting_quantity=details.resulting_quantity,
                    )
                )
            elif isinstance(details, ResourceNodeRecovered):
                rows.append(
                    EcologyChangeRow(
                        row_id=(
                            f"recovered:{details.resource_id.value}:{tick}:"
                            f"{_ordinal(tick)}"
                        ),
                        receipt_tick=tick,
                        resource_id=details.resource_id.value,
                        location_id=None,
                        change_kind="recovered",
                        resulting_quantity=details.resulting_quantity,
                    )
                )
            elif isinstance(details, EcologicalResourceChanged):
                rows.append(
                    EcologyChangeRow(
                        row_id=(
                            f"capacity:{details.resource_id.value}:{tick}:"
                            f"{_ordinal(tick)}"
                        ),
                        receipt_tick=tick,
                        resource_id=details.resource_id.value,
                        location_id=None,
                        change_kind="capacity_damage",
                        before_damage_tenths=details.before_damage_tenths,
                        after_damage_tenths=details.after_damage_tenths,
                    )
                )
            elif isinstance(details, ResourcePressureRecorded):
                rows.append(
                    EcologyChangeRow(
                        row_id=(
                            f"pressure:{details.resource_id.value}:{tick}:"
                            f"{_ordinal(tick)}"
                        ),
                        receipt_tick=tick,
                        resource_id=details.resource_id.value,
                        location_id=None,
                        change_kind="pressure",
                        start_tenths=details.start_tenths,
                        post_action_tenths=details.post_action_tenths,
                        regenerated_tenths=details.regenerated_tenths,
                    )
                )
        return tuple(rows)

    if typed is ObserverResearchFamily.ECOLOGY_DISASTERS:
        from world.events import (
            DisasterInfrastructureEffectRecord,
            DisasterInfrastructureTargetView,
            DisasterResourceTargetView,
            DisasterStockEffectRecord,
        )

        for event in events:
            details = event.details
            if not isinstance(details, DisasterResolved):
                continue
            if details.disaster_kind is DisasterKind.EPIDEMIC_SURGE:
                continue
            tick = int(event.tick)
            target = details.target
            target_kind = "location"
            location_id = None
            resource_id = None
            infrastructure_kind = None
            if isinstance(target, DisasterResourceTargetView):
                target_kind = "resource"
                resource_id = target.resource_id.value
            elif isinstance(target, DisasterInfrastructureTargetView):
                target_kind = "infrastructure"
                location_id = target.location_id.value
                infrastructure_kind = target.infrastructure_kind.value
            else:
                raw_location = getattr(target, "location_id", None)
                location_id = (
                    None if raw_location is None else raw_location.value
                )
            effect = details.effect
            asset_id = None
            quantity_before = quantity_after = None
            damage_before = damage_after = None
            if isinstance(effect, DisasterStockEffectRecord):
                quantity_before = effect.quantity_before_tenths
                quantity_after = effect.quantity_after_tenths
                damage_before = effect.damage_before_tenths
                damage_after = effect.damage_after_tenths
            elif isinstance(effect, DisasterInfrastructureEffectRecord):
                asset_id = effect.asset_id.value
            rows.append(
                EcologyDisasterRow(
                    row_id=f"disaster:{tick}:{_ordinal(tick)}",
                    receipt_tick=tick,
                    disaster_kind=details.disaster_kind.value,
                    outcome=details.outcome.value,
                    target_kind=target_kind,
                    location_id=location_id,
                    resource_id=resource_id,
                    infrastructure_kind=infrastructure_kind,
                    asset_id=asset_id,
                    quantity_before_tenths=quantity_before,
                    quantity_after_tenths=quantity_after,
                    damage_before_tenths=damage_before,
                    damage_after_tenths=damage_after,
                )
            )
        return tuple(rows)

    raise ValueError("observer_research_family_unsupported")


class ReplayService:
    """Async reconstruction of objective world state from durable history."""

    __slots__ = ("_journal", "_runs", "_snapshots")

    def __init__(
        self,
        runs: SimulationRunRepository,
        journal: TickJournalRepository,
        snapshots: SnapshotRepository,
    ) -> None:
        self._runs = runs
        self._journal = journal
        self._snapshots = snapshots

    async def scheduler_decisions(
        self,
        run_id: RunId,
        *,
        start_tick: int,
        end_tick_exclusive: int,
        config: SimulationRunnerConfig,
    ) -> AsyncIterator[tuple[CommitHash, SchedulerTickDecision]]:
        """Yield verified scheduler decisions for a half-open tick range.

        The range is anchored to the verified bootstrap for tick zero or to
        the exact same-run commit at ``start_tick - 1``. Only the requested
        suffix is re-verified; the unrequested prefix is not reinterpreted.
        """

        from simulation.runner_models import SimulationRunnerConfig
        from simulation.runner_serialization import scheduler_schedule_fingerprint

        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        if type(config) is not SimulationRunnerConfig:
            raise TypeError("config must be SimulationRunnerConfig")
        spec = config.hierarchical_scheduler
        if spec is None:
            raise ValueError("scheduler_config_required")
        if type(start_tick) is not int or type(end_tick_exclusive) is not int:
            raise TypeError("scheduler range bounds must be exact ints")
        if start_tick < 0 or end_tick_exclusive < 0:
            raise ValueError("scheduler_range_negative")
        if start_tick > end_tick_exclusive:
            raise ValueError("scheduler_range_inverted")
        head = await resolve_durable_head(self._runs, self._journal, run_id)
        if end_tick_exclusive > head.next_tick.value:
            raise ValueError("scheduler_range_ahead_of_head")
        if start_tick == end_tick_exclusive:
            return

        expected_schedule_sha256 = scheduler_schedule_fingerprint(config)
        if start_tick == 0:
            bootstrap_commit = await self._journal.get_tick_commit(
                run_id, Tick(0)
            )
            if bootstrap_commit is None:
                raise ValueError("scheduler_bootstrap_missing")
            if bootstrap_commit.predecessor_commit_hash is not None:
                raise ValueError("scheduler_bootstrap_predecessor")
            predecessor = None
            revision = bootstrap_commit.base_revision
        else:
            anchor = await self._journal.get_tick_commit(
                run_id, Tick(start_tick - 1)
            )
            if anchor is None:
                raise ValueError("scheduler_range_anchor_missing")
            predecessor = anchor.commit_hash
            revision = anchor.resulting_revision

        counts = {"events": 0, "commits": 0, "commit_pages": 0}
        last_commit: TickCommit | None = None
        expected_tick = Tick(start_tick)
        async for commit in self._iter_commit_range(
            run_id,
            from_tick=Tick(start_tick),
            through_tick=Tick(end_tick_exclusive - 1),
            counts=counts,
            page_limit=4,
        ):
            if commit.tick != expected_tick:
                raise PersistenceSerializationError("commit_chain_gap", "$.tick")
            if commit.predecessor_commit_hash != predecessor:
                raise PersistenceSerializationError(
                    "predecessor_mismatch", "$.predecessor_commit_hash"
                )
            if commit.base_revision != revision:
                raise PersistenceSerializationError("revision_mismatch", "$.revision")
            verifier = StreamedTickCommitVerifier(commit)
            async for page in self._iter_tick_event_pages(run_id, commit.tick):
                for event in page:
                    verifier.feed(event)
            verifier.finish()
            decision = commit.scheduler_decision
            if decision is None:
                raise PersistenceSerializationError(
                    "scheduler_decision_missing", "$.scheduler_decision"
                )
            if decision.schedule_sha256 != expected_schedule_sha256:
                raise PersistenceSerializationError(
                    "scheduler_schedule_mismatch", "$.scheduler_decision"
                )
            try:
                validate_scheduler_tick_decision(
                    decision,
                    spec,
                    expected_schedule_sha256=expected_schedule_sha256,
                )
            except ValueError as exc:
                raise PersistenceSerializationError(
                    "scheduler_decision_invalid", "$.scheduler_decision"
                ) from exc
            predecessor = commit.commit_hash
            revision = commit.resulting_revision
            expected_tick = Tick(expected_tick.value + 1)
            last_commit = commit
            yield commit.commit_hash, decision

        if last_commit is None:
            raise PersistenceSerializationError("commit_chain_gap", "$.tick")
        if end_tick_exclusive == head.next_tick.value:
            if head.last_commit_hash != last_commit.commit_hash:
                raise PersistenceSerializationError(
                    "scheduler_head_anchor_mismatch", "$.commit_hash"
                )
        else:
            successor = await self._journal.get_tick_commit(
                run_id, Tick(end_tick_exclusive)
            )
            if (
                successor is None
                or successor.predecessor_commit_hash != last_commit.commit_hash
                or successor.base_revision != last_commit.resulting_revision
            ):
                raise PersistenceSerializationError(
                    "scheduler_successor_anchor_mismatch", "$.predecessor_commit_hash"
                )
        _LOGGER.debug(
            "scheduler_decisions_verified run_id=%s start_tick=%s "
            "end_tick_exclusive=%s commits=%s",
            run_id.value,
            start_tick,
            end_tick_exclusive,
            counts["commits"],
        )

    async def replay(self, request: ReplayRequest) -> ReplayOutcome:
        if type(request) is not ReplayRequest:
            raise TypeError("replay requires ReplayRequest")
        run_id = request.run_id
        _LOGGER.info(
            "%s run_id=%s target_tick=%s policy=%s",
            EngineDiagnosticCode.CHECKPOINT_RESTORE.value,
            run_id.value,
            None if request.target_tick is None else request.target_tick.value,
            request.fallback_policy.value,
        )

        manifest = await self._runs.get_run(run_id)
        if manifest is None:
            _LOGGER.error(
                "%s code=run_missing run_id=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.TARGET_UNREACHABLE,
                request.target_tick,
            )

        if not _versions_compatible(
            event_schema_version=manifest.event_schema_version,
            projector_version=manifest.projector_version,
            persistence_codec_version=manifest.persistence_codec_version,
            derivation_version=manifest.derivation_version,
        ):
            _LOGGER.error(
                "%s code=version_incompatible run_id=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.VERSION_INCOMPATIBLE,
                request.target_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )

        compatibility_path = (
            "current"
            if manifest.event_schema_version == EVENT_SCHEMA_VERSION
            else "legacy_compatible"
        )
        _LOGGER.debug(
            "replay_versions_accepted run_id=%s event_schema_version=%s "
            "projector_version=%s persistence_codec_version=%s "
            "compatibility_path=%s",
            run_id.value,
            manifest.event_schema_version,
            manifest.projector_version,
            manifest.persistence_codec_version,
            compatibility_path,
        )

        head_next = await self._durable_head_next_tick(run_id)
        if request.target_tick is None:
            target_tick = head_next
        else:
            target_tick = request.target_tick
        if target_tick.value > head_next.value:
            _LOGGER.error(
                "%s code=target_past_head run_id=%s target_tick=%s head=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
                target_tick.value,
                head_next.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.TARGET_UNREACHABLE,
                target_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )

        snapshot = await self._snapshots.get_latest_at_or_before(run_id, target_tick)
        if snapshot is None:
            _LOGGER.error(
                "%s code=snapshot_missing run_id=%s target_tick=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
                target_tick.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.SNAPSHOT_MISSING,
                target_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )

        if request.fallback_policy is ReplayFallbackPolicy.REQUIRE_EXACT:
            if snapshot.next_tick != target_tick:
                _LOGGER.error(
                    "%s code=exact_snapshot_missing run_id=%s target_tick=%s",
                    EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                    run_id.value,
                    target_tick.value,
                )
                return self._failed(
                    run_id,
                    ReplayStatus.SNAPSHOT_MISSING,
                    target_tick,
                    snapshot_id=snapshot.snapshot_id,
                    snapshot_next_tick=snapshot.next_tick,
                    event_schema_version=manifest.event_schema_version,
                    projector_version=manifest.projector_version,
                    persistence_codec_version=manifest.persistence_codec_version,
                )
        elif snapshot.next_tick.value < target_tick.value:
            # Older checkpoint than the target cursor under explicit fallback policy.
            _LOGGER.warning(
                "%s run_id=%s snapshot_next_tick=%s target_tick=%s",
                EngineDiagnosticCode.CHECKPOINT_FALLBACK.value,
                run_id.value,
                snapshot.next_tick.value,
                target_tick.value,
            )

        if not _snapshot_matches_manifest(snapshot, manifest):
            _LOGGER.error(
                "%s code=snapshot_version_mismatch run_id=%s snapshot_id=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
                snapshot.snapshot_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.VERSION_INCOMPATIBLE,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=snapshot.event_schema_version,
                projector_version=snapshot.projector_version,
                persistence_codec_version=snapshot.persistence_codec_version,
            )

        if snapshot.next_tick.value > target_tick.value:
            _LOGGER.error(
                "%s code=snapshot_after_target run_id=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.TARGET_UNREACHABLE,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )

        if self._supports_bounded_replay():
            return await self._replay_bounded(
                request,
                manifest=manifest,
                snapshot=snapshot,
                target_tick=target_tick,
                head_next=head_next,
            )

        to_commit_tick: Tick | None
        if target_tick.value == 0:
            to_commit_tick = None
            commits: tuple[TickCommit, ...] = ()
        else:
            to_commit_tick = Tick(target_tick.value - 1)
            commits = await self._journal.list_tick_commits(
                run_id,
                from_tick=snapshot.next_tick,
                to_tick=to_commit_tick,
            )

        _LOGGER.debug(
            "%s run_id=%s snapshot_id=%s from_tick=%s to_tick=%s "
            "commit_count=%s target_tick=%s",
            EngineDiagnosticCode.CHECKPOINT_RESTORE.value,
            run_id.value,
            snapshot.snapshot_id.value,
            snapshot.next_tick.value,
            None if to_commit_tick is None else to_commit_tick.value,
            len(commits),
            target_tick.value,
        )

        if not _commits_cover_range(commits, snapshot.next_tick, to_commit_tick):
            _LOGGER.error(
                "%s code=commit_gap run_id=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                run_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.STREAM_DISCONTINUITY,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )

        try:
            verify_commit_chain(commits)
        except PersistenceSerializationError as exc:
            _LOGGER.error(
                "%s code=%s run_id=%s",
                EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                exc.code,
                run_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.STREAM_DISCONTINUITY,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )

        if commits:
            first = commits[0]
            if first.tick != snapshot.next_tick:
                return self._failed(
                    run_id,
                    ReplayStatus.STREAM_DISCONTINUITY,
                    target_tick,
                    snapshot_id=snapshot.snapshot_id,
                    snapshot_next_tick=snapshot.next_tick,
                    event_schema_version=manifest.event_schema_version,
                    projector_version=manifest.projector_version,
                    persistence_codec_version=manifest.persistence_codec_version,
                )
            if first.predecessor_commit_hash != snapshot.predecessor_commit_hash:
                _LOGGER.error(
                    "%s code=predecessor_mismatch run_id=%s",
                    EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                    run_id.value,
                )
                return self._failed(
                    run_id,
                    ReplayStatus.STREAM_DISCONTINUITY,
                    target_tick,
                    snapshot_id=snapshot.snapshot_id,
                    snapshot_next_tick=snapshot.next_tick,
                    event_schema_version=manifest.event_schema_version,
                    projector_version=manifest.projector_version,
                    persistence_codec_version=manifest.persistence_codec_version,
                )

        events: tuple[WorldEvent, ...] = ()
        if to_commit_tick is not None:
            events = await self._journal.list_events(
                run_id,
                from_tick=snapshot.next_tick,
                to_tick=to_commit_tick,
                limit=10_000_000,
                offset=0,
            )
            if not _events_match_commits(events, commits):
                _LOGGER.error(
                    "%s code=event_commit_mismatch run_id=%s",
                    EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                    run_id.value,
                )
                return self._failed(
                    run_id,
                    ReplayStatus.STREAM_DISCONTINUITY,
                    target_tick,
                    snapshot_id=snapshot.snapshot_id,
                    snapshot_next_tick=snapshot.next_tick,
                    event_schema_version=manifest.event_schema_version,
                    projector_version=manifest.projector_version,
                    persistence_codec_version=manifest.persistence_codec_version,
                )

        _LOGGER.debug(
            "[simulation.replay] seek_snapshot_selected run_id=%s target_tick=%s "
            "snapshot_next_tick=%s fold_event_count=%s "
            "lifecycle_record_count=%s population_lifecycle=%s",
            run_id.value,
            target_tick.value,
            snapshot.next_tick.value,
            len(events),
            len(snapshot.lifecycle_records),
            "on" if request.population_lifecycle is not None else "off",
        )

        committed_through = to_commit_tick
        try:
            engine = WorldEngine.restore_from_snapshot(
                snapshot,
                events=events,
                committed_through_tick=committed_through,
                skill_policy=request.skill_policy,
                skill_entity_ids=request.skill_entity_ids,
                skill_ledger=request.skill_ledger,
                skill_untargeted_request_ids=request.skill_untargeted_request_ids,
                teaching_policy=request.teaching_policy,
                teaching_entity_ids=request.teaching_entity_ids,
                teaching_offers=request.teaching_offers,
                production_catalog=request.production_catalog,
                environmental_dynamics=request.environmental_dynamics,
                supply_chains_active=getattr(
                    getattr(snapshot.config, "v4_capability_flags", None),
                    "supply_chains",
                    False,
                ),
                population_lifecycle=request.population_lifecycle,
                new_agent_initialization=request.new_agent_initialization,
                kinship_spec=request.kinship_spec,
                disease_mechanics=request.disease_mechanics,
                ecological_resources=request.ecological_resources,
                disasters=request.disasters,
            )
        except ValueError as exc:
            if str(exc) in {
                "disease_policy_mismatch",
                "ecology_policy_mismatch",
                "ecology_environment_mismatch",
                "disaster_policy_mismatch",
            }:
                _LOGGER.error(
                    "%s code=%s run_id=%s",
                    EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                    str(exc),
                    run_id.value,
                )
                return self._failed(
                    run_id,
                    ReplayStatus.VERSION_INCOMPATIBLE,
                    target_tick,
                    snapshot_id=snapshot.snapshot_id,
                    snapshot_next_tick=snapshot.next_tick,
                    event_schema_version=manifest.event_schema_version,
                    projector_version=manifest.projector_version,
                    persistence_codec_version=manifest.persistence_codec_version,
                )
            _LOGGER.error(
                "%s code=restore_failed error=%s run_id=%s",
                EngineDiagnosticCode.PROJECTION_FAILED.value,
                type(exc).__name__,
                run_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.STREAM_DISCONTINUITY,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )
        except Exception as exc:
            _LOGGER.error(
                "%s code=restore_failed error=%s run_id=%s",
                EngineDiagnosticCode.PROJECTION_FAILED.value,
                type(exc).__name__,
                run_id.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.STREAM_DISCONTINUITY,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )

        disease_channel = getattr(snapshot, "disease_mechanics", None) is not None
        disease_policy_bound = engine._disease_mechanics is not None
        ecology_channel = getattr(snapshot, "ecological_resources", None) is not None
        ecology_policy_bound = engine._ecological_resources is not None
        disaster_channel = getattr(snapshot, "disaster_state", None) is not None
        disaster_policy_bound = engine._disasters is not None
        mode = (
            ReplayMode.CONTINUATION
            if target_tick == head_next
            and (not disease_channel or disease_policy_bound)
            and (not ecology_channel or ecology_policy_bound)
            and (not disaster_channel or disaster_policy_bound)
            else ReplayMode.READONLY
        )
        predecessor = (
            commits[-1].commit_hash if commits else snapshot.predecessor_commit_hash
        )
        result = ReplayResult(
            run_id=run_id,
            status=ReplayStatus.OK,
            mode=mode,
            snapshot_id=snapshot.snapshot_id,
            snapshot_next_tick=snapshot.next_tick,
            target_tick=target_tick,
            events_applied=len(events),
            event_schema_version=manifest.event_schema_version,
            projector_version=manifest.projector_version,
            persistence_codec_version=manifest.persistence_codec_version,
        )
        _LOGGER.info(
            "%s run_id=%s target_tick=%s mode=%s events_applied=%s",
            EngineDiagnosticCode.CHECKPOINT_RESTORE.value,
            run_id.value,
            target_tick.value,
            mode.value,
            len(events),
        )
        return ReplayOutcome(
            result=result,
            engine=engine,
            predecessor_commit_hash=predecessor,
        )

    def open_durable(
        self,
        outcome: ReplayOutcome,
        journal: TickJournalRepository,
    ) -> PersistentSimulationService:
        """Bind a continuation-ready engine to durable tick coordination."""
        if type(outcome) is not ReplayOutcome:
            raise TypeError("open_durable requires ReplayOutcome")
        if outcome.result.status is not ReplayStatus.OK:
            raise RuntimeError("open_durable requires a successful replay")
        if outcome.result.mode is not ReplayMode.CONTINUATION:
            raise RuntimeError("open_durable rejects read-only historical replay")
        if outcome.engine is None:
            raise RuntimeError("open_durable requires a restored engine")
        disease_state = getattr(
            outcome.engine._snapshot.world.state, "disease_state", None
        )
        if disease_state is not None and outcome.engine._disease_mechanics is None:
            raise RuntimeError("open_durable requires disease policy")
        ecology_state = getattr(
            outcome.engine._snapshot.world.state, "ecological_resources", None
        )
        if (
            ecology_state is not None
            and outcome.engine._ecological_resources is None
        ):
            raise RuntimeError("open_durable requires ecology policy")
        disaster_state = getattr(
            outcome.engine._snapshot.world.state, "disaster_state", None
        )
        if disaster_state is not None and outcome.engine._disasters is None:
            raise RuntimeError("open_durable requires disaster policy")
        return PersistentSimulationService(
            outcome.engine,
            journal,
            predecessor_commit_hash=outcome.predecessor_commit_hash,
        )

    async def read_event_page(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        to_tick: Tick | None = None,
        limit: int = _DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> ReplayEventPage:
        """Return a detached page of objective events (no live engine)."""
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        if type(from_tick) is not Tick:
            raise TypeError("from_tick must be Tick")
        if to_tick is not None and type(to_tick) is not Tick:
            raise TypeError("to_tick must be Tick or None")
        limit = _clamp_page_limit(limit)
        if isinstance(offset, bool) or type(offset) is not int or offset < 0:
            raise ValueError("offset must be a non-negative int")
        events = await self._journal.list_events(
            run_id,
            from_tick=from_tick,
            to_tick=to_tick,
            limit=limit,
            offset=offset,
        )
        next_offset = offset + len(events) if len(events) == limit else None
        _LOGGER.debug(
            "replay_event_page run_id=%s from_tick=%s to_tick=%s "
            "limit=%s offset=%s event_count=%s next_offset=%s",
            run_id.value,
            from_tick.value,
            None if to_tick is None else to_tick.value,
            limit,
            offset,
            len(events),
            next_offset if next_offset is not None else "-",
        )
        return ReplayEventPage(
            run_id=run_id,
            from_tick=from_tick,
            to_tick=to_tick,
            limit=limit,
            offset=offset,
            events=events,
            next_offset=next_offset,
        )

    async def read_event_keyset_page(
        self,
        run_id: RunId,
        *,
        after_tick: int = 0,
        after_sequence: int = -1,
        to_tick: Tick | None = None,
        limit: int = _DEFAULT_PAGE_SIZE,
        actor_id: str | None = None,
        event_type: str | None = None,
        exclude_event_type: str | None = None,
        exclude_event_types: frozenset[str] | set[str] | None = None,
    ) -> ReplayEventPage:
        """Detached keyset page of events ordered by ``(tick, sequence)``.

        Pass ``after_sequence=-1`` with ``after_tick=0`` to start from the head.
        Chunked reads request ``limit + 1`` rows to compute the next cursor.
        Optional ``actor_id`` / ``event_type`` push indexed SQL filters when the
        journal supports them.
        """
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        if to_tick is not None and type(to_tick) is not Tick:
            raise TypeError("to_tick must be Tick or None")
        limit = _clamp_page_limit(limit)
        if (
            isinstance(after_tick, bool)
            or type(after_tick) is not int
            or after_tick < 0
        ):
            raise ValueError("after_tick must be a non-negative int")
        if isinstance(after_sequence, bool) or type(after_sequence) is not int:
            raise ValueError("after_sequence must be an int")
        if after_sequence < -1:
            raise ValueError("after_sequence must be >= -1")
        excluded: frozenset[str] = frozenset()
        if exclude_event_types is not None:
            if isinstance(exclude_event_types, (str, bytes)) or not isinstance(
                exclude_event_types, (frozenset, set)
            ):
                raise TypeError("exclude_event_types must be a set of strings")
            excluded = frozenset(exclude_event_types)
        if exclude_event_type is not None:
            if type(exclude_event_type) is not str:
                raise TypeError("exclude_event_type must be str or None")
            excluded = excluded | {exclude_event_type}
        list_events_keyset = getattr(self._journal, "list_events_keyset", None)

        def _matches_filters(event: WorldEvent) -> bool:
            if actor_id is not None and not _event_matches_actor(event, actor_id):
                return False
            event_kind = getattr(event, "event_type", None)
            if event_kind is None:
                details = getattr(event, "details", None)
                event_kind = getattr(details, "kind", None)
            if event_type is not None and event_kind != event_type:
                return False
            if event_kind in excluded:
                return False
            return True

        async def _exclusive_scan() -> tuple[WorldEvent, ...]:
            # Advance a private cursor through hidden-only batches before limit.
            cursor_tick = after_tick
            cursor_sequence = after_sequence
            collected: list[WorldEvent] = []
            budget = 0
            max_budget = max(64, (limit + 1) * 16)
            while len(collected) < limit + 1 and budget < max_budget:
                if list_events_keyset is not None:
                    try:
                        raw = await list_events_keyset(
                            run_id,
                            after_tick=cursor_tick,
                            after_sequence=cursor_sequence,
                            to_tick=to_tick,
                            limit=limit + 1,
                            actor_id=actor_id,
                            event_type=event_type,
                        )
                    except TypeError:
                        raw = await list_events_keyset(
                            run_id,
                            after_tick=cursor_tick,
                            after_sequence=cursor_sequence,
                            to_tick=to_tick,
                            limit=limit + 1,
                        )
                    batch = tuple(raw)
                else:
                    raw = await self._journal.list_events(
                        run_id,
                        from_tick=Tick(cursor_tick),
                        to_tick=to_tick,
                        limit=limit + 1 + max(0, cursor_sequence + 1),
                        offset=0,
                    )
                    batch = tuple(
                        event
                        for event in raw
                        if (event.tick, event.sequence)
                        > (cursor_tick, cursor_sequence)
                    )
                if not batch:
                    break
                for event in batch:
                    budget += 1
                    cursor_tick = event.tick
                    cursor_sequence = event.sequence
                    if _matches_filters(event):
                        collected.append(event)
                        if len(collected) >= limit + 1:
                            break
                else:
                    continue
                break
            if len(collected) < limit + 1 and budget >= max_budget:
                raise ValueError("observer_read_budget_exhausted")
            return tuple(collected)

        filtered: Sequence[WorldEvent]
        if list_events_keyset is None:
            filtered = await _exclusive_scan()
        else:
            kwargs: dict[str, object] = {
                "after_tick": after_tick,
                "after_sequence": after_sequence,
                "to_tick": to_tick,
                "limit": limit + 1,
            }
            try:
                filtered = await list_events_keyset(
                    run_id,
                    actor_id=actor_id,
                    event_type=event_type,
                    exclude_event_type=exclude_event_type,
                    exclude_event_types=excluded or None,
                    **kwargs,
                )
            except TypeError:
                # Never return unfiltered rows when exclude is required.
                if excluded:
                    filtered = await _exclusive_scan()
                else:
                    try:
                        filtered = await list_events_keyset(
                            run_id,
                            actor_id=actor_id,
                            event_type=event_type,
                            **kwargs,
                        )
                    except TypeError:
                        filtered = await list_events_keyset(run_id, **kwargs)
                    filtered = tuple(
                        event for event in filtered if _matches_filters(event)
                    )
        page = tuple(filtered[:limit])
        next_offset = None
        if len(filtered) > limit:
            next_offset = 0  # signal more pages; callers should use keyset cursor
        _LOGGER.debug(
            "replay_event_keyset_page run_id=%s after_tick=%s after_sequence=%s "
            "to_tick=%s limit=%s event_count=%s has_more=%s",
            run_id.value,
            after_tick,
            after_sequence,
            None if to_tick is None else to_tick.value,
            limit,
            len(page),
            len(filtered) > limit,
        )
        return ReplayEventPage(
            run_id=run_id,
            from_tick=Tick(after_tick),
            to_tick=to_tick,
            limit=limit,
            offset=0,
            events=page,
            next_offset=next_offset,
        )

    async def inspect_at_tick(
        self,
        request: ReplayRequest,
        *,
        agent_id: object | None = None,
    ) -> object:
        """Replay then project public inspection DTOs (never returns an engine).

        ``agent_id`` may be an ``AgentId`` or a stable string id so API
        composition roots need not import ``agents`` directly.
        """
        from agents.models import AgentId as AgentIdType
        from simulation.inspection import project_replay_for_inspection

        outcome = await self.replay(request)
        resolved_agent: AgentIdType | None = None
        if agent_id is not None:
            if type(agent_id) is AgentIdType:
                resolved_agent = agent_id
            elif type(agent_id) is str:
                resolved_agent = AgentIdType(agent_id)
            else:
                raise TypeError("agent_id must be AgentId, str, or None")
        return project_replay_for_inspection(outcome, agent_id=resolved_agent)

    async def read_commit_page(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        to_tick: Tick | None = None,
        limit: int = _DEFAULT_PAGE_SIZE,
    ) -> ReplayCommitPage:
        """Return a detached keyset page of tick commits (no live engine)."""
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        if type(from_tick) is not Tick:
            raise TypeError("from_tick must be Tick")
        if to_tick is not None and type(to_tick) is not Tick:
            raise TypeError("to_tick must be Tick or None")
        limit = _clamp_page_limit(limit)
        if hasattr(self._journal, "list_tick_commits_keyset"):
            page_list: list[TickCommit] = []
            first = await self._journal.get_tick_commit(run_id, from_tick)
            if first is not None and (
                to_tick is None or first.tick.value <= to_tick.value
            ):
                page_list.append(first)
            remaining = limit + 1 - len(page_list)
            if remaining > 0:
                page_list.extend(
                    await self._journal.list_tick_commits_keyset(
                        run_id,
                        after_tick=from_tick,
                        through_tick=to_tick,
                        limit=min(remaining, _MAX_PAGE_SIZE),
                    )
                )
            commits = tuple(page_list)
        else:
            commits = await self._journal.list_tick_commits(
                run_id, from_tick=from_tick, to_tick=to_tick
            )
        page = commits[:limit]
        next_from_tick: Tick | None = None
        if len(commits) > limit:
            next_from_tick = Tick(page[-1].tick.value + 1)
        _LOGGER.debug(
            "replay_commit_page run_id=%s from_tick=%s to_tick=%s "
            "limit=%s commit_count=%s next_from_tick=%s",
            run_id.value,
            from_tick.value,
            None if to_tick is None else to_tick.value,
            limit,
            len(page),
            None if next_from_tick is None else next_from_tick.value,
        )
        return ReplayCommitPage(
            run_id=run_id,
            from_tick=from_tick,
            to_tick=to_tick,
            commits=page,
            next_from_tick=next_from_tick,
        )

    async def head(self, run_id: RunId) -> DurableHead:
        """Resolve one detached durable head without restoring a scene."""
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        return await resolve_durable_head(self._runs, self._journal, run_id)

    async def read_verified_event_prefix(
        self,
        run_id: RunId,
        *,
        head: DurableHead,
        max_events: int,
    ) -> tuple[WorldEvent, ...]:
        """Read one bounded verified prefix anchored at a tick-zero bootstrap.

        The caller supplies the already-resolved durable head. Only a
        contiguous run with a verifiable tick-zero bootstrap is accepted; a
        fork or archive without that prefix fails closed with
        ``prefix_unavailable``.
        """

        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        if type(head) is not DurableHead or head.run_id != run_id:
            raise ValueError("prefix_head_invalid")
        if isinstance(max_events, bool) or type(max_events) is not int:
            raise ValueError("prefix_budget_invalid")
        if max_events < 0 or max_events > 100_000:
            raise ValueError("prefix_budget_invalid")
        if head.next_tick.value < 1:
            raise ValueError("prefix_unavailable")
        bootstrap = await self._journal.get_tick_commit(run_id, Tick(0))
        if (
            bootstrap is None
            or bootstrap.predecessor_commit_hash is not None
            or bootstrap.run_id != run_id
        ):
            raise ValueError("prefix_unavailable")
        counts = {"events": 0, "commits": 0, "commit_pages": 0}
        last_commits: list[TickCommit] = []
        events: list[WorldEvent] = []
        async for batch in self._iter_verified_batches(
            run_id,
            from_tick=Tick(0),
            through_tick=Tick(head.next_tick.value - 1),
            expected_predecessor=None,
            expected_revision=bootstrap.base_revision,
            counts=counts,
            last_commits=last_commits,
        ):
            if counts["events"] > max_events:
                raise ValueError("prefix_budget_exceeded")
            events.extend(batch.events)
        if last_commits and head.last_commit_hash != last_commits[-1].commit_hash:
            raise ValueError("prefix_head_mismatch")
        if len(events) > max_events:
            raise ValueError("prefix_budget_exceeded")
        _LOGGER.debug(
            "replay_verified_event_prefix run_id=%s events=%s commits=%s",
            run_id.value,
            len(events),
            counts["commits"],
        )
        return tuple(events)

    async def run_manifest(self, run_id: RunId) -> RunManifest | None:
        """Read detached run metadata without replaying objective history."""
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        return await self._runs.get_run(run_id)

    async def read_event(
        self, run_id: RunId, event_id: str, *, through_tick: Tick | None = None
    ) -> WorldEvent | None:
        """Return one run-scoped event by ID without scanning the journal."""
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        if not isinstance(event_id, str) or not event_id:
            raise ValueError("event_id must be a non-empty string")
        get_event_by_id = getattr(self._journal, "get_event_by_id", None)
        if get_event_by_id is not None:
            return cast(
                WorldEvent | None,
                await get_event_by_id(
                    run_id, event_id, through_tick=through_tick
                ),
            )
        after_tick = 0
        after_sequence = -1
        while True:
            page = await self.read_event_keyset_page(
                run_id,
                after_tick=after_tick,
                after_sequence=after_sequence,
                to_tick=through_tick,
                limit=_DEFAULT_PAGE_SIZE,
            )
            for event in page.events:
                if event.event_id.value == event_id:
                    return event
            if len(page.events) < page.limit:
                return None
            last = page.events[-1]
            after_tick = last.tick
            after_sequence = last.sequence

    def _supports_bounded_replay(self) -> bool:
        return (
            hasattr(self._journal, "get_latest_tick_commit")
            and hasattr(self._journal, "list_tick_commits_keyset")
            and hasattr(self._journal, "get_tick_commit")
            and hasattr(self._journal, "list_events_keyset")
        )

    async def _replay_bounded(
        self,
        request: ReplayRequest,
        *,
        manifest: RunManifest,
        snapshot: WorldSnapshot,
        target_tick: Tick,
        head_next: Tick,
    ) -> ReplayOutcome:
        run_id = request.run_id
        to_commit_tick = (
            None if target_tick.value == 0 else Tick(target_tick.value - 1)
        )
        started = time.perf_counter()
        counts = {"events": 0, "commits": 0, "commit_pages": 0}
        last_commits: list[TickCommit] = []
        batches = self._iter_verified_batches(
            run_id,
            from_tick=snapshot.next_tick,
            through_tick=to_commit_tick,
            expected_predecessor=snapshot.predecessor_commit_hash,
            expected_revision=snapshot.revision,
            counts=counts,
            last_commits=last_commits,
        )
        try:
            engine = await WorldEngine.restore_from_verified_batches(
                snapshot,
                batches=batches,
                committed_through_tick=to_commit_tick,
                skill_policy=request.skill_policy,
                skill_entity_ids=request.skill_entity_ids,
                skill_ledger=request.skill_ledger,
                skill_untargeted_request_ids=request.skill_untargeted_request_ids,
                teaching_policy=request.teaching_policy,
                teaching_entity_ids=request.teaching_entity_ids,
                teaching_offers=request.teaching_offers,
                production_catalog=request.production_catalog,
                environmental_dynamics=request.environmental_dynamics,
                supply_chains_active=getattr(
                    getattr(snapshot.config, "v4_capability_flags", None),
                    "supply_chains",
                    False,
                ),
                population_lifecycle=request.population_lifecycle,
                new_agent_initialization=request.new_agent_initialization,
                kinship_spec=request.kinship_spec,
                disease_mechanics=request.disease_mechanics,
                ecological_resources=request.ecological_resources,
                disasters=request.disasters,
            )
        except ValueError as exc:
            if str(exc) in {
                "disease_policy_mismatch",
                "ecology_policy_mismatch",
                "ecology_environment_mismatch",
                "disaster_policy_mismatch",
            }:
                _LOGGER.error(
                    "%s code=%s run_id=%s",
                    EngineDiagnosticCode.CHECKPOINT_CORRUPT.value,
                    str(exc),
                    run_id.value,
                )
                return self._failed(
                    run_id,
                    ReplayStatus.VERSION_INCOMPATIBLE,
                    target_tick,
                    snapshot_id=snapshot.snapshot_id,
                    snapshot_next_tick=snapshot.next_tick,
                    event_schema_version=manifest.event_schema_version,
                    projector_version=manifest.projector_version,
                    persistence_codec_version=manifest.persistence_codec_version,
                )
            _LOGGER.error(
                "%s code=bounded_restore_failed error=%s detail=%s run_id=%s "
                "target_tick=%s",
                EngineDiagnosticCode.PROJECTION_FAILED.value,
                type(exc).__name__,
                str(exc)[:200],
                run_id.value,
                target_tick.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.STREAM_DISCONTINUITY,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )
        except Exception as exc:
            _LOGGER.error(
                "%s code=bounded_restore_failed error=%s detail=%s run_id=%s "
                "target_tick=%s",
                EngineDiagnosticCode.PROJECTION_FAILED.value,
                type(exc).__name__,
                str(exc)[:200],
                run_id.value,
                target_tick.value,
            )
            return self._failed(
                run_id,
                ReplayStatus.STREAM_DISCONTINUITY,
                target_tick,
                snapshot_id=snapshot.snapshot_id,
                snapshot_next_tick=snapshot.next_tick,
                event_schema_version=manifest.event_schema_version,
                projector_version=manifest.projector_version,
                persistence_codec_version=manifest.persistence_codec_version,
            )
        disease_channel = getattr(snapshot, "disease_mechanics", None) is not None
        disease_policy_bound = engine._disease_mechanics is not None
        ecology_channel = getattr(snapshot, "ecological_resources", None) is not None
        ecology_policy_bound = engine._ecological_resources is not None
        disaster_channel = getattr(snapshot, "disaster_state", None) is not None
        disaster_policy_bound = engine._disasters is not None
        mode = (
            ReplayMode.CONTINUATION
            if target_tick == head_next
            and (not disease_channel or disease_policy_bound)
            and (not ecology_channel or ecology_policy_bound)
            and (not disaster_channel or disaster_policy_bound)
            else ReplayMode.READONLY
        )
        predecessor = (
            last_commits[-1].commit_hash
            if last_commits
            else snapshot.predecessor_commit_hash
        )
        _LOGGER.debug(
            "[simulation.replay] seek_snapshot_selected run_id=%s target_tick=%s "
            "snapshot_next_tick=%s fold_event_count=%s "
            "lifecycle_record_count=%s population_lifecycle=%s",
            run_id.value,
            target_tick.value,
            snapshot.next_tick.value,
            counts["events"],
            len(snapshot.lifecycle_records),
            "on" if request.population_lifecycle is not None else "off",
        )
        result = ReplayResult(
            run_id=run_id,
            status=ReplayStatus.OK,
            mode=mode,
            snapshot_id=snapshot.snapshot_id,
            snapshot_next_tick=snapshot.next_tick,
            target_tick=target_tick,
            events_applied=counts["events"],
            event_schema_version=manifest.event_schema_version,
            projector_version=manifest.projector_version,
            persistence_codec_version=manifest.persistence_codec_version,
        )
        duration_ms = (time.perf_counter() - started) * 1000.0
        _LOGGER.info(
            "%s run_id=%s target_tick=%s mode=%s events_applied=%s "
            "commits=%s commit_pages=%s replay_distance_ticks=%s "
            "duration_ms=%.3f",
            EngineDiagnosticCode.CHECKPOINT_RESTORE.value,
            run_id.value,
            target_tick.value,
            mode.value,
            counts["events"],
            counts["commits"],
            counts["commit_pages"],
            target_tick.value - snapshot.next_tick.value,
            duration_ms,
        )
        return ReplayOutcome(
            result=result,
            engine=engine,
            predecessor_commit_hash=predecessor,
        )

    async def _iter_verified_batches(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        through_tick: Tick | None,
        expected_predecessor: CommitHash | None,
        expected_revision: object,
        counts: dict[str, int],
        last_commits: list[TickCommit],
    ) -> AsyncIterator[VerifiedReplayBatch]:
        if through_tick is None:
            return
        expected_tick = from_tick
        predecessor = expected_predecessor
        revision = expected_revision
        if not (
            hasattr(self._journal, "list_tick_commits_keyset")
            and hasattr(self._journal, "list_events_keyset")
        ):
            async for batch in self._iter_verified_batches_per_tick(
                run_id,
                from_tick=from_tick,
                through_tick=through_tick,
                expected_predecessor=expected_predecessor,
                expected_revision=expected_revision,
                counts=counts,
                last_commits=last_commits,
            ):
                yield batch
            return

        commit_pages = self._iter_commit_pages(
            run_id,
            from_tick=from_tick,
            through_tick=through_tick,
            counts=counts,
        )
        async for commit_page in commit_pages:
            page_from = commit_page[0].tick
            page_through = commit_page[-1].tick
            event_iter = self._iter_event_range(
                run_id, from_tick=page_from, through_tick=page_through
            )
            current = await anext(event_iter, None)
            try:
                for commit in commit_page:
                    if commit.run_id != run_id:
                        raise PersistenceSerializationError(
                            "run_id_mismatch", "$.run_id"
                        )
                    if commit.tick != expected_tick:
                        raise PersistenceSerializationError(
                            "commit_chain_gap", "$.tick"
                        )
                    if commit.predecessor_commit_hash != predecessor:
                        raise PersistenceSerializationError(
                            "predecessor_mismatch", "$.predecessor_commit_hash"
                        )
                    if commit.base_revision != revision:
                        raise PersistenceSerializationError(
                            "revision_mismatch", "$.revision"
                        )
                    verifier = StreamedTickCommitVerifier(commit)
                    events: list[WorldEvent] = []
                    while (
                        current is not None
                        and current.tick <= commit.tick.value
                    ):
                        if current.tick != commit.tick.value:
                            raise PersistenceSerializationError(
                                "event_tick_mismatch", "$.events"
                            )
                        verifier.feed(current)
                        events.append(current)
                        current = await anext(event_iter, None)
                    verifier.finish()
                    batch = VerifiedReplayBatch(
                        run_id=run_id,
                        tick=commit.tick,
                        commit=commit,
                        events=tuple(events),
                        tick_complete=True,
                    )
                    counts["events"] += len(batch.events)
                    counts["commits"] += 1
                    last_commits[:] = [commit]
                    predecessor = commit.commit_hash
                    revision = commit.resulting_revision
                    expected_tick = Tick(expected_tick.value + 1)
                    yield batch
                if current is not None:
                    raise PersistenceSerializationError(
                        "event_outside_coverage", "$.events"
                    )
            finally:
                await event_iter.aclose()
        if expected_tick != Tick(through_tick.value + 1):
            raise PersistenceSerializationError("commit_chain_gap", "$.tick")

    async def _iter_verified_batches_per_tick(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        through_tick: Tick,
        expected_predecessor: CommitHash | None,
        expected_revision: object,
        counts: dict[str, int],
        last_commits: list[TickCommit],
    ) -> AsyncIterator[VerifiedReplayBatch]:
        """Legacy adapter path: one event page stream per tick."""
        expected_tick = from_tick
        predecessor = expected_predecessor
        revision = expected_revision
        async for commit in self._iter_commit_range(
            run_id,
            from_tick=from_tick,
            through_tick=through_tick,
            counts=counts,
        ):
            if commit.run_id != run_id:
                raise PersistenceSerializationError("run_id_mismatch", "$.run_id")
            if commit.tick != expected_tick:
                raise PersistenceSerializationError("commit_chain_gap", "$.tick")
            if commit.predecessor_commit_hash != predecessor:
                raise PersistenceSerializationError(
                    "predecessor_mismatch", "$.predecessor_commit_hash"
                )
            if commit.base_revision != revision:
                raise PersistenceSerializationError("revision_mismatch", "$.revision")
            verifier = StreamedTickCommitVerifier(commit)
            events: list[WorldEvent] = []
            async for page in self._iter_tick_event_pages(run_id, commit.tick):
                for event in page:
                    verifier.feed(event)
                    events.append(event)
            verifier.finish()
            batch = VerifiedReplayBatch(
                run_id=run_id,
                tick=commit.tick,
                commit=commit,
                events=tuple(events),
                tick_complete=True,
            )
            counts["events"] += len(batch.events)
            counts["commits"] += 1
            last_commits[:] = [commit]
            predecessor = commit.commit_hash
            revision = commit.resulting_revision
            expected_tick = Tick(expected_tick.value + 1)
            yield batch
        if expected_tick != Tick(through_tick.value + 1):
            raise PersistenceSerializationError("commit_chain_gap", "$.tick")

    async def _iter_commit_pages(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        through_tick: Tick,
        counts: dict[str, int],
        page_limit: int = _DEFAULT_PAGE_SIZE,
    ) -> AsyncIterator[tuple[TickCommit, ...]]:
        """Yield bounded ascending commit pages, including the first commit."""
        first = await self._journal.get_tick_commit(run_id, from_tick)
        if first is not None and first.tick.value <= through_tick.value:
            yield (first,)
            cursor = first.tick
        else:
            cursor = from_tick
        while cursor.value < through_tick.value:
            counts["commit_pages"] += 1
            page = await self._journal.list_tick_commits_keyset(  # type: ignore[attr-defined]
                run_id,
                after_tick=cursor,
                through_tick=through_tick,
                limit=min(page_limit, _MAX_PAGE_SIZE),
            )
            if not page:
                return
            yield tuple(page)
            cursor = page[-1].tick

    async def _iter_event_range(
        self, run_id: RunId, *, from_tick: Tick, through_tick: Tick
    ) -> AsyncGenerator[WorldEvent, None]:
        """Stream the ordered events inside one inclusive commit-page range."""
        keyset = getattr(self._journal, "list_events_keyset", None)
        if keyset is None:
            raise PersistenceSerializationError(
                "keyset_unavailable", "$.events"
            )
        limit = min(_DEFAULT_PAGE_SIZE, _MAX_PAGE_SIZE)
        after_tick = from_tick.value
        after_sequence = -1
        while True:
            page = await keyset(
                run_id,
                after_tick=after_tick,
                after_sequence=after_sequence,
                to_tick=through_tick,
                limit=limit,
            )
            if not page:
                return
            for event in page:
                if not from_tick.value <= event.tick <= through_tick.value:
                    raise PersistenceSerializationError(
                        "event_outside_coverage", "$.events"
                    )
                yield event
            last = page[-1]
            if last.tick == after_tick and last.sequence == after_sequence:
                raise PersistenceSerializationError(
                    "nonprogressing_event_cursor", "$.events"
                )
            after_tick = last.tick
            after_sequence = last.sequence
            if len(page) < limit:
                return

    async def _iter_commit_range(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        through_tick: Tick,
        counts: dict[str, int],
        page_limit: int = _DEFAULT_PAGE_SIZE,
    ) -> AsyncIterator[TickCommit]:
        first = await self._journal.get_tick_commit(run_id, from_tick)
        if first is not None and first.tick.value <= through_tick.value:
            yield first
        cursor = from_tick
        while cursor.value < through_tick.value:
            counts["commit_pages"] += 1
            page = await self._journal.list_tick_commits_keyset(  # type: ignore[attr-defined]
                run_id,
                after_tick=cursor,
                through_tick=through_tick,
                limit=min(page_limit, _MAX_PAGE_SIZE),
            )
            if not page:
                return
            for commit in page:
                if commit.tick.value <= through_tick.value:
                    yield commit
            cursor = page[-1].tick

    async def _iter_tick_event_pages(
        self, run_id: RunId, tick: Tick
    ) -> AsyncIterator[tuple[WorldEvent, ...]]:
        limit = min(_DEFAULT_PAGE_SIZE, _MAX_PAGE_SIZE)
        keyset = getattr(self._journal, "list_events_keyset", None)
        if keyset is not None:
            after_tick = tick.value
            after_sequence = -1
            while True:
                page = await keyset(
                    run_id,
                    after_tick=after_tick,
                    after_sequence=after_sequence,
                    to_tick=tick,
                    limit=limit,
                )
                selected = tuple(
                    event for event in page if event.tick == tick.value
                )
                if not selected:
                    return
                yield selected
                last = selected[-1]
                after_tick = last.tick
                after_sequence = last.sequence
                if len(selected) < limit:
                    return
        offset = 0
        while True:
            page = await self._journal.list_events(
                run_id,
                from_tick=tick,
                to_tick=tick,
                limit=limit,
                offset=offset,
            )
            if not page:
                return
            yield page
            if len(page) < limit:
                return
            offset += len(page)

    async def _durable_head_next_tick(self, run_id: RunId) -> Tick:
        if hasattr(self._journal, "get_latest_tick_commit"):
            latest = await self._journal.get_latest_tick_commit(
                run_id
            )
            return Tick(0) if latest is None else Tick(latest.tick.value + 1)
        commits = await self._journal.list_tick_commits(
            run_id, from_tick=Tick(0), to_tick=None
        )
        if not commits:
            return Tick(0)
        return Tick(commits[-1].tick.value + 1)

    def _failed(
        self,
        run_id: RunId,
        status: ReplayStatus,
        target_tick: Tick | None,
        *,
        snapshot_id: SnapshotId | None = None,
        snapshot_next_tick: Tick | None = None,
        event_schema_version: int = EVENT_SCHEMA_VERSION,
        projector_version: str = PROJECTOR_VERSION,
        persistence_codec_version: str = PERSISTENCE_CODEC_VERSION,
    ) -> ReplayOutcome:
        return ReplayOutcome(
            result=ReplayResult(
                run_id=run_id,
                status=status,
                mode=ReplayMode.READONLY,
                snapshot_id=snapshot_id,
                snapshot_next_tick=snapshot_next_tick,
                target_tick=target_tick,
                events_applied=0,
                event_schema_version=event_schema_version,
                projector_version=projector_version,
                persistence_codec_version=persistence_codec_version,
            ),
            engine=None,
            predecessor_commit_hash=None,
        )


def _event_matches_actor(event: WorldEvent, actor_id: str) -> bool:
    actor = None if event.actor_id is None else event.actor_id.value
    target = None if event.target_id is None else event.target_id.value
    return actor == actor_id or target == actor_id


def _versions_compatible(
    *,
    event_schema_version: int,
    projector_version: str,
    persistence_codec_version: str,
    derivation_version: str,
) -> bool:
    if event_schema_version not in ACCEPTED_EVENT_SCHEMA_VERSIONS:
        return False
    if projector_version not in ACCEPTED_PROJECTOR_VERSIONS:
        return False
    if persistence_codec_version not in ACCEPTED_PERSISTENCE_CODEC_VERSIONS:
        return False
    if derivation_version not in {DERIVATION_VERSION, "v1", "v2", "v3"}:
        return False
    return schema_projector_compatible(
        event_schema_version=event_schema_version,
        projector_version=projector_version,
    )


def _snapshot_matches_manifest(snapshot: WorldSnapshot, manifest: RunManifest) -> bool:
    return (
        snapshot.event_schema_version == manifest.event_schema_version
        and snapshot.projector_version == manifest.projector_version
        and snapshot.persistence_codec_version == manifest.persistence_codec_version
        and snapshot.derivation_version == manifest.derivation_version
        and snapshot.run_id == manifest.run_id
        and snapshot.world_id == manifest.world_id
        and snapshot.seed == manifest.seed
        and snapshot.config == manifest.config
    )


def _commits_cover_range(
    commits: tuple[TickCommit, ...],
    from_tick: Tick,
    to_tick: Tick | None,
) -> bool:
    if to_tick is None:
        return len(commits) == 0
    expected = to_tick.value - from_tick.value + 1
    if expected < 0:
        return False
    if len(commits) != expected:
        return False
    for index, commit in enumerate(commits):
        if commit.tick.value != from_tick.value + index:
            return False
    return True


def _events_match_commits(
    events: tuple[WorldEvent, ...], commits: tuple[TickCommit, ...]
) -> bool:
    by_tick: dict[int, int] = {}
    for event in events:
        by_tick[event.tick] = by_tick.get(event.tick, 0) + 1
    for commit in commits:
        count = by_tick.get(commit.tick.value, 0)
        if count != commit.event_count:
            return False
        by_tick.pop(commit.tick.value, None)
    return not by_tick

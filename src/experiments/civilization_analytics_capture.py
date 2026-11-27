"""Opt-in civilization-analytics capture over one ordinary finalized run.

Trusted experiments wrapper only. Capture installs detached observational
sinks on a fresh runner, never adds a runner-config sibling, command, stop
selector, arbiter, or world hook, and never feeds analytical IDs back into
execution. Raw message/belief bodies are never retained: only closed typed
receipt fields required by the downstream alignment stage are copied.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Final, Literal

from experiments.civilization_benchmark_execution import (
    execute_stepped_benchmark_runner,
)
from experiments.cultural_evidence import install_cultural_recorder
from experiments.cultural_metric_artifacts import CulturalCaptureOptions
from simulation.civilization_boundaries import (
    CivilizationBoundaryInput,
    CivilizationJourneyFact,
)
from simulation.cultural_evidence import CulturalBoundaryExport
from simulation.institution_networks_evidence import (
    InstitutionNetworkBoundaryFacts,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerStopReasonCode,
    is_failure_stop_reason,
)
from world.events import (
    AgentCreated,
    Asked,
    ExchangeCompleted,
    Given,
    Helped,
    JourneyArrived,
    Talked,
    Told,
)

__all__ = [
    "CIVILIZATION_ANALYTICS_POLICY_VERSION",
    "CIVILIZATION_ANALYTICS_WINDOW_TICKS",
    "MAX_CIVILIZATION_ANALYTICS_HORIZON",
    "MAX_CIVILIZATION_ANALYTICS_REGIONS",
    "MAX_CIVILIZATION_ANALYTICS_ROWS",
    "MIN_CIVILIZATION_ANALYTICS_HORIZON",
    "MIN_CIVILIZATION_ANALYTICS_REGIONS",
    "CivilizationAnalyticsBody",
    "CivilizationAnalyticsCaptureResult",
    "CivilizationAnalyticsCompletedHarvest",
    "CivilizationAnalyticsEvent",
    "CivilizationAnalyticsJourney",
    "CivilizationAnalyticsPhysicalBoundary",
    "CivilizationAnalyticsStudy",
    "run_with_civilization_analytics_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.civilization_analytics_capture"
)

CIVILIZATION_ANALYTICS_POLICY_VERSION: Final[str] = "civilization-analytics-policy-v1"
CIVILIZATION_ANALYTICS_WINDOW_TICKS: Final[int] = 32
MIN_CIVILIZATION_ANALYTICS_HORIZON: Final[int] = 32
MAX_CIVILIZATION_ANALYTICS_HORIZON: Final[int] = 512
MIN_CIVILIZATION_ANALYTICS_REGIONS: Final[int] = 2
MAX_CIVILIZATION_ANALYTICS_REGIONS: Final[int] = 32
MAX_CIVILIZATION_ANALYTICS_ROWS: Final[int] = 65_536
_MAX_CULTURAL_FRAMES: Final[int] = 513
_MAX_CULTURAL_ROWS: Final[int] = 32_768

CaptureStatus = Literal["off", "complete", "partial", "unavailable"]

_EVENT_DETAILS: Final[tuple[type[object], ...]] = (
    Talked,
    Asked,
    Told,
    Helped,
    Given,
    JourneyArrived,
    ExchangeCompleted,
    AgentCreated,
)


def _stable(name: str, value: object, code: str) -> str:
    from world.identifiers import require_stable_id

    try:
        return require_stable_id(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationAnalyticsCaptureError(code) from exc


def _tick(name: str, value: object, code: str) -> int:
    from world.identifiers import require_exact_nonneg_int

    try:
        return require_exact_nonneg_int(name, value)
    except (TypeError, ValueError) as exc:
        raise CivilizationAnalyticsCaptureError(code) from exc


class CivilizationAnalyticsCaptureError(ValueError):
    """Fail-closed capture contract violation with a stable reason code."""

    def __init__(self, code: str) -> None:
        self.reason_code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsStudy:
    """Declared study scope; validated before any sink is installed."""

    study_id: str
    region_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "study_id",
            _stable(
                "study_id", self.study_id, "civilization_analytics_invalid_study"
            ),
        )
        raw = tuple(self.region_ids)
        regions: list[str] = []
        for item in raw:
            regions.append(
                _stable(
                    "region_id", item, "civilization_analytics_invalid_study"
                )
            )
        if not (
            MIN_CIVILIZATION_ANALYTICS_REGIONS
            <= len(regions)
            <= MAX_CIVILIZATION_ANALYTICS_REGIONS
        ):
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid_study"
            )
        if len(set(regions)) != len(regions):
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid_study"
            )
        object.__setattr__(self, "region_ids", tuple(sorted(regions)))


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsBody:
    """One body binding needed for member attribution at a cutoff."""

    body_id: str
    owner_id: str | None
    location_id: str
    living: bool

    def __post_init__(self) -> None:
        for name in ("body_id", "location_id"):
            object.__setattr__(
                self,
                name,
                _stable(name, getattr(self, name), "civilization_analytics_invalid"),
            )
        if self.owner_id is not None:
            object.__setattr__(
                self,
                "owner_id",
                _stable(
                    "owner_id", self.owner_id, "civilization_analytics_invalid"
                ),
            )
        if type(self.living) is not bool:
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid"
            )


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsJourney:
    """One in-transit participant set at a cutoff."""

    journey_id: str
    participant_body_ids: tuple[str, ...]
    destination_region_id: str | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "journey_id",
            _stable(
                "journey_id", self.journey_id, "civilization_analytics_invalid"
            ),
        )
        participants = tuple(
            _stable(
                "participant_body_id",
                item,
                "civilization_analytics_invalid",
            )
            for item in self.participant_body_ids
        )
        if not participants or len(set(participants)) != len(participants):
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid"
            )
        object.__setattr__(self, "participant_body_ids", participants)
        if self.destination_region_id is not None:
            object.__setattr__(
                self,
                "destination_region_id",
                _stable(
                    "destination_region_id",
                    self.destination_region_id,
                    "civilization_analytics_invalid",
                ),
            )


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsPhysicalBoundary:
    """Narrow physical facts retained from one finalized boundary."""

    boundary_tick: int
    revision: int
    bodies: tuple[CivilizationAnalyticsBody, ...]
    journeys: tuple[CivilizationAnalyticsJourney, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "boundary_tick",
            _tick(
                "boundary_tick",
                self.boundary_tick,
                "civilization_analytics_invalid",
            ),
        )
        object.__setattr__(
            self,
            "revision",
            _tick("revision", self.revision, "civilization_analytics_invalid"),
        )
        if len({row.body_id for row in self.bodies}) != len(self.bodies):
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid"
            )
        if len({row.journey_id for row in self.journeys}) != len(self.journeys):
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid"
            )


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsEvent:
    """Closed typed receipt for one committed event used by alignment."""

    event_id: str
    tick: int
    sequence: int
    revision: int
    kind: str
    actor_id: str | None
    target_id: str | None
    payload: tuple[tuple[str, object], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "event_id",
            _stable("event_id", self.event_id, "civilization_analytics_invalid"),
        )
        for name in ("tick", "sequence", "revision"):
            object.__setattr__(
                self,
                name,
                _tick(name, getattr(self, name), "civilization_analytics_invalid"),
            )
        object.__setattr__(
            self, "kind", _stable("kind", self.kind, "civilization_analytics_invalid")
        )
        for name in ("actor_id", "target_id"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(
                    self,
                    name,
                    _stable(name, value, "civilization_analytics_invalid"),
                )
        object.__setattr__(self, "payload", tuple(self.payload))

    def get(self, key: str) -> object | None:
        for name, value in self.payload:
            if name == key:
                return value
        return None


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsCompletedHarvest:
    """Sealed detached input for alignment after successful science."""

    run_id: str
    study_id: str
    study_region_ids: tuple[str, ...]
    policy_version: str
    config_fingerprint: str
    ticks_committed: int
    stop_reason: str
    physical_boundaries: tuple[CivilizationAnalyticsPhysicalBoundary, ...]
    cultural_frames: tuple[CulturalBoundaryExport, ...]
    institution_boundaries: tuple[InstitutionNetworkBoundaryFacts, ...]
    events: tuple[CivilizationAnalyticsEvent, ...]
    location_regions: tuple[tuple[str, str], ...] = ()
    initial_lifecycle: tuple[tuple[str, str, int, str], ...] = ()
    coverage_status: CaptureStatus = "complete"
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if self.policy_version != CIVILIZATION_ANALYTICS_POLICY_VERSION:
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid"
            )
        object.__setattr__(
            self,
            "run_id",
            _stable("run_id", self.run_id, "civilization_analytics_invalid"),
        )
        object.__setattr__(
            self,
            "study_id",
            _stable("study_id", self.study_id, "civilization_analytics_invalid"),
        )
        object.__setattr__(
            self,
            "ticks_committed",
            _tick(
                "ticks_committed",
                self.ticks_committed,
                "civilization_analytics_invalid",
            ),
        )
        ticks = [row.boundary_tick for row in self.physical_boundaries]
        if ticks != sorted(set(ticks)):
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid"
            )
        if len({row.event_id for row in self.events}) != len(self.events):
            raise CivilizationAnalyticsCaptureError(
                "civilization_analytics_invalid"
            )


@dataclass
class _CaptureState:
    reason: str | None = None
    institutions: list[InstitutionNetworkBoundaryFacts] = field(
        default_factory=list
    )
    events: list[CivilizationAnalyticsEvent] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsCaptureResult:
    """Unchanged scientific result plus closed capture status and harvest."""

    result: object
    status: CaptureStatus
    reason_code: str | None = None
    harvest: CivilizationAnalyticsCompletedHarvest | None = None


def _narrow_journey(row: CivilizationJourneyFact) -> CivilizationAnalyticsJourney:
    return CivilizationAnalyticsJourney(
        journey_id=row.journey_id,
        participant_body_ids=tuple(row.participant_body_ids),
        destination_region_id=row.destination_region_id,
    )


def _narrow_boundary(
    boundary: CivilizationBoundaryInput,
) -> CivilizationAnalyticsPhysicalBoundary:
    tick = boundary.cursor.boundary_tick
    if tick is None:
        raise CivilizationAnalyticsCaptureError("civilization_analytics_invalid")
    return CivilizationAnalyticsPhysicalBoundary(
        boundary_tick=tick,
        revision=boundary.cursor.revision,
        bodies=tuple(
            CivilizationAnalyticsBody(
                body_id=row.body_id,
                owner_id=row.owner_id,
                location_id=row.location_id,
                living=row.living,
            )
            for row in boundary.bodies
        ),
        journeys=tuple(_narrow_journey(row) for row in boundary.journeys),
    )


def _payload_for(details: object) -> tuple[tuple[str, object], ...]:
    if type(details) is Talked or type(details) is Asked or type(details) is Told:
        recipient = getattr(details, "recipient_id", None)
        return (
            ("recipient_id", getattr(recipient, "value", None)),
            (
                "communication_id",
                getattr(details.utterance.declared.communication_id, "value", None),
            ),
        )
    if type(details) is Helped:
        return (("target_id", getattr(details.target_id, "value", None)),)
    if type(details) is Given:
        return (
            ("recipient_id", details.recipient_id.value),
            ("item_id", details.item_id.value),
        )
    if type(details) is JourneyArrived:
        return (
            (
                "destination_location_id",
                details.destination_location_id.value,
            ),
            (
                "participant_body_ids",
                tuple(item.value for item in details.participant_body_ids),
            ),
        )
    if type(details) is ExchangeCompleted:
        return (
            ("counterparty_id", details.counterparty_id.value),
            ("give_item_kinds", tuple(details.give_item_kinds)),
            ("take_item_kinds", tuple(details.take_item_kinds)),
        )
    if type(details) is AgentCreated:
        return (
            ("body_id", details.body_id.value),
            ("agent_id", details.agent_id),
            ("generation_index", details.generation_index),
            ("cohort_id", details.cohort_id),
        )
    return ()


def _narrow_events(records: tuple[object, ...], *, run_id: str) -> tuple[
    tuple[CivilizationAnalyticsEvent, ...], str | None
]:
    events: list[CivilizationAnalyticsEvent] = []
    seen: set[str] = set()
    for record in records:
        event = getattr(record, "event", None)
        if event is None:
            return (), "event_shape_invalid"
        if event.run_id != run_id:
            return (), "run_mismatch"
        if event.event_id.value in seen:
            return (), "duplicate_event"
        seen.add(event.event_id.value)
        details = event.details
        if type(details) not in _EVENT_DETAILS:
            continue
        actor_id = getattr(event.actor_id, "value", None)
        target_id = getattr(event.target_id, "value", None)
        events.append(
            CivilizationAnalyticsEvent(
                event_id=event.event_id.value,
                tick=event.tick,
                sequence=event.sequence,
                revision=event.resulting_revision.value,
                kind=details.kind,
                actor_id=actor_id,
                target_id=target_id,
                payload=_payload_for(details),
            )
        )
    events.sort(key=lambda row: (row.tick, row.sequence))
    return tuple(events), None


class _PhysicalSink:
    """Collect only the narrow physical facts allowed by the study."""

    __slots__ = ("boundaries", "limit", "sealed")

    def __init__(self, *, limit: int) -> None:
        self.boundaries: list[CivilizationAnalyticsPhysicalBoundary] = []
        self.limit = limit
        self.sealed = False

    def wants_events(self) -> bool:
        # The coordinator only publishes a boundary when the sink accepts the
        # accompanying batch. Event bodies are not retained here; alignment
        # consumes the separately verified typed receipts.
        return True

    def wants_boundary(self, boundary_tick: int) -> bool:
        return not self.sealed

    def capture_events(self, batch: object) -> bool:
        return True

    def capture_boundary(self, boundary: CivilizationBoundaryInput) -> bool:
        if self.sealed:
            return False
        if len(self.boundaries) >= self.limit:
            self.sealed = True
            _LOG.warning(
                "civilization_analytics_physical_sealed reason=row_cap boundaries=%s",
                len(self.boundaries),
            )
            return False
        self.boundaries.append(_narrow_boundary(boundary))
        _LOG.debug(
            "civilization_analytics_boundary_captured tick=%s bodies=%s journeys=%s",
            self.boundaries[-1].boundary_tick,
            len(self.boundaries[-1].bodies),
            len(self.boundaries[-1].journeys),
        )
        return True

    def take(self) -> tuple[CivilizationAnalyticsPhysicalBoundary, ...]:
        return tuple(sorted(self.boundaries, key=lambda row: row.boundary_tick))


def _study_regions(
    runner: SimulationRunner, study: CivilizationAnalyticsStudy
) -> str | None:
    regions = runner.config.regions_migration
    configured = (
        {region.region_id for region in regions.regions}
        if regions is not None
        else set()
    )
    if not configured:
        return "regions_required"
    if any(region_id not in configured for region_id in study.region_ids):
        raise CivilizationAnalyticsCaptureError("unknown_region")
    return None


def _capture_supported(
    runner: SimulationRunner, study: CivilizationAnalyticsStudy
) -> tuple[bool, str | None]:
    max_ticks = runner.config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < MIN_CIVILIZATION_ANALYTICS_HORIZON
        or max_ticks > MAX_CIVILIZATION_ANALYTICS_HORIZON
    ):
        return False, "horizon_unsupported"
    flags = getattr(runner.config, "v4_capability_flags", None)
    if flags is None or not bool(getattr(flags, "organizations", False)):
        return False, "organizations_required"
    region_reason = _study_regions(runner, study)
    if region_reason is not None:
        return False, region_reason
    if runner.export_civilization_capture_status() is not None:
        return False, "civilization_sink_present"
    cultural_status = runner.export_cultural_capture_status()
    if cultural_status.active or cultural_status.failed:
        return False, "cultural_sink_present"
    return True, None


async def run_with_civilization_analytics_capture(
    runner: SimulationRunner, *, study: CivilizationAnalyticsStudy | None = None
) -> CivilizationAnalyticsCaptureResult:
    """Run one fresh simulation with optional bounded analytical capture."""

    from simulation.runner_serialization import runner_config_fingerprint

    if type(runner) is not SimulationRunner:
        raise TypeError("runner must be SimulationRunner")
    if study is not None and type(study) is not CivilizationAnalyticsStudy:
        raise TypeError("study must be CivilizationAnalyticsStudy or None")

    max_ticks = runner.config.stop_policy.max_ticks
    if study is None:
        result = await runner.run()
        _LOG.debug(
            "civilization_analytics_capture_off run_id=%s",
            getattr(getattr(result, "run_id", None), "value", None),
        )
        return CivilizationAnalyticsCaptureResult(result=result, status="off")

    if runner.ticks_committed != 0 or runner.engine.tick.value != 0:
        raise CivilizationAnalyticsCaptureError("pre_start_required")
    if runner.engine.history_length != 0:
        raise CivilizationAnalyticsCaptureError("history_not_empty")

    supported, reason = _capture_supported(runner, study)
    if not supported:
        result = await runner.run()
        _LOG.info(
            "civilization_analytics_capture_unavailable run_id=%s reason=%s",
            getattr(getattr(result, "run_id", None), "value", None),
            reason,
        )
        return CivilizationAnalyticsCaptureResult(
            result=result, status="unavailable", reason_code=reason
        )

    sink = _PhysicalSink(limit=max_ticks + 1)
    runner.set_civilization_boundary_sink(sink)
    recorder = install_cultural_recorder(
        runner,
        CulturalCaptureOptions(
            enabled=True,
            max_frames=_MAX_CULTURAL_FRAMES,
            max_rows=_MAX_CULTURAL_ROWS,
            spool=None,
        ),
    )
    if recorder is None:  # pragma: no cover - defensive
        raise CivilizationAnalyticsCaptureError("cultural_sink_unavailable")

    state = _CaptureState()

    async def _observe(runner_: SimulationRunner, receipt: object | None) -> None:
        boundary = runner_.ticks_committed
        if receipt is not None:
            event = getattr(receipt, "event", None)
            del event
        tick_result = runner_.engine.last_tick_result
        if boundary > 0:
            if tick_result is None:
                state.reason = state.reason or "batch_missing"
                return
            if tick_result.tick.value + 1 != boundary:
                state.reason = state.reason or "batch_tick_mismatch"
                return
            if runner_.ticks_committed != boundary:
                state.reason = state.reason or "batch_tick_mismatch"
                return
            narrowed, event_reason = _narrow_events(
                tuple(tick_result.events), run_id=runner_.run_id.value
            )
            if event_reason is not None:
                state.reason = state.reason or event_reason
                return
            state.events.extend(narrowed)
        else:
            if tick_result is not None:
                state.reason = state.reason or "batch_unexpected"
                return

        if boundary % CIVILIZATION_ANALYTICS_WINDOW_TICKS != 0:
            return
        facts = await runner_.export_institution_network_boundary()
        if type(facts) is not InstitutionNetworkBoundaryFacts:
            state.reason = state.reason or "institution_export_unavailable"
            return
        if facts.boundary_tick != boundary:
            state.reason = state.reason or "batch_tick_mismatch"
            return
        state.institutions.append(facts)

    execution = await execute_stepped_benchmark_runner(
        runner, boundary_observer=_observe
    )
    result = execution.result
    stopped = getattr(result, "stop_reason", None)
    if type(stopped) is not RunnerStopReasonCode:
        stopped = None
    failed = execution.attempt_receipts and any(
        getattr(receipt, "status", None) is not None
        and getattr(receipt.status, "value", "") == "aborted"
        for receipt in execution.attempt_receipts
    )
    if failed or (stopped is not None and is_failure_stop_reason(stopped)):
        _LOG.info(
            "civilization_analytics_capture_aborted run_id=%s stop=%s",
            result.run_id.value,
            getattr(stopped, "value", None),
        )
        return CivilizationAnalyticsCaptureResult(
            result=result, status="unavailable", reason_code="scientific_abort"
        )

    cultural = recorder.result()
    if cultural.capture_status.failed:
        state.reason = state.reason or "cultural_capture_failed"

    physical = sink.take()
    expected_ticks = list(range(0, result.ticks_committed + 1))
    actual_ticks = [row.boundary_tick for row in physical]
    if actual_ticks != expected_ticks:
        state.reason = state.reason or "boundary_sequence_gap"
    if not physical:
        return CivilizationAnalyticsCaptureResult(
            result=result,
            status="unavailable",
            reason_code=state.reason or "baseline_missing",
        )

    # Every complete study window needs a physical endpoint and both
    # institutions and culture at each 32-tick cutoff. Observed emptiness is
    # still complete when the producers report observed coverage.
    cutoff_ticks = set(
        range(
            0,
            result.ticks_committed + 1,
            CIVILIZATION_ANALYTICS_WINDOW_TICKS,
        )
    )
    institution_ticks = {
        facts.boundary_tick for facts in state.institutions
    }
    cultural_ticks = {frame.boundary_tick for frame in cultural.frames}
    if not cutoff_ticks <= institution_ticks:
        state.reason = state.reason or "institution_gap"
    if not cutoff_ticks <= cultural_ticks:
        state.reason = state.reason or "cultural_gap"

    harvest = CivilizationAnalyticsCompletedHarvest(
        run_id=result.run_id.value,
        study_id=study.study_id,
        study_region_ids=study.region_ids,
        policy_version=CIVILIZATION_ANALYTICS_POLICY_VERSION,
        config_fingerprint=runner_config_fingerprint(runner.config),
        ticks_committed=result.ticks_committed,
        stop_reason=stopped.value if stopped is not None else "unknown",
        physical_boundaries=physical,
        cultural_frames=cultural.frames,
        institution_boundaries=tuple(
            sorted(state.institutions, key=lambda row: row.boundary_tick)
        ),
        events=tuple(sorted(state.events, key=lambda row: (row.tick, row.sequence))),
        location_regions=tuple(
            sorted(
                (row.location_id.value, row.region_id)
                for row in (
                    runner.config.regions_migration.location_regions
                    if runner.config.regions_migration is not None
                    else ()
                )
            )
        ),
        initial_lifecycle=tuple(
            sorted(
                (
                    getattr(getattr(record, "body_id", None), "value", ""),
                    getattr(record, "agent_id", ""),
                    getattr(record, "generation_index", 0),
                    getattr(record, "cohort_id", ""),
                )
                for record in runner.export_initial_lifecycle_records()
                if getattr(record, "body_id", None) is not None
            )
        ),
        coverage_status="partial" if state.reason else "complete",
        reason_code=state.reason,
    )

    status: CaptureStatus = "complete" if not state.reason else "partial"
    _LOG.info(
        "civilization_analytics_capture_complete run_id=%s study=%s status=%s "
        "boundaries=%s events=%s cultural_frames=%s institutions=%s reason=%s",
        result.run_id.value,
        study.study_id,
        status,
        len(physical),
        len(harvest.events),
        len(cultural.frames),
        len(harvest.institution_boundaries),
        state.reason,
    )
    return CivilizationAnalyticsCaptureResult(
        result=result,
        status=status,
        reason_code=state.reason,
        harvest=harvest,
    )

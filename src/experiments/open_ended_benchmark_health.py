"""Abstract epidemic and medical-learning cases for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    fact_bool,
    fact_sequence,
    receipt,
    unavailable,
)
from experiments.open_ended_benchmark_evidence import OpenEndedObservation
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedExecutionPolicy,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case
from world.models import AgentBody, Location, Weather

if TYPE_CHECKING:
    from experiments.open_ended_benchmark_execution import CaseDriver
    from simulation.runner_models import SimulationRunnerConfig

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_health"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _epidemic_replay(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    transitions = fact_sequence(observation, "health.objective_transitions")
    replay = fact_bool(observation, "health.replay_verified")
    passed = bool(transitions) and replay
    return receipt(
        "epidemic-visibility-replay",
        observation,
        passed=passed,
        reason_code="net_transitions_replayed"
        if passed
        else "replay_or_transition_missing",
        source_kind=OpenEndedSourceKind.REPLAY,
        reference_id="disease-replay",
        count=len(transitions),
        denominator=max(1, len(transitions)),
    )


def _epidemic_cues(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    cues = fact_sequence(observation, "health.owner_cues")
    invalid = fact_bool(observation, "health.invalid_cue_access")
    passed = bool(cues) and not invalid
    return receipt(
        "epidemic-visibility-owner-cues",
        observation,
        passed=passed,
        reason_code="owner_valid_cues" if passed else "cue_access_invalid",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="owner-observation",
    )


def _epidemic_hidden(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    distinguishable = fact_bool(observation, "health.hidden_state_distinguishable")
    return receipt(
        "epidemic-visibility-hidden-state-isolation",
        observation,
        passed=not distinguishable,
        reason_code="hidden_state_isolated"
        if not distinguishable
        else "hidden_state_leaked",
        source_kind=OpenEndedSourceKind.BROWSER,
        reference_id="agent-perspective",
    )


def _medical_actions(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    effective = fact_sequence(observation, "health.effective_actions")
    ineffective = fact_sequence(observation, "health.ineffective_actions")
    passed = bool(effective) and bool(ineffective)
    return receipt(
        "medical-learning-actions",
        observation,
        passed=passed,
        reason_code="both_action_classes_admitted"
        if passed
        else "action_class_missing",
    )


def _medical_revision(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    revisions = fact_sequence(observation, "health.belief_revisions")
    attributed = fact_bool(observation, "health.revision_evidence_attributed")
    passed = bool(revisions) and attributed
    return receipt(
        "medical-learning-revision",
        observation,
        passed=passed,
        reason_code="evidence_linked_revision" if passed else "revision_unattributed",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="medical-beliefs",
    )


def _medical_no_export(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    exported = fact_bool(observation, "health.hidden_label_exported")
    return receipt(
        "medical-learning-no-truth-export",
        observation,
        passed=not exported,
        reason_code="hidden_labels_private"
        if not exported
        else "hidden_label_exported",
        source_kind=OpenEndedSourceKind.BROWSER,
        reference_id="agent-perspective",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "epidemic-visibility-replay": _guard(
        "epidemic-visibility-replay", _epidemic_replay
    ),
    "epidemic-visibility-owner-cues": _guard(
        "epidemic-visibility-owner-cues", _epidemic_cues
    ),
    "epidemic-visibility-hidden-state-isolation": _guard(
        "epidemic-visibility-hidden-state-isolation", _epidemic_hidden
    ),
    "medical-learning-actions": _guard("medical-learning-actions", _medical_actions),
    "medical-learning-revision": _guard("medical-learning-revision", _medical_revision),
    "medical-learning-no-truth-export": _guard(
        "medical-learning-no-truth-export", _medical_no_export
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id) for case_id in ("epidemic-visibility", "medical-learning")
    )


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


# ---------------------------------------------------------------------------
# Native fixture, drivers and case-fact production wiring
# ---------------------------------------------------------------------------

_EPIDEMIC_CASE_ID: Final[str] = "epidemic-visibility"
_MEDICAL_CASE_ID: Final[str] = "medical-learning"
_HEALTH_CASE_IDS: Final[tuple[str, ...]] = (
    _EPIDEMIC_CASE_ID,
    _MEDICAL_CASE_ID,
)

_SETTLED: Final[str] = "loc-health-settled"
_REMOTE: Final[str] = "loc-health-remote"
_FOUNDERS: Final[tuple[str, ...]] = (
    "body-health-a",
    "body-health-b",
)
_REMOTE_BODY: Final[str] = "body-health-c"
_LATENT_TICKS: Final[int] = 1
_ACTIVE_TICKS: Final[int] = 4
_PRACTICE_COMMAND: Final[dict[str, str]] = {
    "leave": "move",
    "rest": "sleep",
    "ritual_pause": "wait",
}
_HIDDEN_LABELS: Final[frozenset[str]] = frozenset(
    {"latent", "active", "immune"}
)


def _health_location(entity_id: str, *, adjacent: tuple[str, ...]) -> Location:
    from world.identifiers import EntityId
    from world.values import (
        BodyCapacity,
        ItemCapacity,
        TemperatureCelsius,
        UnitInterval,
    )

    return Location(
        entity_id=EntityId(entity_id),
        name=entity_id,
        adjacent=tuple(EntityId(item) for item in adjacent),
        body_capacity=BodyCapacity(8),
        item_capacity=ItemCapacity(16),
        base_temperature=TemperatureCelsius(20.0),
        shelter_factor=UnitInterval(0.0),
        visibility_factor=UnitInterval(1.0),
    )


def _health_body(entity_id: str, *, location_id: str) -> AgentBody:
    from world.identifiers import EntityId
    from world.models import LifeStatus
    from world.values import (
        CarryCapacity,
        Fatigue,
        Health,
        Hunger,
        TemperatureCelsius,
        Thirst,
    )

    return AgentBody(
        entity_id=EntityId(entity_id),
        location_id=EntityId(location_id),
        health=Health(100.0),
        hunger=Hunger(0.0),
        thirst=Thirst(0.0),
        fatigue=Fatigue(0.0),
        temperature=TemperatureCelsius(36.5),
        inventory=(EntityId(f"item-health-food-{entity_id}"),),
        life_status=LifeStatus.ALIVE,
        carry_capacity=CarryCapacity(10),
    )


def _health_weather(location_id: str) -> Weather:
    from world.identifiers import EntityId
    from world.values import WeatherCondition

    return Weather(
        location_id=EntityId(location_id),
        condition=WeatherCondition.CLEAR,
    )


def _build_health_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    """Build one case-specific v59 disease/medical fixture.

    Two initially latent owners share the settled site while a third owner
    stays remote and uninfected.  Active owners become symptomatic and then
    immune; the remote owner supplies the same-visible-input / different-hidden
    state comparison.  No macro outcome is seeded and no success is forced.
    """
    from dataclasses import replace

    from agents.models import AgentId
    from experiments.reference_scenario import build_reference_scenario
    from simulation.disease_config import (
        DISEASE_POLICY_ID,
        DiseaseMechanicsSpec,
    )
    from simulation.medical_beliefs_config import (
        MEDICAL_BELIEFS_POLICY_ID,
        MedicalBeliefsSpec,
    )
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V59,
        AgentCognitionSpec,
        AgentRunnerSpec,
        ImaginationMode,
        MortalityMode,
        RunnerStopPolicy,
        V3CapabilityFlags,
        V4CapabilityFlags,
        WorldScenarioSpec,
        example_collective_projects_spec,
    )
    from world.identifiers import EntityId, WorldRevision
    from world.models import Item, default_physical_rules
    from world.production import example_production_catalog
    from world.values import ItemKind, ItemLoad

    base = build_reference_scenario().config
    body_ids = (*_FOUNDERS, _REMOTE_BODY)
    locations = (
        _health_location(_SETTLED, adjacent=(_REMOTE,)),
        _health_location(_REMOTE, adjacent=(_SETTLED,)),
    )
    bodies = tuple(
        _health_body(
            body_id,
            location_id=_SETTLED if body_id in _FOUNDERS else _REMOTE,
        )
        for body_id in body_ids
    )
    items = tuple(
        Item(
            EntityId(f"item-health-food-{body_id}"),
            "food",
            ItemKind.FOOD,
            ItemLoad(1),
            holder_id=EntityId(body_id),
        )
        for body_id in body_ids
    )
    catalog = example_production_catalog()
    agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(f"agent-health-{index + 1:03d}"),
            entity_id=body.entity_id,
            cognition=AgentCognitionSpec(
                agent_id=AgentId(f"agent-health-{index + 1:03d}"),
                production_catalog=catalog,
                imagination_mode=ImaginationMode.DISABLED,
            ),
        )
        for index, body in enumerate(bodies)
    )
    scenario = WorldScenarioSpec(
        world_id=base.scenario.world_id,
        revision=WorldRevision(0),
        physical_rules=default_physical_rules(),
        locations=locations,
        bodies=bodies,
        weather=(_health_weather(_SETTLED), _health_weather(_REMOTE)),
        items=items,
        resources=(),
        artifacts=(),
    )
    return replace(
        base,
        seed=seed,
        schema_version=RUNNER_SCHEMA_VERSION_V59,
        stochastic_identity=base.stochastic_identity,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
        scenario=scenario,
        agents=agents,
        v3_capability_flags=V3CapabilityFlags(),
        v4_capability_flags=V4CapabilityFlags(
            infrastructure_networks=True,
            epidemics=True,
        ),
        collective_projects=example_collective_projects_spec(),
        regions_migration=None,
        measurement_instruments=None,
        disease_mechanics=DiseaseMechanicsSpec(
            policy_id=DISEASE_POLICY_ID,
            initial_latent_entity_ids=tuple(
                EntityId(body_id) for body_id in _FOUNDERS
            ),
            exposure_chance_milli=1000,
            transmission_chance_milli=0,
            symptom_chance_milli=1000,
            mortality_chance_milli=0,
            latent_ticks=_LATENT_TICKS,
            active_ticks=_ACTIVE_TICKS,
            immunity_after_recovery=True,
        ),
        medical_beliefs=MedicalBeliefsSpec(policy_id=MEDICAL_BELIEFS_POLICY_ID),
        public_goods=None,
        subjective_valuation=None,
        resource_exchange_profile=None,
        population_lifecycle=None,
        bounded_experimentation=None,
        generational_run=None,
        cultural_feature_provenance=None,
    )


def resolve_case_fixture(
    assignment: OpenEndedAssignment,
) -> SimulationRunnerConfig | None:
    """Return this module's case-specific native fixture or ``None``."""
    if type(assignment) is not OpenEndedAssignment:
        return None
    if assignment.case_id not in _HEALTH_CASE_IDS:
        return None
    return _build_health_config(
        seed=assignment.seed,
        horizon_ticks=assignment.horizon_ticks,
    )


def _text(value: object) -> str | None:
    raw = getattr(value, "value", value)
    return raw if isinstance(raw, str) else None


def _event_tick(event: object) -> int | None:
    value = getattr(event, "tick", None)
    raw = getattr(value, "value", value)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


@dataclass(slots=True)
class _HealthDriver:
    """Capture only committed native disease and owner-ledger evidence."""

    case_id: str
    _seen_events: set[str] = field(default_factory=set)
    _transitions: list[tuple[int, str, object | None, object | None]] = field(
        default_factory=list
    )
    _initial_phases: dict[str, str] = field(default_factory=dict)
    _phase_state: dict[str, str] = field(default_factory=dict)
    _seeded: bool = False
    _replay_mismatch: bool = False
    _boundary_mismatch: bool = False
    _boundary_matches: int = 0
    _matches_after_transition: int = 0
    _seen_frames: set[tuple[str, int]] = field(default_factory=set)
    _cue_true_ticks: set[tuple[str, int]] = field(default_factory=set)
    _frame_ticks: dict[str, set[int]] = field(default_factory=dict)
    _owner_cues: set[str] = field(default_factory=set)
    _cue_groups: dict[bool, set[tuple[str | None, bool | None]]] = field(
        default_factory=dict
    )
    _cue_classes: set[bool] = field(default_factory=set)
    _invalid_cue: bool | None = None
    _hidden_verdict: bool | None = None
    _attempts: dict[str, tuple[str, int, str, str, str]] = field(
        default_factory=dict
    )
    _outcomes: dict[str, tuple[str, int]] = field(default_factory=dict)
    _interpretations: dict[str, tuple[str, int, str | None]] = field(
        default_factory=dict
    )
    _ledger_rows: int = 0

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object | None:
        del tick, agent_id, proposed_command
        return None

    def facts(
        self, runner: object, receipt: object
    ) -> Mapping[str, object]:
        del receipt
        self._capture(runner)
        return {}

    def _capture(self, runner: object) -> None:
        engine = getattr(runner, "engine", None)
        if engine is None:
            return
        self._seed(engine)
        self._ingest_events(engine)
        self._check_boundary(engine)
        self._capture_ledgers(runner)

    def _seed(self, engine: object) -> None:
        if self._seeded:
            return
        self._seeded = True
        read = getattr(engine, "detached_research_infections", None)
        if not callable(read):
            return
        rows = read()
        if rows is None:
            return
        self._initial_phases = {
            _text(getattr(row, "body_id", None)) or "": str(
                getattr(row, "phase", "")
            )
            for row in rows
        }
        self._phase_state = dict(self._initial_phases)

    def _ingest_events(self, engine: object) -> None:
        export = getattr(engine, "export_events", None)
        if not callable(export):
            return
        pending: list[tuple[int, str, object | None, object | None, str]] = []
        for event in getattr(export(), "events", ()):
            event_id = _text(getattr(event, "event_id", None))
            if event_id is None or event_id in self._seen_events:
                continue
            self._seen_events.add(event_id)
            details = getattr(event, "details", None)
            if type(details).__name__ != "DiseaseStateChanged":
                continue
            tick = _event_tick(event)
            body_id = _text(getattr(details, "body_id", None))
            if tick is None or not body_id:
                continue
            pending.append(
                (
                    tick,
                    body_id,
                    getattr(details, "before", None),
                    getattr(details, "after", None),
                    event_id,
                )
            )
        pending.sort(key=lambda row: (row[0], row[1], row[4]))
        for tick, body_id, before, after, _event_id in pending:
            before_phase = getattr(before, "phase", None) if before else None
            if self._phase_state.get(body_id) != before_phase:
                self._replay_mismatch = True
            after_phase = getattr(after, "phase", None) if after else None
            if after_phase is None:
                self._phase_state.pop(body_id, None)
            else:
                self._phase_state[body_id] = str(after_phase)
            self._transitions.append((tick, body_id, before, after))

    def _check_boundary(self, engine: object) -> None:
        read = getattr(engine, "detached_research_infections", None)
        if not callable(read):
            return
        rows = read()
        if rows is None:
            return
        observed = {
            _text(getattr(row, "body_id", None)) or "": str(
                getattr(row, "phase", "")
            )
            for row in rows
        }
        if observed != self._phase_state:
            self._boundary_mismatch = True
            return
        self._boundary_matches += 1
        if self._transitions:
            self._matches_after_transition += 1

    def _state_at_start_of(
        self, tick: int
    ) -> dict[str, tuple[str | None, bool | None]]:
        state: dict[str, tuple[str | None, bool | None]] = {
            body_id: (phase, None)
            for body_id, phase in self._initial_phases.items()
        }
        for event_tick, body_id, _before, after in self._transitions:
            if event_tick >= tick:
                break
            if after is None:
                state.pop(body_id, None)
            else:
                state[body_id] = (
                    _text(getattr(after, "phase", None)),
                    getattr(after, "symptomatic", None),
                )
        return state

    def _capture_ledgers(self, runner: object) -> None:
        export = getattr(runner, "export_medical_belief_ledgers", None)
        if not callable(export):
            return
        record = export()
        for ledger in getattr(record, "ledgers", ()):
            owner = _text(getattr(ledger, "owner_id", None)) or ""
            body_id = _text(getattr(ledger, "observer_entity_id", None)) or ""
            frame = getattr(ledger, "frame", None)
            if frame is not None and body_id:
                self._capture_frame(owner, body_id, frame)
            for row in getattr(ledger, "rows", ()):
                self._capture_row(owner, row)

    def _capture_frame(self, owner: str, body_id: str, frame: object) -> None:
        tick = getattr(frame, "tick", None)
        if not isinstance(tick, int) or isinstance(tick, bool):
            return
        key = (body_id, tick)
        if key in self._seen_frames:
            return
        self._seen_frames.add(key)
        self._frame_ticks.setdefault(owner, set()).add(tick)
        cue = getattr(frame, "cue_present", None)
        if type(cue) is not bool:
            return
        hidden = self._state_at_start_of(tick).get(body_id, (None, None))
        valid = (
            hidden[0] == "active" and hidden[1] is True
        ) == cue
        if self._invalid_cue is None:
            self._invalid_cue = False
        if not valid:
            self._invalid_cue = True
        if cue:
            self._owner_cues.add(f"{body_id}:unwell")
            self._cue_true_ticks.add((owner, tick))
        self._cue_classes.add(cue)
        self._cue_groups.setdefault(cue, set()).add(hidden)
        if any(len(group) > 1 for group in self._cue_groups.values()):
            self._hidden_verdict = False
        elif self._hidden_verdict is None and self._cue_classes == {True, False}:
            self._hidden_verdict = True

    def _capture_row(self, owner: str, row: object) -> None:
        self._ledger_rows += 1
        kind = getattr(row, "kind", None)
        if kind == "attempt":
            practice = _text(getattr(row, "practice", None)) or ""
            command_kind = _PRACTICE_COMMAND.get(practice)
            attempt_id = _text(getattr(row, "attempt_id", None))
            tick = getattr(row, "tick", None)
            if (
                attempt_id
                and command_kind
                and isinstance(tick, int)
                and not isinstance(tick, bool)
            ):
                self._attempts[attempt_id] = (
                    owner,
                    tick,
                    command_kind,
                    _text(getattr(row, "cause", None)) or "",
                    practice,
                )
        elif kind == "outcome":
            attempt_id = _text(getattr(row, "attempt_id", None))
            tick = getattr(row, "tick", None)
            outcome = _text(getattr(row, "outcome", None))
            if (
                attempt_id
                and outcome
                and isinstance(tick, int)
                and not isinstance(tick, bool)
            ):
                self._outcomes[attempt_id] = (outcome, tick)
        elif kind == "interpretation":
            attempt_id = _text(getattr(row, "attempt_id", None))
            row_id = _text(getattr(row, "row_id", None))
            tick = getattr(row, "tick", None)
            if (
                attempt_id
                and row_id
                and isinstance(tick, int)
                and not isinstance(tick, bool)
            ):
                self._interpretations[attempt_id] = (
                    row_id,
                    tick,
                    _text(getattr(row, "outlook", None)),
                )

    def final_facts(self, result: object) -> Mapping[str, object]:
        if self.case_id == _EPIDEMIC_CASE_ID:
            return self._epidemic_facts()
        return self._medical_facts(result)

    def _epidemic_facts(self) -> Mapping[str, object]:
        facts: dict[str, object] = {}
        if self._transitions:
            facts["health.objective_transitions"] = tuple(
                f"{tick}:{body_id}:{_phase_of(before) or 'none'}"
                f"->{_phase_of(after) or 'none'}"
                for tick, body_id, before, after in self._transitions
            )
            facts["health.replay_verified"] = bool(
                not self._replay_mismatch
                and not self._boundary_mismatch
                and self._matches_after_transition > 0
            )
        if self._owner_cues:
            facts["health.owner_cues"] = tuple(sorted(self._owner_cues))
        if self._invalid_cue is not None:
            facts["health.invalid_cue_access"] = self._invalid_cue
        if self._hidden_verdict is not None:
            facts["health.hidden_state_distinguishable"] = self._hidden_verdict
        _LOG.info(
            "open_ended_health_epidemic_facts transitions=%s cues=%s "
            "boundary_matches=%s invalid_cue=%s hidden_verdict=%s",
            len(self._transitions),
            len(self._owner_cues),
            self._boundary_matches,
            self._invalid_cue,
            self._hidden_verdict,
        )
        return facts

    def _medical_facts(self, result: object) -> Mapping[str, object]:
        facts: dict[str, object] = {}
        applied = _applied_resolution_keys(result)
        effective: list[str] = []
        ineffective: list[str] = []
        for attempt_id, attempt_row in self._attempts.items():
            owner, tick, command_kind, _cause, _practice = attempt_row
            if (owner, tick, command_kind) not in applied:
                continue
            outcome = self._outcomes.get(attempt_id)
            if outcome is None:
                continue
            if outcome[0] == "tentatively_helped":
                effective.append(attempt_id)
            elif outcome[0] == "not_obviously_helped":
                ineffective.append(attempt_id)
        if effective:
            facts["health.effective_actions"] = tuple(sorted(effective))
        if ineffective:
            facts["health.ineffective_actions"] = tuple(sorted(ineffective))
        revisions: list[str] = []
        attributed = True
        for attempt_id, interpretation in self._interpretations.items():
            row_id, _tick, outlook = interpretation
            if outlook is None:
                continue
            revisions.append(row_id)
            found_attempt = self._attempts.get(attempt_id)
            if found_attempt is None:
                attributed = False
                continue
            owner, tick, command_kind, _cause, _practice = found_attempt
            if (owner, tick, command_kind) not in applied:
                attributed = False
                continue
            if (owner, tick) not in self._cue_true_ticks:
                attributed = False
            outcome = self._outcomes.get(attempt_id)
            if outcome is None or outcome[1] not in self._frame_ticks.get(
                owner, set()
            ):
                attributed = False
        if revisions:
            facts["health.belief_revisions"] = tuple(sorted(revisions))
            facts["health.revision_evidence_attributed"] = attributed
        if self._ledger_rows:
            facts["health.hidden_label_exported"] = _hidden_label_present(self)
        _LOG.info(
            "open_ended_health_medical_facts attempts=%s outcomes=%s "
            "effective=%s ineffective=%s revisions=%s attributed=%s",
            len(self._attempts),
            len(self._outcomes),
            len(effective),
            len(ineffective),
            len(revisions),
            attributed,
        )
        return facts


def _phase_of(row: object | None) -> str | None:
    if row is None:
        return None
    return _text(getattr(row, "phase", None))


def _applied_resolution_keys(result: object) -> set[tuple[str, int, str]]:
    keys: set[tuple[str, int, str]] = set()
    for tick_receipt in getattr(result, "finalized_tick_receipts", ()):
        for resolution in getattr(tick_receipt, "resolutions", ()):
            if _text(getattr(resolution, "status", None)) != "applied":
                continue
            owner = _text(getattr(resolution, "agent_id", None))
            tick = getattr(resolution, "tick", None)
            command_kind = _text(getattr(resolution, "command_kind", None))
            if (
                owner
                and command_kind
                and isinstance(tick, int)
                and not isinstance(tick, bool)
            ):
                keys.add((owner, tick, command_kind))
    return keys


def _hidden_label_present(driver: _HealthDriver) -> bool:
    tokens: set[str] = set()
    for _owner, _tick, _command, cause, practice in driver._attempts.values():
        tokens.update({cause, practice})
    for outcome, _tick in driver._outcomes.values():
        tokens.add(outcome)
    for _row, _tick, outlook in driver._interpretations.values():
        if outlook is not None:
            tokens.add(outlook)
    return any(token.lower() in _HIDDEN_LABELS for token in tokens if token)


def case_driver(assignment: OpenEndedAssignment) -> CaseDriver | None:
    """Return the controlled health driver for one mechanism-policy arm."""
    if type(assignment) is not OpenEndedAssignment:
        return None
    if assignment.case_id not in _HEALTH_CASE_IDS:
        return None
    if assignment.execution_policy is not OpenEndedExecutionPolicy.MECHANISM:
        return None
    return _HealthDriver(case_id=assignment.case_id)


__all__ = [
    "case_driver",
    "cases",
    "extractors",
    "fixture_builders",
    "resolve_case_fixture",
]

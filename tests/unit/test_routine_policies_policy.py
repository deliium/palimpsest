from dataclasses import replace

import pytest

from agents.cognition.production import (
    RecipeBelief,
    RecipeBeliefSet,
    RecipeGroundingReason,
    compile_production_command,
    ground_supported_recipe,
)
from agents.cognition.routine_policies import (
    MAX_ROUTINE_EVIDENCE,
    MAX_ROUTINE_KEYS,
    RoutineActionKind,
    RoutineAttempt,
    RoutineCandidate,
    RoutineContext,
    RoutineDecisionReason,
    RoutineEntry,
    RoutineEscalationReason,
    RoutineEvidence,
    RoutineIntent,
    RoutineKey,
    RoutineOutcomeKind,
    RoutineOwnerState,
    RoutineWakeCue,
    build_routine_context,
    classify_attempt_outcome,
    empty_routine_state,
    has_relevant_routine,
    need_pressure_veto,
    record_attempt_outcome,
    resolve_routine_candidate,
    routine_key_for_command,
    screen_observation,
)
from agents.models import (
    AgentId,
    Goal,
    GoalHorizon,
    GoalId,
    GoalRelationEdge,
    GoalRelationKind,
    GoalStatus,
)
from tests.simulation_helpers import alive_body
from world.actions import Eat, Harvest, Move, Repair, Sleep
from world.identifiers import EntityId, EventId, RecipeId, WorldId, WorldRevision
from world.models import AgentBody
from world.observations import (
    Observation,
    ObservationAudienceRole,
    ObservationProvenance,
    ObservationSourceKind,
    ObservedCommunication,
    ObservedItem,
    ObservedItemPlacement,
    ObservedOccurrence,
    ObservedResource,
    ObservedSelf,
    ObservedStructure,
    VisibleExit,
    observed_self_from_body,
)
from world.production import StructureKind
from world.values import (
    Fatigue,
    Health,
    Hunger,
    ItemKind,
    ItemLoad,
    ResourceKind,
    Thirst,
    WeatherCondition,
)

OWNER = AgentId("agent-1")
REALM = EntityId("loc-1")
FIELD = EntityId("loc-2")
RESOURCE = EntityId("res-grain")
SHELTER = EntityId("shelter-1")
MATERIAL = EntityId("item-wood")
FOOD_A = EntityId("item-berry-a")
FOOD_B = EntityId("item-berry-b")


def _body(
    *,
    location: EntityId = REALM,
    hunger: float = 0.0,
    thirst: float = 0.0,
    fatigue: float = 0.0,
    inventory: tuple[EntityId, ...] = (),
) -> AgentBody:
    body = alive_body(location_id=location.value, inventory=inventory)
    return replace(
        body,
        hunger=Hunger(hunger),
        thirst=Thirst(thirst),
        fatigue=Fatigue(fatigue),
    )


def _item(
    entity_id: EntityId, kind: ItemKind, placement: ObservedItemPlacement
) -> ObservedItem:
    return ObservedItem(
        entity_id,
        entity_id.value,
        kind,
        ItemLoad(1),
        placement,
    )


def _self(observation: Observation) -> ObservedSelf:
    body = observation.self_body
    assert body is not None
    return body


def _observation(
    tick: int = 5,
    *,
    hunger: float = 0.0,
    thirst: float = 0.0,
    fatigue: float = 0.0,
    inventory: tuple[EntityId, ...] = (),
    items: tuple[ObservedItem, ...] = (),
    resources: tuple[ObservedResource, ...] = (),
    structures: tuple[ObservedStructure, ...] = (),
    exits: tuple[VisibleExit, ...] = (),
    occurrences: tuple[ObservedOccurrence, ...] = (),
    location: EntityId = REALM,
) -> Observation:
    body = observed_self_from_body(
        _body(
            location=location,
            hunger=hunger,
            thirst=thirst,
            fatigue=fatigue,
            inventory=inventory,
        )
    )
    return Observation(
        WorldId("world"),
        body.entity_id,
        WorldRevision(0),
        tick=tick,
        self_body=body,
        items=items,
        resources=resources,
        structures=structures,
        exits=exits,
        occurrences=occurrences,
        hazard_kinds=(),
        weather_condition=WeatherCondition.CLEAR,
    )


def _resource(quantity: float = 5.0) -> ObservedResource:
    return ObservedResource(RESOURCE, "grain", ResourceKind.FOOD, quantity, "unit")


def _structure(integrity: float = 0.5) -> ObservedStructure:
    return ObservedStructure(SHELTER, REALM, StructureKind.SHELTER, integrity, 0)


def _exit(destination: EntityId = FIELD) -> VisibleExit:
    return VisibleExit(destination, destination.value)


def _beliefs(*recipe_ids: str, owner: AgentId = OWNER) -> RecipeBeliefSet:
    return RecipeBeliefSet(
        owner, tuple(RecipeBelief(RecipeId(token)) for token in recipe_ids)
    )


def _key(
    kind: RoutineActionKind, selector: str, origin: EntityId = REALM
) -> RoutineKey:
    return RoutineKey(kind, origin, selector)


def _intent() -> RoutineIntent:
    return RoutineIntent("move", "move")


def _entry(
    key: RoutineKey,
    observation: Observation,
    *,
    ticks: tuple[int, ...] = (0, 1, 2),
    focus: str | None = None,
    context: RoutineContext | None = None,
) -> RoutineEntry:
    built = build_routine_context(observation)
    assert built is not None
    use_context = built if context is None else context
    return RoutineEntry(
        key,
        tuple(RoutineEvidence(tick, use_context, focus, _intent()) for tick in ticks),
    )


def _state(*entries: RoutineEntry) -> RoutineOwnerState:
    return RoutineOwnerState(OWNER, tuple(sorted(entries, key=lambda e: e.key.token)))


ACTOR_BODY = EntityId("body-1")


def _occurrence(
    tick: int,
    kind: str,
    *,
    actor: EntityId | None = ACTOR_BODY,
    other: EntityId | None = None,
    destination: EntityId | None = None,
    success: bool | None = None,
    facts: dict[str, object] | None = None,
    role: ObservationAudienceRole = ObservationAudienceRole.ACTOR,
) -> ObservedOccurrence:
    return ObservedOccurrence(
        ObservationProvenance(
            ObservationSourceKind.OCCURRENCE, tick, EventId(f"event-{kind}-{tick}")
        ),
        kind,
        role,
        actor_id=actor,
        other_entity_id=other,
        destination_id=destination,
        success=success,
        public_facts=facts or {},
    )


def _attempt(
    command: object,
    observation: Observation,
    *,
    routine: bool = False,
    prior_integrity: float | None = None,
    prior_inventory: tuple[EntityId, ...] = (),
) -> RoutineAttempt:
    key = routine_key_for_command(command, observation)  # type: ignore[arg-type]
    assert key is not None
    context = build_routine_context(observation)
    assert context is not None
    body = observation.self_body
    assert body is not None
    return RoutineAttempt(
        actor_id=body.entity_id,
        tick=observation.tick,
        key=key,
        command=command,  # type: ignore[arg-type]
        context=context,
        focus_id=None,
        intent=_intent(),
        routine=routine,
        prior_fatigue=body.fatigue.value,
        prior_integrity=prior_integrity,
        prior_inventory=prior_inventory,
    )


def test_three_witnessed_moves_select_one_command() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    candidate = resolve_routine_candidate(_state(_entry(key, observation)), observation)
    assert candidate.reason is RoutineDecisionReason.SELECTED
    assert candidate.command == Move(FIELD)
    assert candidate.intent == _intent()


def test_two_successes_or_unwitnessed_history_fall_back() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    two = resolve_routine_candidate(
        _state(_entry(key, observation, ticks=(3, 4))), observation
    )
    assert two.reason is RoutineDecisionReason.STALE_EVIDENCE
    assert two.command is None
    none = resolve_routine_candidate(empty_routine_state(OWNER), observation)
    assert none.reason is RoutineDecisionReason.NO_EVIDENCE
    assert none.command is None


def test_expired_and_different_context_evidence_do_not_qualify() -> None:
    observation = _observation(tick=200, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    expired = resolve_routine_candidate(
        _state(_entry(key, observation, ticks=(0, 1, 2))),
        observation,
    )
    assert expired.reason is RoutineDecisionReason.NO_EVIDENCE
    other = _observation(tick=5, exits=(_exit(),), resources=(_resource(),))
    current = _observation(tick=5, exits=(_exit(),))
    assert build_routine_context(other) != build_routine_context(current)
    mismatch = resolve_routine_candidate(_state(_entry(key, other)), current)
    assert mismatch.reason is RoutineDecisionReason.CONTEXT_MISMATCH
    assert mismatch.command is None


def test_focus_mismatch_blocks_a_shortcut() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    state = _state(_entry(key, observation, focus="goal-a"))
    candidate = resolve_routine_candidate(state, observation, focus_id=GoalId("goal-b"))
    assert candidate.reason is RoutineDecisionReason.FOCUS_MISMATCH
    assert candidate.command is None


def test_harvest_requires_supported_recipe_and_visible_stock() -> None:
    observation = _observation(tick=5, resources=(_resource(),))
    key = _key(RoutineActionKind.HARVEST, f"harvest_grain|{RESOURCE.value}")
    state = _state(_entry(key, observation))
    unsupported = resolve_routine_candidate(state, observation, recipe_beliefs=None)
    assert unsupported.reason is RoutineDecisionReason.UNSUPPORTED
    supported = resolve_routine_candidate(
        state, observation, recipe_beliefs=_beliefs("harvest_grain")
    )
    assert supported.reason is RoutineDecisionReason.SELECTED
    assert supported.command is not None
    assert supported.command.kind == "harvest"
    empty = _observation(tick=5)
    no_target = resolve_routine_candidate(
        state, empty, recipe_beliefs=_beliefs("harvest_grain")
    )
    assert no_target.reason in {
        RoutineDecisionReason.NO_TARGET,
        RoutineDecisionReason.CONTEXT_MISMATCH,
    }


def test_repair_requires_damage_held_material_and_matching_target() -> None:
    observation = _observation(
        tick=5,
        structures=(_structure(0.5),),
        items=(_item(MATERIAL, ItemKind.MATERIAL, ObservedItemPlacement.HELD_BY_SELF),),
        inventory=(MATERIAL,),
    )
    key = _key(RoutineActionKind.REPAIR, f"repair_shelter|{SHELTER.value}")
    state = _state(_entry(key, observation))
    selected = resolve_routine_candidate(
        state, observation, recipe_beliefs=_beliefs("repair_shelter")
    )
    assert selected.reason is RoutineDecisionReason.SELECTED
    assert selected.command is not None
    assert selected.command.kind == "repair"
    intact = replace(observation, structures=(_structure(1.0),))
    blocked = resolve_routine_candidate(
        _state(_entry(key, intact)),
        intact,
        recipe_beliefs=_beliefs("repair_shelter"),
    )
    assert blocked.reason in {
        RoutineDecisionReason.PRECONDITION,
        RoutineDecisionReason.NO_TARGET,
    }


def test_eat_uses_stable_item_order_and_hunger_gate() -> None:
    items = (
        _item(FOOD_A, ItemKind.FOOD, ObservedItemPlacement.HELD_BY_SELF),
        _item(FOOD_B, ItemKind.FOOD, ObservedItemPlacement.HELD_BY_SELF),
    )
    hungry = _observation(tick=5, hunger=40, items=items, inventory=(FOOD_A, FOOD_B))
    key = _key(RoutineActionKind.EAT, "food")
    candidate = resolve_routine_candidate(_state(_entry(key, hungry)), hungry)
    assert candidate.reason is RoutineDecisionReason.SELECTED
    assert candidate.command is not None
    assert isinstance(candidate.command, Eat)
    assert candidate.command.item_id == FOOD_A
    calm = replace(hungry, self_body=replace(_self(hungry), hunger=Hunger(10)))
    starved = resolve_routine_candidate(_state(_entry(key, calm)), calm)
    assert starved.reason is RoutineDecisionReason.PRECONDITION


def test_sleep_requires_fatigue() -> None:
    tired = _observation(tick=5, fatigue=40)
    key = _key(RoutineActionKind.SLEEP, "-")
    candidate = resolve_routine_candidate(_state(_entry(key, tired)), tired)
    assert candidate.reason is RoutineDecisionReason.SELECTED
    assert candidate.command is not None
    assert candidate.command.kind == "sleep"
    rested = replace(tired, self_body=replace(_self(tired), fatigue=Fatigue(10)))
    blocked = resolve_routine_candidate(_state(_entry(key, rested)), rested)
    assert blocked.reason is RoutineDecisionReason.PRECONDITION


def test_two_eligible_keys_escalate_as_ambiguous() -> None:
    observation = _observation(tick=5, fatigue=40, exits=(_exit(),))
    move = _key(RoutineActionKind.MOVE, FIELD.value)
    sleep = _key(RoutineActionKind.SLEEP, "-")
    candidate = resolve_routine_candidate(
        _state(_entry(move, observation), _entry(sleep, observation)),
        observation,
    )
    assert candidate.reason is RoutineDecisionReason.AMBIGUOUS
    assert candidate.command is None


def test_overflowed_observation_takes_the_rich_path() -> None:
    observation = _observation(
        tick=5,
        exits=tuple(_exit(EntityId(f"loc-{index}")) for index in range(40)),
    )
    key = _key(RoutineActionKind.SLEEP, "-")
    candidate = resolve_routine_candidate(_state(_entry(key, observation)), observation)
    assert candidate.reason is RoutineDecisionReason.NO_CONTEXT


def test_relevant_routine_requires_recent_origin_history() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    old = _key(RoutineActionKind.MOVE, FIELD.value, origin=EntityId("loc-9"))
    assert has_relevant_routine(_state(_entry(key, observation)), observation)
    assert not has_relevant_routine(_state(_entry(old, observation)), observation)
    assert not has_relevant_routine(
        _state(_entry(key, observation, ticks=(0, 1))), observation
    )


def test_entry_cap_evicts_least_recently_confirmed_key() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    entries = tuple(
        _entry(
            _key(RoutineActionKind.MOVE, f"loc-{index}"),
            observation,
            ticks=(index,),
        )
        for index in range(MAX_ROUTINE_KEYS)
    )
    state = _state(*entries)
    attempt = _attempt(Sleep(), observation)
    # Force one more key through a native success at the newest tick.
    newer = RoutineAttempt(
        actor_id=attempt.actor_id,
        tick=40,
        key=_key(RoutineActionKind.SLEEP, "-"),
        command=attempt.command,
        context=attempt.context,
        focus_id=None,
        intent=_intent(),
        routine=False,
        prior_fatigue=0.0,
    )
    updated = record_attempt_outcome(state, newer, RoutineOutcomeKind.SUCCESS)
    assert len(updated.entries) == MAX_ROUTINE_KEYS
    assert not any(entry.key.selector == "loc-0" for entry in updated.entries)
    assert any(entry.key.selector == "-" for entry in updated.entries)


def test_harvest_confirmation_success_miss_and_unknown() -> None:
    observation = _observation(tick=5, resources=(_resource(),))
    command = Harvest(RecipeId("harvest_grain"), RESOURCE)
    attempt = _attempt(command, observation)
    success = replace(
        observation,
        tick=6,
        occurrences=(
            _occurrence(
                5,
                "resource_harvested",
                other=RESOURCE,
                success=True,
                facts={"recipe_id": "harvest_grain"},
            ),
        ),
    )
    assert classify_attempt_outcome(attempt, success) is RoutineOutcomeKind.SUCCESS
    miss = replace(
        success,
        occurrences=(
            _occurrence(
                5,
                "resource_harvested",
                other=RESOURCE,
                success=False,
                facts={"recipe_id": "harvest_grain"},
            ),
        ),
    )
    assert classify_attempt_outcome(attempt, miss) is RoutineOutcomeKind.MISS
    witness = replace(
        success,
        occurrences=(
            _occurrence(
                5,
                "resource_harvested",
                other=RESOURCE,
                success=True,
                facts={"recipe_id": "harvest_grain"},
                role=ObservationAudienceRole.WITNESS,
            ),
        ),
    )
    assert classify_attempt_outcome(attempt, witness) is RoutineOutcomeKind.UNKNOWN
    stale = replace(success, tick=7)
    assert classify_attempt_outcome(attempt, stale) is RoutineOutcomeKind.UNKNOWN


def test_move_confirmation_requires_arrival() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    command = Move(FIELD)
    attempt = _attempt(command, observation)
    departed = replace(
        observation,
        tick=6,
        occurrences=(_occurrence(5, "move", destination=FIELD),),
    )
    assert classify_attempt_outcome(attempt, departed) is RoutineOutcomeKind.UNKNOWN
    arrived = replace(departed, self_body=replace(_self(departed), location_id=FIELD))
    assert classify_attempt_outcome(attempt, arrived) is RoutineOutcomeKind.SUCCESS


def test_repair_confirmation_requires_integrity_rise() -> None:
    observation = _observation(
        tick=5,
        structures=(_structure(0.4),),
        items=(_item(MATERIAL, ItemKind.MATERIAL, ObservedItemPlacement.HELD_BY_SELF),),
        inventory=(MATERIAL,),
    )
    command = Repair(RecipeId("repair_shelter"), SHELTER)
    attempt = _attempt(command, observation, prior_integrity=0.4)
    occurrence = _occurrence(
        5,
        "structure_repaired",
        other=SHELTER,
        success=True,
        facts={"recipe_id": "repair_shelter"},
    )
    unchanged = replace(observation, tick=6, occurrences=(occurrence,))
    assert classify_attempt_outcome(attempt, unchanged) is RoutineOutcomeKind.UNKNOWN
    repaired = replace(unchanged, structures=(_structure(0.6),))
    assert classify_attempt_outcome(attempt, repaired) is RoutineOutcomeKind.SUCCESS


def test_eat_and_sleep_confirmation_require_observable_effect() -> None:
    food = _item(FOOD_A, ItemKind.FOOD, ObservedItemPlacement.HELD_BY_SELF)
    observation = _observation(tick=5, hunger=40, items=(food,), inventory=(FOOD_A,))
    eat = Eat(FOOD_A)
    eat_attempt = _attempt(eat, observation)
    still_held = replace(
        observation,
        tick=6,
        occurrences=(_occurrence(5, "eat", other=FOOD_A),),
    )
    assert (
        classify_attempt_outcome(eat_attempt, still_held) is RoutineOutcomeKind.UNKNOWN
    )
    consumed = replace(
        still_held,
        self_body=replace(_self(still_held), inventory=()),
        items=(),
    )
    assert classify_attempt_outcome(eat_attempt, consumed) is RoutineOutcomeKind.SUCCESS
    tired = _observation(tick=5, fatigue=40)
    sleep = Sleep()
    sleep_attempt = _attempt(sleep, tired)
    slept = replace(
        tired,
        tick=6,
        self_body=replace(_self(tired), fatigue=Fatigue(20)),
        occurrences=(_occurrence(5, "sleep"),),
    )
    assert classify_attempt_outcome(sleep_attempt, slept) is RoutineOutcomeKind.SUCCESS


def test_routine_hit_never_adds_training_evidence() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    entry = _entry(key, observation, ticks=(2, 3, 4))
    state = _state(entry)
    attempt = _attempt(
        Move(FIELD),
        observation,
        routine=True,
    )
    updated = record_attempt_outcome(state, attempt, RoutineOutcomeKind.SUCCESS)
    assert updated.entries == state.entries
    assert updated.attempt is None


def test_native_success_adds_bounded_evidence_only_once() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    state = _state(_entry(key, observation, ticks=(2, 3, 4)))
    attempt = _attempt(Move(FIELD), observation)
    updated = record_attempt_outcome(state, attempt, RoutineOutcomeKind.SUCCESS)
    evidence = updated.entries[0].evidence
    assert len(evidence) == MAX_ROUTINE_EVIDENCE
    assert evidence[-1].tick == 5
    again = record_attempt_outcome(updated, attempt, RoutineOutcomeKind.SUCCESS)
    assert again.entries[0].evidence == evidence


def test_miss_and_rejection_retire_the_key_and_unknown_routine_does_too() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    state = _state(_entry(key, observation))
    attempt = _attempt(Move(FIELD), observation)
    assert record_attempt_outcome(state, attempt, RoutineOutcomeKind.MISS).entries == ()
    assert (
        record_attempt_outcome(state, attempt, RoutineOutcomeKind.REJECTED).entries
        == ()
    )
    assert (
        record_attempt_outcome(state, attempt, RoutineOutcomeKind.UNKNOWN).entries
        == state.entries
    )
    routine_attempt = replace(attempt, routine=True)
    assert (
        record_attempt_outcome(
            state, routine_attempt, RoutineOutcomeKind.UNKNOWN
        ).entries
        == ()
    )


def test_missing_self_cannot_qualify() -> None:
    observation = _observation(tick=5, exits=(_exit(),))
    key = _key(RoutineActionKind.MOVE, FIELD.value)
    state = _state(_entry(key, observation))
    no_self = replace(observation, self_body=None)
    assert build_routine_context(no_self) is None
    assert (
        resolve_routine_candidate(state, no_self).reason
        is RoutineDecisionReason.NO_CONTEXT
    )


def test_silent_grounding_does_not_log_planner_selection(
    caplog: pytest.LogCaptureFixture,
) -> None:
    observation = _observation(tick=5, resources=(_resource(),))
    with caplog.at_level("DEBUG", logger="agents.cognition.production"):
        grounding = ground_supported_recipe(
            _beliefs("harvest_grain"), RecipeId("harvest_grain"), observation
        )
    assert grounding.reason is RecipeGroundingReason.SUPPORTED
    assert grounding.command is not None
    assert "production_command_selected" not in caplog.text
    with caplog.at_level("DEBUG", logger="agents.cognition.production"):
        command = compile_production_command(_beliefs("harvest_grain"), observation)
    assert command is not None
    assert "production_command_selected" in caplog.text


def test_candidate_rejects_inconsistent_selected_state() -> None:
    with pytest.raises(ValueError):
        RoutineCandidate(RoutineDecisionReason.SELECTED)
    with pytest.raises(ValueError):
        RoutineCandidate(
            RoutineDecisionReason.NO_EVIDENCE,
            command=Sleep(),
        )


def _goal(
    goal_id: str,
    *,
    status: object = None,
    relations: tuple[object, ...] = (),
) -> Goal:
    return Goal(
        GoalId(goal_id),
        OWNER,
        "goal",
        0.5,
        GoalStatus.ACTIVE if status is None else status,  # type: ignore[arg-type]
        horizon=GoalHorizon.CURRENT_INTENTION,
        relations=tuple(relations),  # type: ignore[arg-type]
    )


def _prior_state(
    observation: Observation,
    *,
    consecutive: int = 0,
    previous_health: float | None = None,
    previous_unwell: bool = False,
    attempt: RoutineAttempt | None = None,
) -> RoutineOwnerState:
    context = build_routine_context(observation)
    assert context is not None
    return RoutineOwnerState(
        OWNER,
        (),
        previous_tick=observation.tick,
        previous_context=context,
        attempt=attempt,
        consecutive_routine_invocations=consecutive,
        previous_health=previous_health,
        previous_unwell=previous_unwell,
    )


def test_danger_cues_veto_and_wake_only_when_fresh() -> None:
    observation = _observation(tick=5)
    attack = replace(
        observation,
        tick=6,
        occurrences=(_occurrence(5, "attack", role=ObservationAudienceRole.WITNESS),),
    )
    escalation = screen_observation(_prior_state(observation), attack)
    assert RoutineEscalationReason.DANGER in escalation.reasons
    assert RoutineWakeCue.THREAT in escalation.wake_cues
    death = replace(
        attack,
        occurrences=(_occurrence(5, "died", role=ObservationAudienceRole.WITNESS),),
    )
    assert (
        RoutineEscalationReason.DANGER
        in screen_observation(_prior_state(observation), death).reasons
    )
    unwell = replace(
        observation,
        tick=6,
        self_body=replace(_self(observation), symptom_cue="unwell"),
    )
    assert (
        RoutineEscalationReason.DANGER
        in screen_observation(_prior_state(observation), unwell).reasons
    )
    drop = replace(
        observation,
        tick=6,
        self_body=replace(_self(observation), health=Health(90)),
    )
    dropped = screen_observation(_prior_state(observation, previous_health=100), drop)
    assert RoutineEscalationReason.DANGER in dropped.reasons
    assert RoutineWakeCue.THREAT in dropped.wake_cues
    critical = replace(
        observation,
        tick=6,
        self_body=replace(_self(observation), health=Health(20)),
    )
    assert (
        RoutineEscalationReason.DANGER
        in screen_observation(
            _prior_state(observation, previous_health=21), critical
        ).reasons
    )


def test_steady_hazard_vetoes_without_adding_a_wake() -> None:
    hazard = next(
        iter(__import__("world.environment", fromlist=["HazardKind"]).HazardKind)
    )
    previous = replace(_observation(tick=5), hazard_kinds=(hazard,))
    current = replace(previous, tick=6)
    escalation = screen_observation(_prior_state(previous), current)
    assert RoutineEscalationReason.DANGER in escalation.reasons
    assert RoutineWakeCue.THREAT not in escalation.wake_cues
    fresh = replace(_observation(tick=5), hazard_kinds=())
    new = replace(fresh, tick=6, hazard_kinds=(hazard,))
    new_escalation = screen_observation(_prior_state(fresh), new)
    assert RoutineWakeCue.THREAT in new_escalation.wake_cues
    assert RoutineWakeCue.ENVIRONMENTAL_CHANGE in new_escalation.wake_cues


def test_social_input_uses_delivered_speech_and_hostility() -> None:
    from world.communications import origin_utterance

    observation = _observation(tick=5)
    speaker = EntityId("body-other")
    communication = ObservedCommunication(
        ObservationProvenance(
            ObservationSourceKind.COMMUNICATION, 5, EventId("event-talk")
        ),
        speaker,
        EntityId("body-1"),
        origin_utterance(text="hello", speaker_id=speaker),
        "talk",
    )
    addressed = replace(observation, tick=6, communications=(communication,))
    escalation = screen_observation(_prior_state(observation), addressed)
    assert RoutineEscalationReason.SOCIAL_INPUT in escalation.reasons
    assert RoutineWakeCue.SOCIAL_INTERACTION in escalation.wake_cues
    hostile = replace(
        observation,
        tick=6,
        occurrences=(_occurrence(5, "public_good_opposed"),),
    )
    assert (
        RoutineEscalationReason.SOCIAL_INPUT
        in screen_observation(_prior_state(observation), hostile).reasons
    )


def test_novelty_ignores_quantities_and_known_origin_moves() -> None:
    base = _observation(tick=5, resources=(_resource(5.0),), exits=(_exit(),))
    changed_quantity = replace(base, tick=6, resources=(_resource(2.0),))
    assert (
        RoutineEscalationReason.NOVEL_OBSERVATION
        not in screen_observation(_prior_state(base), changed_quantity).reasons
    )
    changed_stock = replace(
        base,
        tick=6,
        resources=(
            ObservedResource(
                EntityId("res-other"), "wood", ResourceKind.MATERIAL, 1.0, "u"
            ),
        ),
    )
    assert (
        RoutineEscalationReason.NOVEL_OBSERVATION
        in screen_observation(_prior_state(base), changed_stock).reasons
    )
    known = _state(
        _entry(_key(RoutineActionKind.MOVE, FIELD.value), base),
        _entry(
            _key(RoutineActionKind.MOVE, REALM.value, origin=FIELD),
            replace(base, tick=4),
        ),
    )
    state = replace(
        known,
        previous_context=build_routine_context(base),
    )
    moved = replace(
        base,
        tick=6,
        self_body=replace(_self(base), location_id=FIELD),
        exits=(_exit(REALM),),
    )
    assert (
        RoutineEscalationReason.NOVEL_OBSERVATION
        not in screen_observation(state, moved).reasons
    )
    unknown = replace(
        base,
        tick=6,
        self_body=replace(_self(base), location_id=EntityId("loc-9")),
        exits=(_exit(REALM),),
    )
    assert (
        RoutineEscalationReason.NOVEL_OBSERVATION
        in screen_observation(state, unknown).reasons
    )


def test_goal_change_competition_and_multiple_foci_veto() -> None:
    base = _observation(tick=5)
    prior_goals = (_goal("goal-a"),)
    current = replace(base, tick=6)
    changed = screen_observation(_prior_state(base), current, goals=(_goal("goal-b"),))
    assert RoutineEscalationReason.GOAL_CONFLICT in changed.reasons
    assert RoutineWakeCue.GOAL_TRANSITION in changed.wake_cues
    competing = (
        _goal(
            "goal-a",
            relations=(
                GoalRelationEdge(GoalRelationKind.COMPETES_WITH, GoalId("goal-b")),
            ),
        ),
        _goal("goal-b"),
    )
    assert (
        RoutineEscalationReason.GOAL_CONFLICT
        in screen_observation(
            _prior_state(
                base,
            ),
            current,
            goals=competing,
        ).reasons
    )
    assert (
        RoutineEscalationReason.GOAL_CONFLICT
        in screen_observation(
            _prior_state(base),
            current,
            goals=prior_goals,
            foci_ids=(GoalId("goal-a"), GoalId("goal-b")),
        ).reasons
    )
    assert (
        RoutineEscalationReason.GOAL_CONFLICT
        in screen_observation(
            _prior_state(base),
            current,
            goals=prior_goals,
            focus_id=GoalId("goal-b"),
            previous_focus_id=GoalId("goal-a"),
        ).reasons
    )


def test_reflection_refresh_and_previous_result_veto() -> None:
    observation = _observation(tick=6)
    state = _prior_state(_observation(tick=5), consecutive=4)
    escalation = screen_observation(state, observation, reflection_due=True)
    assert RoutineEscalationReason.REFLECTION_DUE in escalation.reasons
    assert RoutineEscalationReason.REFRESH_DUE in escalation.reasons
    assert (
        RoutineEscalationReason.UNEXPECTED_RESULT
        in screen_observation(state, observation, previous_result_signal=True).reasons
    )


def test_need_pressure_thresholds_are_kind_specific() -> None:
    urgent = _observation(tick=5, hunger=75)
    assert need_pressure_veto(urgent, None) is RoutineEscalationReason.NEED_PRESSURE
    hungry = _observation(tick=5, hunger=40)
    move = _key(RoutineActionKind.MOVE, FIELD.value)
    eat = _key(RoutineActionKind.EAT, "food")
    assert need_pressure_veto(hungry, move) is RoutineEscalationReason.NEED_PRESSURE
    assert need_pressure_veto(hungry, eat) is None
    thirsty = _observation(tick=5, hunger=40, thirst=40)
    assert need_pressure_veto(thirsty, eat) is RoutineEscalationReason.NEED_PRESSURE
    sleep = _key(RoutineActionKind.SLEEP, "-")
    tired = _observation(tick=5, fatigue=40)
    assert need_pressure_veto(tired, sleep) is None
    assert need_pressure_veto(tired, eat) is RoutineEscalationReason.NEED_PRESSURE


def test_overflowed_observation_escalates_as_novel() -> None:
    base = _observation(tick=5)
    crowded = replace(
        base,
        tick=6,
        exits=tuple(_exit(EntityId(f"loc-{index}")) for index in range(40)),
    )
    escalation = screen_observation(_prior_state(base), crowded)
    assert RoutineEscalationReason.NOVEL_OBSERVATION in escalation.reasons

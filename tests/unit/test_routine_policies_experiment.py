from dataclasses import replace

import pytest

from agents.cognition.deliberation import CommandPlanner
from agents.cognition.models import ActionPlan, CognitiveLoopInput
from agents.models import AgentId, Goal
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerStopPolicy,
    SimulationRunnerConfig,
)
from tests.simulation_helpers import make_location, make_weather
from tests.unit.test_simulation_runner_e2e import _config
from world.actions import Move, Wait
from world.identifiers import EntityId
from world.models import Item, PhysicalRules, default_physical_rules
from world.values import Fatigue, Hunger

START = EntityId("loc-1")
DESTINATION = EntityId("loc-2")


def _commute_config(*, routine: bool, ticks: int = 10) -> SimulationRunnerConfig:
    base = _config()
    body = replace(base.scenario.bodies[0], location_id=START)
    physical = replace(
        default_physical_rules(),
        metabolism_hunger=0,
        metabolism_thirst=0,
        metabolism_fatigue=0,
        move_fatigue=0.0,
        weather_period_ticks=64,
    )
    return replace(
        base,
        scenario=replace(
            base.scenario,
            bodies=(body,),
            locations=(
                make_location(START.value, adjacent=(DESTINATION,), shelter_factor=1.0),
                make_location(DESTINATION.value, adjacent=(START,), shelter_factor=1.0),
            ),
            weather=(make_weather(START.value), make_weather(DESTINATION.value)),
            physical_rules=physical,
        ),
        stop_policy=RunnerStopPolicy(max_ticks=ticks, stop_on_all_agents_terminal=True),
        routine_policy=RoutinePolicySpec() if routine else None,
    )


@pytest.fixture
def bouncing_planner(monkeypatch: pytest.MonkeyPatch) -> None:
    async def plan(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        exits = data.observation.exits
        command = Move(exits[0].destination_id) if exits else Wait()
        return ActionPlan(data.agent_id, command, 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)


@pytest.mark.asyncio
async def test_routine_treatment_skips_real_imagination_work(
    bouncing_planner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ticks = 10
    native = _commute_config(routine=False, ticks=ticks)
    treated = _commute_config(routine=True, ticks=ticks)
    async with await SimulationRunner.from_config(native) as runner:
        native_result = await runner.run()
        native_counters = runner._cognition_counters
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(treated) as runner:
            treated_result = await runner.run()
            treated_counters = runner._cognition_counters
    assert native_result.ticks_committed == treated_result.ticks_committed == ticks
    assert native_counters.cognition_invocations == ticks
    assert treated_counters.cognition_invocations == ticks
    assert treated_counters.imagination_evaluations < (
        native_counters.imagination_evaluations
    )
    assert "routine_policies_tick_finalized" in caplog.text
    assert "shortcut_count=1" in caplog.text


@pytest.mark.asyncio
async def test_treatment_twins_agree_and_native_stays_unchanged(
    bouncing_planner: None,
) -> None:
    ticks = 8
    config = _commute_config(routine=True, ticks=ticks)
    async with await SimulationRunner.from_config(config) as first:
        first_result = await first.run()
    async with await SimulationRunner.from_config(config) as second:
        second_result = await second.run()
    assert first_result.ticks_committed == second_result.ticks_committed
    assert first_result.objective_state_hash == second_result.objective_state_hash
    assert first_result.cognition_counters == second_result.cognition_counters


@pytest.mark.asyncio
async def test_routine_with_lod_and_scheduler_still_shortcuts(
    bouncing_planner: None,
) -> None:
    from agents.cognition.fidelity import CognitiveFidelityLevel
    from simulation.cognitive_lod import (
        CognitiveLodSpec,
        CognitiveLodTransition,
    )
    from simulation.event_driven_cognition import EventDrivenCognitionSpec

    config = _commute_config(routine=True, ticks=8)
    config = replace(
        config,
        cognitive_lod=CognitiveLodSpec(
            default_schedule=(CognitiveLodTransition(0, CognitiveFidelityLevel.LOW),)
        ),
        event_driven_cognition=EventDrivenCognitionSpec(max_idle_ticks=16),
    )
    async with await SimulationRunner.from_config(config) as runner:
        result = await runner.run()
    assert result.ticks_committed == 8
    counters = runner._cognition_counters
    assert counters.imagination_evaluations < counters.cognition_invocations


def test_reference_config_round_trips_through_v66() -> None:
    import json

    from experiments.reference_scenario import build_reference_scenario
    from simulation.runner_serialization import (
        decode_runner_config,
        encode_runner_config,
    )

    base = build_reference_scenario().config
    wrapped = replace(base, routine_policy=RoutinePolicySpec())
    payload = encode_runner_config(wrapped)
    document = json.loads(payload)
    assert document["base_config"] == json.loads(encode_runner_config(base))
    assert document["routine_policy"] == {"policy_id": "routine-policies.v1"}
    decoded = decode_runner_config(payload)
    assert decoded.schema_version == base.schema_version
    assert decoded.routine_policy == RoutinePolicySpec()
    assert encode_runner_config(decoded) == payload


def _single_owner_config(
    *,
    hunger: float = 0.0,
    fatigue: float = 0.0,
    items: tuple[Item, ...] = (),
    inventory: tuple[EntityId, ...] = (),
    physical: PhysicalRules | None = None,
    ticks: int = 8,
) -> SimulationRunnerConfig:
    base = _config()
    body = replace(
        base.scenario.bodies[0],
        hunger=Hunger(hunger),
        fatigue=Fatigue(fatigue),
        inventory=inventory,
    )
    rules = default_physical_rules() if physical is None else physical
    return replace(
        base,
        scenario=replace(
            base.scenario,
            bodies=(body,),
            items=items,
            physical_rules=rules,
        ),
        stop_policy=RunnerStopPolicy(max_ticks=ticks, stop_on_all_agents_terminal=True),
        routine_policy=RoutinePolicySpec(),
    )


def _food(entity_id: str, holder: EntityId) -> Item:
    from world.values import ItemKind, ItemLoad

    return Item(
        EntityId(entity_id),
        entity_id,
        ItemKind.FOOD,
        ItemLoad(1),
        holder_id=holder,
    )


@pytest.mark.asyncio
async def test_eat_routine_reaches_finalization(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from world.actions import Eat

    holder = EntityId("body-1")
    foods = tuple(_food(f"food-{index}", holder) for index in range(1, 5))
    config = _single_owner_config(
        hunger=40.0,
        items=foods,
        inventory=tuple(EntityId(f"food-{index}") for index in range(1, 5)),
        physical=replace(
            default_physical_rules(),
            eat_hunger_relief=0.0,
            metabolism_hunger=0,
            metabolism_thirst=0,
            metabolism_fatigue=0,
            hunger_damage=0.0,
            thirst_damage=0.0,
            fatigue_damage=0.0,
            exposure_damage=0.0,
        ),
    )

    async def plan(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        body = data.observation.self_body
        if body is not None and body.hunger.value >= 35:
            held = tuple(
                row.entity_id
                for row in data.observation.items
                if row.kind.value == "food" and row.placement.value == "held_by_self"
            )
            if held:
                return ActionPlan(
                    data.agent_id, Eat(min(held, key=lambda x: x.value)), 1.0
                )
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(config) as runner:
            result = await runner.run()
    assert result.ticks_committed == 8
    assert "shortcut_count=1" in caplog.text


@pytest.mark.asyncio
async def test_sleep_routine_reaches_finalization(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from world.actions import Sleep

    config = _single_owner_config(
        fatigue=40.0,
        physical=replace(
            default_physical_rules(),
            sleep_fatigue_recovery=1.0,
            metabolism_hunger=0,
            metabolism_thirst=0,
            metabolism_fatigue=0,
            hunger_damage=0.0,
            thirst_damage=0.0,
            fatigue_damage=0.0,
            exposure_damage=0.0,
        ),
    )

    async def plan(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        body = data.observation.self_body
        if body is not None and body.fatigue.value >= 35:
            return ActionPlan(data.agent_id, Sleep(), 1.0)
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(config) as runner:
            result = await runner.run()
    assert result.ticks_committed == 8
    assert "shortcut_count=1" in caplog.text


@pytest.mark.asyncio
async def test_harvest_routine_reaches_finalization(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from simulation.runner_models import ProductionKnowledgeMode
    from world.actions import Harvest
    from world.identifiers import RecipeId
    from world.models import Resource
    from world.production import example_production_catalog
    from world.values import ResourceKind

    base = _config()
    body = replace(base.scenario.bodies[0], location_id=START)
    cognition = replace(
        base.agents[0].cognition,
        production_knowledge_mode=ProductionKnowledgeMode.DETERMINISTIC,
        production_catalog=example_production_catalog(),
    )
    resource = Resource(
        EntityId("res-wood"),
        "wood",
        ResourceKind.MATERIAL,
        START,
        20.0,
        20.0,
        0.0,
    )
    config = replace(
        base,
        schema_version="runner-config-v13",
        agents=(replace(base.agents[0], cognition=cognition),),
        scenario=replace(
            base.scenario,
            bodies=(body,),
            locations=(make_location(START.value),),
            weather=(make_weather(START.value),),
            resources=(resource,),
            physical_rules=replace(
                default_physical_rules(),
                metabolism_hunger=0,
                metabolism_thirst=0,
                metabolism_fatigue=0,
                hunger_damage=0.0,
                thirst_damage=0.0,
                fatigue_damage=0.0,
                exposure_damage=0.0,
            ),
        ),
        stop_policy=RunnerStopPolicy(max_ticks=10, stop_on_all_agents_terminal=True),
        routine_policy=RoutinePolicySpec(),
    )

    async def plan(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        visible = [row for row in data.observation.resources if row.quantity >= 1]
        command = (
            Harvest(RecipeId("harvest_wood"), visible[0].entity_id)
            if visible
            else Wait()
        )
        return ActionPlan(data.agent_id, command, 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(config) as runner:
            result = await runner.run()
            counters = runner._cognition_counters
    assert result.ticks_committed == 10
    assert counters.imagination_evaluations < counters.cognition_invocations
    assert "shortcut_count=1" in caplog.text


@pytest.mark.asyncio
async def test_repair_routine_reaches_finalization(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from simulation.runner_models import ProductionKnowledgeMode
    from world.actions import Build, Repair
    from world.identifiers import RecipeId
    from world.models import Item
    from world.production import (
        ProductionCatalog,
        ShelterProduct,
        StructureKind,
        example_production_catalog,
    )
    from world.values import ItemKind, ItemLoad

    base = _config()
    inventory = tuple(EntityId(f"wood-{index}") for index in range(10))
    body = replace(base.scenario.bodies[0], location_id=START, inventory=inventory)
    items = tuple(
        Item(
            EntityId(f"wood-{index}"),
            f"wood-{index}",
            ItemKind.MATERIAL,
            ItemLoad(1),
            holder_id=body.entity_id,
        )
        for index in range(10)
    )
    recipes = tuple(
        replace(
            recipe,
            output=ShelterProduct(StructureKind.SHELTER, initial_integrity=0.1),
        )
        if recipe.recipe_id.value == "build_shelter"
        else recipe
        for recipe in example_production_catalog().recipes
    )
    catalog = ProductionCatalog(recipes)
    cognition = replace(
        base.agents[0].cognition,
        production_knowledge_mode=ProductionKnowledgeMode.DETERMINISTIC,
        production_catalog=catalog,
    )
    config = replace(
        base,
        schema_version="runner-config-v13",
        agents=(replace(base.agents[0], cognition=cognition),),
        scenario=replace(
            base.scenario,
            bodies=(body,),
            items=items,
            locations=(make_location(START.value),),
            weather=(make_weather(START.value),),
            physical_rules=replace(
                default_physical_rules(),
                metabolism_hunger=0,
                metabolism_thirst=0,
                metabolism_fatigue=0,
                hunger_damage=0.0,
                thirst_damage=0.0,
                fatigue_damage=0.0,
                exposure_damage=0.0,
                move_fatigue=0.0,
            ),
        ),
        stop_policy=RunnerStopPolicy(max_ticks=10, stop_on_all_agents_terminal=True),
        routine_policy=RoutinePolicySpec(),
    )

    async def plan(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        shelters = [
            row for row in data.observation.structures if row.kind.value == "shelter"
        ]
        held = [
            row
            for row in data.observation.items
            if row.kind.value == "material" and row.placement.value == "held_by_self"
        ]
        if not shelters and held:
            return ActionPlan(data.agent_id, Build(RecipeId("build_shelter")), 1.0)
        if shelters and shelters[0].integrity < 1 and held:
            return ActionPlan(
                data.agent_id,
                Repair(RecipeId("repair_shelter"), shelters[0].entity_id),
                1.0,
            )
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(config) as runner:
            result = await runner.run()
            counters = runner._cognition_counters
    assert result.ticks_committed == 10
    assert counters.imagination_evaluations < counters.cognition_invocations
    assert "shortcut_count=1" in caplog.text


def _competing_goals(agent_id: AgentId) -> tuple[Goal, ...]:
    from agents.models import (
        Goal,
        GoalHorizon,
        GoalId,
        GoalRelationEdge,
        GoalRelationKind,
        GoalStatus,
    )

    return (
        Goal(
            GoalId("goal-a"),
            agent_id,
            "reach the field",
            0.5,
            GoalStatus.ACTIVE,
            horizon=GoalHorizon.CURRENT_INTENTION,
            relations=(
                GoalRelationEdge(GoalRelationKind.COMPETES_WITH, GoalId("goal-b")),
            ),
        ),
        Goal(
            GoalId("goal-b"),
            agent_id,
            "stay at camp",
            0.5,
            GoalStatus.ACTIVE,
            horizon=GoalHorizon.CURRENT_INTENTION,
        ),
    )


@pytest.mark.asyncio
async def test_goal_conflict_escalates_after_training(
    bouncing_planner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = _commute_config(routine=True, ticks=8)
    owner = config.agents[0]
    config = replace(
        config,
        agents=(replace(owner, initial_goals=_competing_goals(owner.agent_id)),),
    )
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(config) as runner:
            result = await runner.run()
            state = runner._routine_states[owner.agent_id]
    assert result.ticks_committed == 8
    assert any(len(entry.evidence) >= 3 for entry in state.entries)
    assert "goal_conflict" in caplog.text


def _social_eat_config(*, ticks: int = 8) -> SimulationRunnerConfig:
    from simulation.runner_models import AgentCognitionSpec, AgentRunnerSpec
    from tests.simulation_helpers import alive_body

    holder = EntityId("body-1")
    foods = tuple(_food(f"food-{index}", holder) for index in range(1, 5))
    config = _single_owner_config(
        hunger=40.0,
        items=foods,
        inventory=tuple(EntityId(f"food-{index}") for index in range(1, 5)),
        physical=replace(
            default_physical_rules(),
            eat_hunger_relief=0.0,
            metabolism_hunger=0,
            metabolism_thirst=0,
            metabolism_fatigue=0,
            hunger_damage=0.0,
            thirst_damage=0.0,
            fatigue_damage=0.0,
            exposure_damage=0.0,
        ),
        ticks=ticks,
    )
    body_two = alive_body("body-2")
    agent_two = AgentId("agent-2")
    return replace(
        config,
        scenario=replace(config.scenario, bodies=(*config.scenario.bodies, body_two)),
        agents=(
            config.agents[0],
            AgentRunnerSpec(
                agent_id=agent_two,
                entity_id=body_two.entity_id,
                cognition=AgentCognitionSpec(agent_id=agent_two),
            ),
        ),
    )


@pytest.mark.asyncio
async def test_addressed_speech_escalates_after_training(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from world.actions import Eat, Talk
    from world.communications import origin_utterance

    config = _social_eat_config()
    listener = EntityId("body-1")
    speaker = EntityId("body-2")

    async def plan(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        if data.agent_id == AgentId("agent-2"):
            return ActionPlan(
                data.agent_id,
                Talk(
                    listener,
                    origin_utterance(text="hello", speaker_id=speaker),
                ),
                1.0,
            )
        body = data.observation.self_body
        if body is not None and body.hunger.value >= 35:
            held = tuple(
                row.entity_id
                for row in data.observation.items
                if row.kind.value == "food" and row.placement.value == "held_by_self"
            )
            if held:
                return ActionPlan(
                    data.agent_id, Eat(min(held, key=lambda item: item.value)), 1.0
                )
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", plan)
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(config) as runner:
            result = await runner.run()
            state = runner._routine_states[AgentId("agent-1")]
    assert result.ticks_committed == 8
    assert any(len(entry.evidence) >= 3 for entry in state.entries)
    assert "social_input" in caplog.text


@pytest.mark.asyncio
async def test_health_drop_escalates_after_training(
    bouncing_planner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from world.values import Thirst

    config = _commute_config(routine=True, ticks=8)
    body = replace(
        config.scenario.bodies[0],
        thirst=Thirst(100),
    )
    config = replace(
        config,
        scenario=replace(
            config.scenario,
            bodies=(body,),
            physical_rules=replace(
                config.scenario.physical_rules,
                metabolism_thirst=0,
                thirst_damage=10.0,
                hunger_damage=0.0,
                fatigue_damage=0.0,
                exposure_damage=0.0,
            ),
        ),
    )
    with caplog.at_level("DEBUG", logger="simulation.runner"):
        async with await SimulationRunner.from_config(config) as runner:
            result = await runner.run()
            state = runner._routine_states[config.agents[0].agent_id]
    assert result.ticks_committed == 8
    assert any(len(entry.evidence) >= 3 for entry in state.entries)
    assert "danger" in caplog.text

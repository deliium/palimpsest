"""Run one native scenario and publish the observer comparison sidecar."""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from agents.models import AgentId
from experiments.reference_scenario import (
    BODY_NYX,
    BODY_SOREN,
    LOC_CAMP,
    build_reference_scenario,
)
from research_runner.observer_comparison_composition import (
    run_and_publish_observer_comparison,
)
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    MortalityMode,
    RunnerPersistenceSpec,
)
from world.actions import AgentCommand, Move, Talk, Wait
from world.communications import origin_utterance
from world.identifiers import EntityId


class _ComparisonInterventions:
    """Co-locate the reference bodies, then force one speech edge per tick."""

    def __init__(self, agents: tuple[tuple[AgentId, EntityId], ...]) -> None:
        self._agents = agents
        self._index = {agent_id: index for index, (agent_id, _) in enumerate(agents)}

    def maybe_replace(
        self, *, tick: int, agent_id: AgentId, proposed_command: object
    ) -> AgentCommand:
        del proposed_command
        index = self._index.get(agent_id)
        if index is None:
            return Wait()
        _, sender = self._agents[index]
        if tick < 4 and str(sender) not in {BODY_SOREN, BODY_NYX}:
            return Move(destination_id=EntityId(LOC_CAMP))
        if tick < 4:
            return Wait()
        _, recipient = self._agents[(index + 1) % len(self._agents)]
        return Talk(
            recipient_id=recipient,
            utterance=origin_utterance(
                text="comparison contact",
                speaker_id=sender,
                communication_id=f"cmp-{tick}-{agent_id.value}",
            ),
        )


async def _publish(
    root: Path, database_url: str, run_id: str, *, max_ticks: int
) -> dict[str, Any]:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from persistence import (
        create_run_repository,
        create_snapshot_repository,
        create_tick_journal_repository,
    )
    from simulation.replay import ReplayService

    engine = create_async_engine(database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        reference = build_reference_scenario(max_ticks=max_ticks)
        config = replace(
            reference.config,
            mortality_mode=MortalityMode.DISABLED,
            persistence=RunnerPersistenceSpec(durable=True),
        )
        agent_entities = tuple(
            (agent.agent_id, agent.entity_id) for agent in config.agents
        )
        journal = create_tick_journal_repository(session_factory)
        replay = ReplayService(
            create_run_repository(session_factory),
            journal,
            create_snapshot_repository(session_factory),
        )
        factories = RunnerDependencyFactories(
            run_repository=create_run_repository(session_factory),
            journal=journal,
        )
        runner = await SimulationRunner.from_config(
            config, run_id=RunId(run_id), factories=factories
        )
        runner.set_intervention_arbiter(_ComparisonInterventions(agent_entities))
        async with runner:
            outcome = await run_and_publish_observer_comparison(
                runner,
                replay=replay,
                root=root,
                capture=True,
            )
        if outcome.get("status") != "published":
            raise RuntimeError(f"comparison_publication_failed:{outcome}")
        boundary = outcome.get("boundary")
        if not isinstance(boundary, int):
            raise RuntimeError(f"comparison_publication_missing_boundary:{outcome}")
        return {
            "run_id": run_id,
            "boundary": boundary,
            "objective_revision": outcome.get("objective_revision"),
            "researcher_revision": outcome.get("researcher_revision"),
            "seal_reason": outcome.get("seal_reason"),
        }
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--max-ticks", type=int, default=64)
    args = parser.parse_args(argv)
    receipt = asyncio.run(
        _publish(
            Path(args.root),
            args.database_url,
            args.run_id,
            max_ticks=args.max_ticks,
        )
    )
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

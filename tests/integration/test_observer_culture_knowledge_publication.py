"""Durable publication and restart reads for culture-and-knowledge evidence."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from tests.benchmarks.harness import durable_factories, unique_run_id
from tests.unit.test_observer_culture_knowledge_capture import _runner_config

from experiments.observer_culture_knowledge_capture import (
    CultureKnowledgeCaptureOptions,
    run_with_culture_knowledge_capture,
)
from persistence import (
    create_run_repository,
    create_snapshot_repository,
    create_tick_journal_repository,
)
from persistence.observer_culture_knowledge_filesystem import (
    create_culture_knowledge_reader,
    create_culture_knowledge_writer,
)
from research_runner.observer_culture_knowledge_composition import (
    publish_observer_culture_knowledge,
)
from simulation.replay import ReplayService
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    CulturalNarrativeMode,
    RunnerPersistenceSpec,
    SemanticNamingMode,
    SocialConventionMode,
    SocialNormMode,
)

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_durable_culture_publication_and_restart_read(
    database_resources: object, tmp_path: Path
) -> None:
    session_factory = database_resources.session_factory  # type: ignore[attr-defined]
    run_id = unique_run_id("v4-62-culture")
    base = _runner_config(max_ticks=64)
    config = replace(
        base,
        agents=tuple(
            replace(
                agent,
                cognition=replace(
                    agent.cognition,
                    semantic_naming_mode=SemanticNamingMode.DETERMINISTIC,
                    cultural_narrative_mode=CulturalNarrativeMode.DETERMINISTIC,
                    social_norm_mode=SocialNormMode.DETERMINISTIC,
                    social_convention_mode=SocialConventionMode.DETERMINISTIC,
                ),
            )
            for agent in base.agents
        ),
        persistence=RunnerPersistenceSpec(durable=True),
    )
    runner = await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=durable_factories(session_factory),
    )
    async with runner:
        captured = await run_with_culture_knowledge_capture(
            runner, CultureKnowledgeCaptureOptions()
        )
    assert captured.capture is not None
    assert captured.capture.samples
    assert captured.capture.samples[-1].boundary_tick == 64

    replay = ReplayService(
        create_run_repository(session_factory),
        create_tick_journal_repository(session_factory),
        create_snapshot_repository(session_factory),
    )
    root = tmp_path / "store"
    outcome = await publish_observer_culture_knowledge(
        captured.capture,
        replay,
        create_culture_knowledge_writer(root),
    )
    assert outcome["status"] == "published", outcome
    assert outcome["boundary"] == 64
    projections = outcome["projections"]
    assert isinstance(projections, int)
    assert projections >= 1

    reader = create_culture_knowledge_reader(root)
    scopes = reader.list_scopes(run_id.value)
    assert scopes
    researcher = next(scope for scope in scopes if scope.view.value == "researcher")
    stored = reader.read(
        run_id.value,
        researcher.family,
        researcher.view,
        researcher.owner_id,
        researcher.revision,
    )
    assert stored is not None
    assert stored.projection.boundaries[-1].boundary == 64
    families = {
        scope.family.value for scope in scopes if scope.view.value == "researcher"
    }
    assert families == {
        "technology_diffusion",
        "scientific_models",
        "cultural_narratives",
        "vocabulary",
        "ideology_like_clusters",
        "religion_like_clusters",
        "institutional_norms",
    }
    objective = {
        scope.family.value for scope in scopes if scope.view.value == "objective"
    }
    assert objective == families
    assert stored.manifest_digest == outcome["internal_digest"]

    restarted = create_culture_knowledge_reader(root)
    again = restarted.read(
        run_id.value,
        researcher.family,
        researcher.view,
        researcher.owner_id,
        researcher.revision,
    )
    assert again is not None
    assert again.projection == stored.projection

    off_runner = await SimulationRunner.from_config(
        replace(config, persistence=RunnerPersistenceSpec(durable=True)),
        run_id=unique_run_id("v4-62-culture-off"),
        factories=durable_factories(session_factory),
    )
    async with off_runner:
        off = await run_with_culture_knowledge_capture(off_runner)
    assert off.status == "disabled"
    assert off.result.objective_state_hash == captured.result.objective_state_hash
    assert off.result.stop_reason is captured.result.stop_reason
    assert off.result.ticks_committed == captured.result.ticks_committed

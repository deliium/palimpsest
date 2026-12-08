"""Read-side probes against the actual observer, analytics and durable stacks."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any, cast
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from analysis import network_metrics
from analysis.serialization import encode_metric_document
from api import observer_service
from api.app import create_app
from api.observer_replay_context import PersistenceObserverReplayContextSource
from api.observer_service import ObserverReadService
from experiments import civilization_analytics_publication, path_dependence_evidence
from experiments.civilization_analytics_capture import (
    CivilizationAnalyticsCaptureResult,
)
from experiments.civilization_analytics_sources import align_civilization_evidence
from infrastructure.database import DatabaseResources
from infrastructure.settings import LogLevel, Settings
from observer.adapt import adapt_events
from observer.layout import ObserverLayoutCatalog
from observer.project import project_frame
from persistence import civilization_analytics_filesystem as analytics_store
from persistence import (
    create_pending_finalization_repository,
    create_run_control_repository,
)
from persistence.civilization_analytics_filesystem import (
    create_civilization_analytics_publisher,
)
from simulation.civilization_analytics_models import CivilizationAnalyticsSnapshotRef
from simulation.clock import Tick
from simulation.engine import WorldEngine
from simulation.fork_checkpoint import FinalizedResearchBoundary
from simulation.observer_facts import scene_from_facts
from simulation.persistence import ReplayRequest
from simulation.runner import SimulationRunner
from simulation.runner_serialization import objective_projection_hash
from simulation.serialization import encode_domain
from tests.benchmarks.v4_population_parity import (
    canonical_json,
    compare_population_replay,
    detached_digest,
    digest,
)
from tests.benchmarks.v4_population_profiling import PopulationProbe

_INSPECT = "population-local-inspection-probe"
_DEBUG = "population-local-debug-probe-token"
_LAYOUT = ObserverLayoutCatalog(
    layout_id="population-v1", schema_version="observer-layout-v1", specs=()
)


async def _request(
    client: httpx.AsyncClient,
    path: str,
    params: Mapping[str, str | int],
    token: str,
) -> tuple[Any, float, int]:
    started = perf_counter()
    response = await client.get(
        path, params=params, headers={"x-palimpsest-token": token}
    )
    elapsed = (perf_counter() - started) * 1000
    if response.status_code != 200:
        raise ValueError(f"population_read_status_{response.status_code}")
    return response.json(), elapsed, len(response.content)


def observation_oracle(engine: WorldEngine) -> str:
    rows = engine.project_detached_observations().observations
    return digest(
        canonical_json(
            [
                digest(encode_domain(row))
                for row in sorted(
                    rows, key=lambda observation: observation.observer_id.value
                )
            ]
        )
    )


async def _check_replay(
    service: ObserverReadService,
    resources: DatabaseResources,
    runner: SimulationRunner,
    live_oracles: dict[int, str],
    first_admission: int | None,
) -> dict[str, Any]:
    run_id = runner.run_id
    horizon = runner.ticks_committed
    context = await PersistenceObserverReplayContextSource(
        create_run_control_repository(resources.session_factory)
    ).read_context(run_id.value)
    if (
        context is None
        or context.population_lifecycle is None
        or context.new_agent_initialization is None
    ):
        raise ValueError("population_replay_context_missing")
    targets = {target for target in (31, 32, 63, horizon) if target <= horizon}
    if first_admission is not None:
        targets.update((first_admission - 1, first_admission))
    checkpoint = runner.export_runtime_checkpoint()
    index = {row.tick + 1: row for row in checkpoint.finalized_tick_receipts}
    live_targets: dict[str, dict[str, str | None]] = {}
    restored_targets: dict[str, dict[str, str | None]] = {}
    missing_observations = []
    for boundary in sorted(targets):
        outcome = await service.replay.replay(
            ReplayRequest(
                run_id,
                Tick(boundary),
                population_lifecycle=context.population_lifecycle,
                new_agent_initialization=context.new_agent_initialization,
                kinship_spec=context.kinship_spec,
            )
        )
        restored = outcome.engine
        if restored is None or restored.tick.value != boundary:
            raise ValueError("population_replay_boundary_missing")
        objective = objective_projection_hash(restored.detached_objective_projection())
        observation = observation_oracle(restored)
        live_observation = live_oracles.get(boundary)
        if live_observation is None:
            missing_observations.append(str(boundary))
        live_targets[str(boundary)] = {
            "objective": index[boundary].objective_state_hash,
            "observations": live_observation,
        }
        restored_targets[str(boundary)] = {
            "objective": objective,
            "observations": observation,
        }
    classification = compare_population_replay(live_targets, restored_targets)
    head = await service.replay.head(run_id)
    negative_status = "no_admitted_entry"
    if first_admission is not None:
        without_context = await service.replay.replay(
            ReplayRequest(run_id, Tick(first_admission))
        )
        negative_status = without_context.result.status.value
        if without_context.engine is not None:
            negative_status = "restored_without_context"
    pending = await create_pending_finalization_repository(
        resources.session_factory
    ).list_pending_for_run(run_id=run_id)
    events = runner.engine.export_events().events
    if (
        pending
        or head.next_tick.value != horizon
        or head.last_commit_hash is None
        or not events
        or head.latest_event_sequence != events[-1].sequence
    ):
        raise ValueError("population_durable_head_unverified")
    diverged = bool(
        classification["objective_mismatches"]
        or classification["observation_divergences"]
    )
    return {
        "status": (
            "incomplete"
            if missing_observations
            else ("divergence" if diverged else "verified")
        ),
        "missing_observations": missing_observations,
        "targets": restored_targets,
        "live": live_targets,
        "classification": classification,
        "without_run_control_context": negative_status,
        "head": detached_digest(head),
    }


async def _observer(
    client: httpx.AsyncClient, base: str, horizon: int
) -> tuple[dict[str, Any], dict[str, str]]:
    path = f"{base}/observer/state"
    denied = await client.get(path, params={"tick": 31})
    if denied.status_code not in (401, 403):
        raise ValueError("population_observer_authorization_unverified")
    hashes: dict[str, str] = {}

    async def read(tick: int) -> tuple[float, int]:
        data, elapsed, size = await _request(client, path, {"tick": tick}, _INSPECT)
        if data["world"]["tick"] != tick:
            raise ValueError("population_observer_boundary_mismatch")
        fingerprint = digest(canonical_json(data))
        if hashes.setdefault(str(tick), fingerprint) != fingerprint:
            raise ValueError("population_observer_repeat_divergence")
        return elapsed, size

    cold = await read(31)
    targets = (31, horizon)
    await read(horizon)
    warm = [await read(targets[index % 2]) for index in range(32)]
    return {"cold": cold, "warm": warm, "samples_per_boundary": 16}, hashes


async def _analytics(
    client: httpx.AsyncClient, base: str, revision: str, horizon: int
) -> tuple[dict[str, Any], dict[str, str]]:
    root = f"{base}/civilization-analytics"
    params: dict[str, str | int] = {"snapshot": revision}
    denied = await client.get(
        root, params=params, headers={"x-palimpsest-token": _INSPECT}
    )
    if denied.status_code not in (401, 403):
        raise ValueError("population_analytics_authorization_unverified")
    hashes: dict[str, str] = {}

    async def read(
        section: str,
        suffix: str,
        selectors: Mapping[str, str | int],
        expected_offset: int | None = None,
    ) -> tuple[tuple[float, int], str | None]:
        data, elapsed, size = await _request(client, root + suffix, selectors, _DEBUG)
        if data["snapshot_digest"] != revision or data["ticks_committed"] != horizon:
            raise ValueError("population_analytics_revision_mismatch")
        cursor = None
        if expected_offset is not None:
            if data["offset"] != expected_offset or len(data["items"]) != 1:
                raise ValueError("population_analytics_page_mismatch")
            cursor = data.pop("next_cursor")
            data["has_next"] = cursor is not None
        fingerprint = digest(canonical_json(data))
        if hashes.setdefault(section, fingerprint) != fingerprint:
            raise ValueError("population_analytics_repeat_divergence")
        return (elapsed, size), cursor

    cold_summary, _ = await read("summary", "", params)
    first_page = {**params, "limit": 1}
    cold_windows, cursor = await read("windows_0", "/windows", first_page, 0)
    if not isinstance(cursor, str) or not cursor:
        raise ValueError("population_analytics_next_page_missing")
    second_page = {**first_page, "cursor": cursor}
    await read("windows_1", "/windows", second_page, 1)
    summary = [(await read("summary", "", params))[0] for _ in range(32)]
    pages = (first_page, second_page)
    windows = [
        (await read(f"windows_{offset}", "/windows", pages[offset], offset))[0]
        for offset in (i % 2 for i in range(32))
    ]
    return {
        "analytics_summary": {"cold": cold_summary, "warm": summary},
        "analytics_windows": {
            "cold": cold_windows,
            "warm": windows,
            "samples_per_page": 16,
        },
    }, hashes


def _publish(
    capture: CivilizationAnalyticsCaptureResult,
    root: Path,
    probe: PopulationProbe,
) -> tuple[CivilizationAnalyticsSnapshotRef | None, dict[str, Any], float | None]:
    if capture.harvest is None:
        return (
            None,
            {
                "status": capture.status,
                "reason": capture.reason_code,
                "native_complete": False,
            },
            None,
        )
    harvest = capture.harvest
    with ExitStack() as patches:
        if probe.profiled:
            for attribute, span in (
                ("align_civilization_evidence", "analytics.align"),
                ("detect_window", "analytics.detect"),
                ("build_civilization_history", "analytics.history"),
            ):
                probe.wrap(patches, civilization_analytics_publication, attribute, span)
            probe.wrap(
                patches,
                analytics_store,
                "encode_civilization_analytics_snapshot",
                "analytics.encode",
            )
        publisher = create_civilization_analytics_publisher(root)
        assert publisher is not None
        if probe.profiled:
            probe.wrap(patches, type(publisher), "publish", "analytics.publish")
        started = perf_counter()
        ref = civilization_analytics_publication.publish_civilization_analytics(
            capture, publisher
        )
        elapsed = (perf_counter() - started) * 1000
    windows = align_civilization_evidence(harvest)
    expected = list(range(0, harvest.ticks_committed + 1, 32))
    native = (
        capture.status == "complete"
        and len(windows) == len(expected) - 1
        and [row.boundary_tick for row in harvest.physical_boundaries]
        == list(range(harvest.ticks_committed + 1))
        and [
            row.boundary_tick
            for row in harvest.cultural_frames
            if row.boundary_tick % 32 == 0
        ]
        == expected
        and [row.boundary_tick for row in harvest.institution_boundaries] == expected
        and all(
            row.status == "complete" for window in windows for row in window.coverage
        )
    )
    return (
        ref,
        {
            "status": capture.status,
            "reason": capture.reason_code,
            "native_complete": native,
            "windows": len(windows),
            "physical_boundaries": len(harvest.physical_boundaries),
            "cultural_frames": len(harvest.cultural_frames),
            "cultural_cutoffs": [
                row.boundary_tick
                for row in harvest.cultural_frames
                if row.boundary_tick % 32 == 0
            ],
            "institution_boundaries": len(harvest.institution_boundaries),
            "typed_events": len(harvest.events),
            "culture_links": sum(len(window.cultural_links) for window in windows),
            "cultural_native_rows": sum(
                len(getattr(channel.ledger, attribute, ()))
                for frame in harvest.cultural_frames
                if frame.boundary_tick >= 32
                for owner in frame.owners
                for channel in owner.channels
                if channel.ledger is not None
                for attribute in (
                    "entries",
                    "beliefs",
                    "variants",
                    "terms",
                    "conventions",
                )
            ),
            "organization_rows": sum(
                len(cast(Any, bundle.organization_concepts).concepts)
                for boundary in harvest.institution_boundaries
                if boundary.boundary_tick >= 32
                for bundle in boundary.owner_ledgers
                if bundle.organization_concepts is not None
            ),
            "window_coverage": [
                {
                    row.lane: {
                        "status": row.status,
                        "observed": row.observed,
                        "expected": row.expected,
                    }
                    for row in window.coverage
                }
                for window in windows
            ],
        },
        elapsed,
    )


async def collect_read_evidence(
    runner: SimulationRunner,
    *,
    capture: CivilizationAnalyticsCaptureResult | None,
    resources: DatabaseResources | None,
    settings: Settings,
    output: Path,
    probe: PopulationProbe,
    live_oracles: dict[int, str],
    first_admission: int | None,
) -> dict[str, Any]:
    with probe.measure("observer.scene"):
        scene = scene_from_facts(runner.engine.detached_objective_facts())
    last_tick = runner.engine.last_tick_result
    events = (
        adapt_events(tuple(row.event for row in last_tick.events)) if last_tick else ()
    )
    with probe.measure("observer.project"):
        frame = project_frame(scene, _LAYOUT, mode="replay", events=events)
    oracles: dict[str, Any] = {"detached_frame": detached_digest(frame)}
    replay: dict[str, Any] = {"status": "unavailable", "reason": "memory_backend"}
    coverage: dict[str, Any] = {"status": "off", "native_complete": False}
    queries: dict[str, Any] = {}
    analytics_ms = None
    if resources is not None:
        with TemporaryDirectory(prefix="research-", dir=output) as directory:
            root = Path(directory)
            if capture is not None:
                with probe.measure("worker.verification"):
                    boundary = cast(
                        FinalizedResearchBoundary,
                        await runner.export_finalized_research_boundary(),
                    )
                with probe.measure("social.extract"):
                    rows = path_dependence_evidence._relationship_rows(boundary)
                owners = [row.owner_id.value for row in boundary.owners]
                with ExitStack() as wrappers:
                    if probe.profiled:
                        probe.wrap(
                            wrappers,
                            network_metrics,
                            "build_signed_trust_digraph",
                            "social.graph",
                        )
                    with probe.measure("social.metrics"):
                        document = network_metrics.compute_trust_network_structure(
                            rows,
                            run_id=runner.run_id.value,
                            input_revision="population-finalized",
                            agent_ids=owners,
                        )
                oracles["social_graph"] = digest(encode_metric_document(document))
                ref, coverage, analytics_ms = _publish(capture, root, probe)
                coverage["relationship_revisions"] = len(rows)
                coverage["relationship_vertices"] = len(owners)
                coverage["native_complete"] = (
                    coverage["native_complete"]
                    and any(row.logical_tick >= 32 for row in rows)
                    and coverage.get("organization_rows", 0) > 0
                    and coverage.get("cultural_native_rows", 0) > 0
                )
            else:
                ref = None
            app = create_app(
                settings.model_copy(
                    update={
                        "api_inspection_credential": SecretStr(_INSPECT),
                        "api_debug_enabled": True,
                        "api_debug_credential": SecretStr(_DEBUG),
                        "civilization_analytics_root": root,
                        "civilization_analytics_cursor_key": SecretStr(
                            "population-cursor-test-key-000000"
                        ),
                        "log_level": LogLevel.ERROR,
                    }
                ),
                attach_default_manager=False,
            )
            base = f"/v1/simulations/{runner.run_id.value}"
            async with (
                app.router.lifespan_context(app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://benchmark"
                ) as client,
            ):
                service = app.state.observer_service
                with probe.measure("observer.restore"):
                    replay = await _check_replay(
                        service, resources, runner, live_oracles, first_admission
                    )
                if capture is not None:
                    with ExitStack() as wrappers:
                        wrappers.enter_context(
                            patch.object(observer_service, "_layout", lambda _: _LAYOUT)
                        )
                        if probe.profiled:
                            probe.wrap(
                                wrappers,
                                ObserverReadService,
                                "_history",
                                "observer.restore",
                            )
                        (
                            queries["observer_state"],
                            oracles["observer_state"],
                        ) = await _observer(client, base, runner.ticks_committed)
                        if ref is not None:
                            oracles["snapshot"] = ref.digest
                            analytics, oracles["analytics"] = await _analytics(
                                client, base, ref.digest, runner.ticks_committed
                            )
                            queries.update(analytics)
    return {
        "replay": replay,
        "coverage": coverage,
        "read_oracles": oracles,
        "observer_counts": {
            "bodies": len(scene.bodies),
            "locations": len(scene.locations),
            "events": len(events),
            "semantic_types": len({event.type for event in events}),
            "boundary": scene.tick,
        },
        "queries": queries,
        "analytics_terminal_ms": analytics_ms,
    }

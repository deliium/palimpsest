"""Contract and qualification checks for the opt-in population benchmark."""

from __future__ import annotations

import os
import sys
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from time import sleep
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

import pytest

from agents.cognition.reflection import ReflectionSelectionOutput
from agents.models import AgentId
from infrastructure.settings import SettingsError
from llm.errors import LLMError
from llm.models import LLMMessage, LLMRequest, LLMRequestContext, MessageRole
from llm.recording.provider import RecordingMode
from simulation.agent_runtime import (
    AgentRuntime,
    AgentRuntimeStatus,
    PreparedObservation,
)
from simulation.lifecycle import TickToken
from simulation.models import RunId
from simulation.runner_serialization import encode_runner_config, scenario_fingerprint
from tests.benchmarks.v3_supervisor import read_heartbeat_boundary, write_heartbeat
from tests.benchmarks.v4_population_envelope import (
    MANIFEST_SCHEMA,
    THRESHOLDS,
    build_envelope,
    evaluate_tier,
)
from tests.benchmarks.v4_population_parity import (
    canonical_json,
    compare_population_replay,
    compare_population_twins,
    digest,
    fingerprint_population_outcome,
)
from tests.benchmarks.v4_population_profiling import (
    SAMPLE_CAP,
    PopulationProbe,
    Span,
    nearest_rank,
)
from tests.benchmarks.v4_population_provider import (
    PopulationProvider,
    run_selector_transport_probe,
    runner_provider_binding,
    select_reflection_probe,
)
from tests.benchmarks.v4_population_supervisor import (
    Budgets,
    _worker_result,
    disposable_database_name,
    load_document,
    seal,
    supervise,
)
from tests.benchmarks.v4_population_worker import (
    REQUEST_SCHEMA,
    RESULT_SCHEMA,
    load_request,
)
from tests.benchmarks.v4_population_workloads import (
    CAPACITY_LANES,
    SEEDS,
    TIERS,
    PopulationCell,
    PopulationLane,
    build_population_config,
)
from world.lifecycle import resolve_lifecycle_stage
from world.observations import Observation


@pytest.mark.parametrize("founders,ticks", [(32, 64), *((size, 128) for size in TIERS)])
@pytest.mark.parametrize("lane", CAPACITY_LANES)
def test_fixture_roster_regions_stocks_and_age_edges(
    lane: PopulationLane, founders: int, ticks: int
) -> None:
    cell = PopulationCell(lane, founders, 23, ticks)
    config = build_population_config(cell)
    scenario = config.scenario
    assert len(scenario.bodies) == len(config.agents) == founders
    assert len({row.agent_id for row in config.agents}) == founders
    assert {row.entity_id for row in config.agents} == {
        row.entity_id for row in scenario.bodies
    }
    assert all(row.agent_id == row.cognition.agent_id for row in config.agents)
    assert len(scenario.locations) == 4
    for location in scenario.locations:
        bodies = [
            row for row in scenario.bodies if row.location_id == location.entity_id
        ]
        resources = [
            row for row in scenario.resources if row.location_id == location.entity_id
        ]
        assert len(bodies) == founders // 4
        assert location.body_capacity.value == founders + max(4, founders // 32)
        assert len(resources) == 2
        assert all(
            row.quantity == row.maximum_quantity == 16 * len(bodies)
            and row.regeneration_per_tick == 0
            for row in resources
        )
    assert len(scenario.items) == (founders if lane is PopulationLane.RESEARCH else 0)
    assert config.regions_migration is not None
    assert len(config.regions_migration.regions) == 2
    assert len(config.regions_migration.routes) == 1
    lifecycle = config.population_lifecycle
    assert lifecycle is not None
    assert lifecycle.lifespan_ticks == 4 * ticks
    assert resolve_lifecycle_stage(5, lifecycle.stage_thresholds).value == "juvenile"
    assert resolve_lifecycle_stage(6, lifecycle.stage_thresholds).value == "adult"
    assert (
        resolve_lifecycle_stage(4 * ticks - 1, lifecycle.stage_thresholds).value
        == "adult"
    )
    assert not config.stop_policy.stop_on_all_agents_terminal
    assert config.generational_run is not None
    assert not config.generational_run.stop_on_extinction


def test_closed_lanes_determinism_and_same_config_provider_pair() -> None:
    core = PopulationCell(PopulationLane.CORE, 32, 23, 64)
    config = build_population_config(core)
    durable = build_population_config(replace(core, lane=PopulationLane.DURABLE))
    assert scenario_fingerprint(config) == scenario_fingerprint(durable)
    assert replace(durable, persistence=config.persistence) == config
    assert encode_runner_config(config) == encode_runner_config(
        build_population_config(core)
    )
    assert encode_runner_config(config) != encode_runner_config(
        build_population_config(replace(core, seed=47))
    )
    fake = replace(core, lane=PopulationLane.LLM_FAKE)
    replay = replace(core, lane=PopulationLane.LLM_REPLAY)
    assert fake.run_id == replay.run_id
    assert encode_runner_config(build_population_config(fake)) == encode_runner_config(
        build_population_config(replay)
    )
    with pytest.raises(ValueError, match="size_or_horizon"):
        PopulationCell(PopulationLane.LLM_REPLAY, 256, 23, 128)
    with pytest.raises(ValueError, match="invalid_population_cell_numbers"):
        PopulationCell(PopulationLane.CORE, cast(int, 128.0), 23, 128)


def test_canonical_request_is_closed_and_sealing_does_not_clobber(
    tmp_path: Path,
) -> None:
    cell = PopulationCell(PopulationLane.CORE, 32, 23, 64)
    path = tmp_path / "request.json"
    request = {**cell.identity(), "schema": REQUEST_SCHEMA, "mode": "reference"}
    checksum = seal(path, request)
    assert load_document(path) == (request, checksum)
    assert load_request(path) == (cell, "reference")
    with pytest.raises(FileExistsError):
        seal(path, {})
    assert load_document(path) == (request, checksum)
    malformed = tmp_path / "malformed.json"
    seal(malformed, {**request, "payload": "extra"})
    with pytest.raises(ValueError, match="invalid_population_request"):
        load_request(malformed)


def test_database_name_is_guarded_and_preserves_random_suffix() -> None:
    safe = "postgresql+asyncpg://test@localhost/" + "palimpsest_test_" + "x" * 44
    left, right = disposable_database_name(safe), disposable_database_name(safe)
    assert len(left) <= 63 and left != right
    assert left.startswith("palimpsest_test_")
    with pytest.raises(SettingsError):
        disposable_database_name("postgresql+asyncpg://test@localhost/palimpsest")


@pytest.mark.parametrize("kind", ["timeout", "artifact_limit"])
def test_supervisor_applies_limits(tmp_path: Path, kind: str) -> None:
    code = "import time; time.sleep(30)"
    budgets = Budgets(wall_seconds=0.2)
    if kind == "artifact_limit":
        code = (
            "from pathlib import Path; "
            f"Path({str(tmp_path / 'data')!r}).write_bytes(bytes(128)); " + code
        )
        budgets = Budgets(wall_seconds=5, artifact_bytes=64)
    record = supervise(
        tmp_path, (sys.executable, "-c", code), dict(os.environ), budgets
    )
    assert record["limit"] == kind
    assert record["exit_code"] != 0


def _json_files(root: Path) -> list[Path]:
    return list(root.rglob("*.json"))


def _process_alive(pid: int) -> bool:
    try:
        stat = (Path("/proc") / str(pid) / "stat").read_text()
    except OSError:
        return False
    return stat.split()[2] != "Z"


def test_worker_result_rejects_stale_heartbeat_and_invalid_response(
    tmp_path: Path,
) -> None:
    cell = PopulationCell(PopulationLane.CORE, 32, 23, 64)
    fixture = cell.manifest(build_population_config(cell))
    directory = tmp_path / "v3-core-32-23-reference"
    directory.mkdir()
    worker = {
        "schema": RESULT_SCHEMA,
        "mode": "reference",
        "fixture": fixture,
        "ticks": [{"tick": 0}, {"tick": 1}],
        "science": {},
    }
    (directory / "worker.json").write_bytes(canonical_json(worker))
    write_heartbeat(directory / "heartbeat.json", last_verified_boundary=1)
    stale = read_heartbeat_boundary(directory / "heartbeat.json")
    assert stale == 1
    with pytest.raises(ValueError, match="population_worker_result_invalid"):
        _worker_result(directory, cell, "reference", stale)
    worker["mode"] = "profiled"
    (directory / "worker.json").write_bytes(canonical_json(worker))
    with pytest.raises(ValueError, match="population_worker_result_invalid"):
        _worker_result(directory, cell, "reference", 2)


def test_supervise_terminates_descendant_process_group(tmp_path: Path) -> None:
    if not Path("/proc").is_dir():
        pytest.skip("procfs required for process-tree verification")
    pid_file = tmp_path / "grandchild.pid"
    code = (
        "import pathlib, subprocess, sys, time;"
        "child = subprocess.Popen("
        "[sys.executable, '-c', 'import time; time.sleep(30)']);"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid));"
        "time.sleep(30)"
    )
    record = supervise(
        tmp_path,
        (sys.executable, "-c", code),
        dict(os.environ),
        Budgets(wall_seconds=1.0),
    )
    assert record["limit"] == "timeout"
    for _ in range(60):
        if pid_file.exists():
            break
        sleep(0.05)
    assert pid_file.exists()
    pid = int(pid_file.read_text())
    for _ in range(60):
        if not _process_alive(pid):
            break
        sleep(0.05)
    assert not _process_alive(pid)


def test_timer_does_not_publish_incomplete_sample_percentiles() -> None:
    span = Span()
    for index in range(SAMPLE_CAP):
        span.record(index)
    assert span.summary()["p95_ms"] == nearest_rank(list(range(SAMPLE_CAP)), 0.95)
    span.record(20)
    summary = span.summary()
    assert summary["sample_count"] == SAMPLE_CAP
    assert summary["p95_ms"] is None
    assert summary["count"] == SAMPLE_CAP + 1
    with pytest.raises(ValueError, match="invalid_span_duration"):
        span.record(float("nan"))


def test_probe_wrapper_preserves_result_exception_and_single_invocation() -> None:
    class Target:
        def __init__(self) -> None:
            self.calls = 0

        def call(self, fail: bool = False) -> str:
            self.calls += 1
            if fail:
                raise RuntimeError("boom")
            return "ok"

    target = Target()
    probe = PopulationProbe(profiled=True)
    with ExitStack() as stack:
        probe.wrap(stack, Target, "call", "persistence.resolve")
        assert target.call() == "ok"
        assert target.call() == "ok"
        with pytest.raises(RuntimeError, match="boom"):
            target.call(fail=True)
    assert target.calls == 3
    assert probe.spans["persistence.resolve"].count == 3
    assert target.call() == "ok"


@pytest.mark.asyncio
async def test_async_probe_wrapper_preserves_exception_and_single_invocation() -> None:
    class Target:
        def __init__(self) -> None:
            self.calls = 0

        async def call(self, fail: bool = False) -> str:
            self.calls += 1
            if fail:
                raise ValueError("boom")
            return "ok"

    target = Target()
    probe = PopulationProbe(profiled=True)
    with ExitStack() as stack:
        probe.wrap(stack, Target, "call", "observer.restore")
        assert await target.call() == "ok"
        with pytest.raises(ValueError, match="boom"):
            await target.call(fail=True)
    assert target.calls == 2
    assert probe.spans["observer.restore"].count == 2


@pytest.mark.asyncio
async def test_cognition_oracle_counts_match_across_modes() -> None:
    async def exercise(
        profiled: bool,
    ) -> tuple[PopulationProbe, list[tuple[str, int]]]:
        probe = PopulationProbe(profiled=profiled)
        calls: list[tuple[str, int]] = []

        async def fake_prepare(
            runtime: Any, observation: Any, *, token: Any
        ) -> PreparedObservation:
            calls.append((runtime.agent_id.value, observation.tick))
            return object.__new__(PreparedObservation)

        terminal = SimpleNamespace(
            status=AgentRuntimeStatus.TERMINAL, agent_id=AgentId("agent-terminal")
        )
        active = SimpleNamespace(
            status=AgentRuntimeStatus.ACTIVE, agent_id=AgentId("agent-active")
        )
        observation = SimpleNamespace(tick=7)
        with patch.object(AgentRuntime, "prepare_observation", fake_prepare):
            with probe.install():
                await AgentRuntime.prepare_observation(
                    cast(AgentRuntime, terminal),
                    cast(Observation, observation),
                    token=cast(TickToken, None),
                )
                await AgentRuntime.prepare_observation(
                    cast(AgentRuntime, active),
                    cast(Observation, observation),
                    token=cast(TickToken, None),
                )
                with pytest.raises(
                    ValueError, match="duplicate_population_cognition_invocation"
                ):
                    await AgentRuntime.prepare_observation(
                        cast(AgentRuntime, active),
                        cast(Observation, observation),
                        token=cast(TickToken, None),
                    )
        return probe, calls

    reference, reference_calls = await exercise(False)
    profiled, profiled_calls = await exercise(True)
    assert reference_calls == profiled_calls == [
        ("agent-terminal", 7),
        ("agent-active", 7),
    ]
    for probe in (reference, profiled):
        assert probe.eligible == {(7, "agent-active")}
        assert probe.completed == {(7, "agent-terminal"), (7, "agent-active")}
        assert probe.terminal_skips == 1
        assert probe.terminal_decisions == 1
    assert "cognition.prepare" not in reference.spans
    assert profiled.spans["cognition.prepare"].count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("corrupt", [False, True])
async def test_strict_recording_miss_cannot_pass_as_an_upstream_fallback(
    tmp_path: Path, corrupt: bool
) -> None:
    request = LLMRequest.create(
        messages=(LLMMessage(role=MessageRole.USER, content="synthetic local test"),),
        response_model=ReflectionSelectionOutput,
        context=LLMRequestContext(
            run_id="reflection",
            agent_id="a1",
            tick=8,
            llm_request_id="reflection-8-a1",
            component="reflection",
        ),
    )
    probe = PopulationProbe(profiled=True)
    run_id = RunId("run-test-transport")
    writer = PopulationProvider(RecordingMode.RECORD, tmp_path, run_id, probe)
    original = await writer.generate(request)
    await writer.close()
    reader = PopulationProvider(RecordingMode.REPLAY, tmp_path, run_id, probe)
    assert (await reader.generate(request)).output == original.output
    assert reader.summary()["replay_hits"] == 1
    await reader.close()
    records = _json_files(tmp_path)
    assert records
    for path in records:
        if corrupt:
            path.write_bytes(b"{")
        else:
            path.unlink()
    reader = PopulationProvider(RecordingMode.REPLAY, tmp_path, run_id, probe)
    with pytest.raises(LLMError):
        await reader.generate(request)
    assert reader.summary()["replay_misses"] == reader.summary()["errors"] == 1
    assert reader.summary()["upstream_attempts"] == 0
    assert reader.summary()["calls"] == 1
    await reader.close()


@pytest.mark.asyncio
async def test_selector_transport_probe_records_then_replays_without_runner_binding(
    tmp_path: Path,
) -> None:
    probe = PopulationProbe(profiled=True)
    run_id = RunId("run-population-probe")
    report = cast(
        "dict[str, Any]",
        await run_selector_transport_probe(tmp_path, run_id, probe),
    )
    assert report["status"] == "verified"
    assert report["reason"] is None
    assert report["call_count"] == report["record"]["calls"] > 0
    assert report["call_sets_equal"] and report["outputs_equal"]
    assert report["replay"]["replay_hits"] == report["call_count"]
    assert report["replay"]["replay_misses"] == 0
    assert report["replay"]["upstream_attempts"] == 0
    assert report["external_latency_or_billing"] == "unmeasured_offline_transport"
    unbound = PopulationProvider(None, tmp_path, run_id, probe)
    assert unbound.summary()["calls"] == 0
    assert unbound.summary()["replay_misses"] == 0
    cell = PopulationCell(PopulationLane.LLM_REPLAY, 32, 23, 64)
    assert runner_provider_binding(build_population_config(cell)) == (
        "runner_provider_unbound"
    )
    assert runner_provider_binding(
        build_population_config(replace(cell, lane=PopulationLane.CORE))
    ) == ("runner_provider_unbound")


@pytest.mark.asyncio
async def test_selector_probe_replay_miss_stays_distinct_from_runner_unbound(
    tmp_path: Path,
) -> None:
    probe = PopulationProbe(profiled=True)
    run_id = RunId("run-population-probe-miss")
    provider = PopulationProvider(RecordingMode.REPLAY, tmp_path, run_id, probe)
    selected, fallback = await select_reflection_probe(provider)
    summary = provider.summary()
    assert selected is None and fallback is True
    assert summary["calls"] == 1
    assert summary["replay_misses"] == summary["errors"] == 1
    assert summary["upstream_attempts"] == 0
    await provider.close()


def test_envelope_provenance_and_digest_paths(tmp_path: Path) -> None:
    preflight = {
        "schema": MANIFEST_SCHEMA,
        "mode": "smoke",
        "thresholds": THRESHOLDS,
        "source_files": {},
        "source_digest": digest(canonical_json({})),
    }
    preflight_digest = seal(tmp_path / "preflight.json", preflight)
    manifest = {
        **preflight,
        "preflight_digest": preflight_digest,
        "attempts": [],
        "pairs": [],
    }
    path = tmp_path / "manifest.json"
    seal(path, manifest)
    first = build_envelope(path)
    assert first == build_envelope(path)
    assert first["targets"] == {}
    (tmp_path / "preflight.json").write_bytes(canonical_json({}))
    with pytest.raises(ValueError, match="digest_mismatch"):
        build_envelope(path)
    path = tmp_path / "escape.json"
    seal(path, {**manifest, "attempts": [{"path": "../outside.json", "digest": "bad"}]})
    (tmp_path / "preflight.json").write_bytes(canonical_json(preflight))
    with pytest.raises(ValueError, match="artifact_escape"):
        build_envelope(path)


def _tier() -> list[tuple[dict[str, Any], Any]]:
    def case(seed: int, mode: str) -> tuple[dict[str, Any], Any]:
        cell = PopulationCell(PopulationLane.CORE, 128, seed, 128)
        attempt: dict[str, Any] = {
            "cell": cell.identity(),
            "mode": mode,
            "status": "completed",
            "reason": None,
            "measurement_started": True,
            "last_finalized_boundary": 128,
            "cleanup_failure": [],
            "supervisor": {"rss_peak_bytes": 1024, "rss_enforcement": "enforced"},
        }
        worker: dict[str, Any] = {
            "fixture": cell.identity(),
            "mode": mode,
            "tick_ms": [25] * 128,
            "callback_ms": [],
            "terminal_decisions": 0,
            "worker_ms": 9000,
            "sql_statements": None,
            "coverage": {},
            "replay": {},
            "read_oracles": {},
            "science": {"events": "ordered", "owners": "complete"},
            "queries": {},
            "analytics_terminal_ms": None,
            "ticks": [
                {
                    "tick": tick,
                    "eligible": 128,
                    "active": 128,
                    "live": 128,
                    "events": 20,
                    "admissions": int(tick == 32),
                    "deaths": 0,
                    "submitted": 128,
                    "finalized": 128,
                    "resolved": 128,
                }
                for tick in range(128)
            ],
        }
        return attempt, worker

    return [case(seed, mode) for seed in SEEDS for mode in ("reference", "profiled")]


def test_qualification_requires_all_work_and_parity() -> None:
    tier = _tier()
    assert evaluate_tier(tier)["status"] == "qualified"
    result = evaluate_tier(tier)
    assert result["seeds"][0]["readings"]["reference"]["ticks_per_second"] == 40
    assert result["seeds"][0]["profiler_ratio"] == 1
    tier[0][1]["ticks"][-1]["active"] = 115
    assert evaluate_tier(tier)["seeds"][0]["reasons"]["reference"] == ["active_floor"]
    tier[0][1]["science"]["events"] = "reordered"
    assert compare_population_twins(tier[0][1], tier[1][1]) == ("science.events",)
    assert evaluate_tier(tier)["seeds"][0]["profiler_ratio"] is None


def test_qualification_retains_mixed_failures_without_promoting_completed_subset() -> (
    None
):
    tier = _tier()
    tier[0][0]["supervisor"]["rss_peak_bytes"] = None
    tier[1][0].update(status="timeout", reason="timeout")
    tier[3][0].update(status="not_run", reason="not_reached", measurement_started=False)
    report = evaluate_tier(tier)
    assert report["status"] == "tested_incomplete"
    assert report["seeds"][0]["reasons"] == {
        "reference": ["worker_rss_unavailable"],
        "profiled": ["timeout:timeout"],
        "parity": ["twin_unavailable"],
    }
    assert report["seeds"][1]["reasons"]["profiled"] == ["not_run:not_reached"]
    for attempt, _ in tier:
        attempt.update(
            status="setup_failure",
            reason="database_unconfigured",
            measurement_started=False,
        )
    assert evaluate_tier(tier)["status"] == "unverified"


def test_reference_performance_uses_only_matched_measured_ticks() -> None:
    tier = _tier()
    reference, profiled = (row[1] for row in tier[:2])
    reference["tick_ms"][:32] = [100_000] * 32
    profiled["tick_ms"][32:] = [2_000] * 96
    report = evaluate_tier(tier)
    assert report["status"] == "qualified"
    assert report["seeds"][0]["profiler_overhead_flag"]
    assert report["seeds"][0]["profiler_ratio"] == 80
    reference["tick_ms"][32:] = [1_001] * 96
    assert evaluate_tier(tier)["seeds"][0]["reasons"]["reference"] == [
        "tick_p95_budget"
    ]
    profiled["tick_ms"].pop()
    result = evaluate_tier(tier)["seeds"][0]
    assert result["profiler_ratio"] is None
    assert result["reasons"]["profiled"] == ["measurement_window_incomplete"]


def test_research_query_under_sampling_prevents_qualification() -> None:
    tier = _research_tier()
    assert evaluate_tier(tier)["status"] == "qualified"
    tier[0][1]["queries"]["analytics_windows"]["warm"] = [(1, 10)] * 29
    result = evaluate_tier(tier)
    assert result["status"] == "tested_incomplete"
    assert result["seeds"][0]["reasons"]["reference"] == [
        "analytics_windows_samples_missing"
    ]


def _research_tier() -> list[tuple[dict[str, Any], Any]]:
    tier = _tier()
    for attempt, worker in tier:
        attempt["cell"]["lane"] = PopulationLane.RESEARCH.value
        worker["fixture"]["lane"] = PopulationLane.RESEARCH.value
        worker["callback_ms"] = [1] * 128
        worker["coverage"] = {"native_complete": True}
        worker["replay"] = {
            "status": "verified",
            "classification": {
                "objective_mismatches": [],
                "observation_divergences": [],
            },
        }
        worker["sql_statements"] = 100
        worker["analytics_terminal_ms"] = 100
        worker["queries"] = {
            name: {"warm": [(1, 10)] * 32}
            for name in ("observer_state", "analytics_summary", "analytics_windows")
        }
    return tier


def test_unverified_research_coverage_cannot_qualify() -> None:
    tier = _research_tier()
    tier[0][1]["coverage"]["native_complete"] = False
    result = evaluate_tier(tier)
    assert result["status"] == "tested_incomplete"
    assert result["seeds"][0]["reasons"]["reference"] == [
        "native_research_coverage_incomplete"
    ]


def test_diverging_fixture_closes_pair_parity() -> None:
    tier = _tier()
    tier[1][1]["fixture"]["seed"] = 47
    result = evaluate_tier(tier)
    assert result["status"] == "tested_incomplete"
    assert result["seeds"][0]["reasons"]["parity"] == ["fixture"]


def _replay_rows(
    boundaries: tuple[int, ...] = (31, 32, 63, 128),
) -> dict[str, dict[str, str | None]]:
    return {
        str(boundary): {
            "objective": digest(canonical_json(["objective", boundary])),
            "observations": digest(canonical_json(["observation", boundary])),
        }
        for boundary in boundaries
    }


def test_replay_classification_separates_objective_from_observation() -> None:
    live = _replay_rows()
    replay = _replay_rows()
    assert compare_population_replay(live, replay) == {
        "objective_mismatches": (),
        "observation_divergences": (),
    }
    replay["31"]["observations"] = digest(b"diverged-observation")
    assert compare_population_replay(live, replay) == {
        "objective_mismatches": (),
        "observation_divergences": ("31:observation",),
    }
    replay["31"] = live["31"]
    replay["63"]["objective"] = digest(b"diverged-objective")
    assert compare_population_replay(live, replay) == {
        "objective_mismatches": ("63:objective",),
        "observation_divergences": (),
    }
    replay.pop("63")
    assert compare_population_replay(live, replay) == {
        "objective_mismatches": ("63:objective",),
        "observation_divergences": (),
    }
    with pytest.raises(ValueError, match="boundary_invalid"):
        compare_population_replay({**live, "031": live["31"]}, live)
    unavailable = _replay_rows()
    unavailable["31"]["observations"] = None
    assert compare_population_replay(live, unavailable)["observation_divergences"] == (
        "31:observation",
    )
    with pytest.raises(ValueError, match="digest_invalid"):
        compare_population_replay(
            {**live, "31": {**live["31"], "objective": "x"}}, live
        )
    with pytest.raises(ValueError, match="live_missing"):
        compare_population_replay({}, live)


def test_durable_lane_divergence_keeps_tier_tested_incomplete() -> None:
    tier = _research_tier()
    worker = tier[0][1]
    worker["replay"] = {
        "status": "divergence",
        "classification": {
            "objective_mismatches": [],
            "observation_divergences": ["31:observation"],
        },
    }
    report = evaluate_tier(tier)
    assert report["status"] == "tested_incomplete"
    assert report["seeds"][0]["reasons"]["reference"] == [
        "replay_observation_divergence"
    ]
    worker["replay"] = {
        "status": "divergence",
        "classification": {
            "objective_mismatches": ["63:objective"],
            "observation_divergences": [],
        },
    }
    report = evaluate_tier(tier)
    assert report["status"] == "tested_incomplete"
    assert report["seeds"][0]["reasons"]["reference"] == ["replay_objective_mismatch"]
    worker["replay"] = {"status": "divergence"}
    assert evaluate_tier(tier)["seeds"][0]["reasons"]["reference"] == [
        "durable_evidence_incomplete"
    ]


def test_missing_live_observation_is_incomplete_not_divergence() -> None:
    tier = _research_tier()
    worker = tier[0][1]
    worker["replay"] = {
        "status": "incomplete",
        "missing_observations": ["31"],
        "classification": {
            "objective_mismatches": [],
            "observation_divergences": ["31:observation"],
        },
    }
    report = evaluate_tier(tier)
    assert report["status"] == "tested_incomplete"
    assert report["seeds"][0]["reasons"]["reference"] == ["durable_evidence_incomplete"]
    worker["replay"] = {
        "status": "verified",
        "missing_observations": ["31"],
        "classification": {
            "objective_mismatches": [],
            "observation_divergences": [],
        },
    }
    assert evaluate_tier(tier)["seeds"][0]["reasons"]["reference"] == [
        "durable_evidence_incomplete"
    ]


@pytest.mark.asyncio
async def test_truncated_owner_export_is_rejected() -> None:
    class Engine:
        ordered_registrations = (SimpleNamespace(agent_id="agent-1"),)

    class Runner:
        engine = Engine()

        def export_runtime_checkpoint(self) -> SimpleNamespace:
            return SimpleNamespace(
                runtime_states=(SimpleNamespace(agent_id="agent-1"),),
                pending_count=0,
                ticks_committed=1,
            )

        async def export_finalized_research_boundary(self) -> SimpleNamespace:
            return SimpleNamespace(owners=(SimpleNamespace(owner_id="agent-2"),))

    with pytest.raises(ValueError, match="population_owner_export_incomplete"):
        await fingerprint_population_outcome(Runner(), None, [])

"""Contract and qualification checks for the opt-in population benchmark."""

from __future__ import annotations

import os
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

from agents.cognition.reflection import ReflectionSelectionOutput
from infrastructure.settings import SettingsError
from llm.errors import LLMError
from llm.models import LLMMessage, LLMRequest, LLMRequestContext, MessageRole
from llm.recording.provider import RecordingMode
from simulation.models import RunId
from simulation.runner_serialization import encode_runner_config, scenario_fingerprint
from tests.benchmarks.v4_population_envelope import (
    MANIFEST_SCHEMA,
    THRESHOLDS,
    build_envelope,
    evaluate_tier,
)
from tests.benchmarks.v4_population_parity import (
    canonical_json,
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
from tests.benchmarks.v4_population_provider import PopulationProvider
from tests.benchmarks.v4_population_supervisor import (
    Budgets,
    disposable_database_name,
    load_document,
    seal,
    supervise,
)
from tests.benchmarks.v4_population_worker import REQUEST_SCHEMA, load_request
from tests.benchmarks.v4_population_workloads import (
    CAPACITY_LANES,
    SEEDS,
    TIERS,
    PopulationCell,
    PopulationLane,
    build_population_config,
)
from world.lifecycle import resolve_lifecycle_stage


@pytest.mark.parametrize("founders,ticks", [(32, 64), *((size, 128) for size in TIERS)])
@pytest.mark.parametrize("lane", CAPACITY_LANES)
def test_fixture_roster_regions_stocks_and_age_edges(lane, founders, ticks):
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
    assert len(config.regions_migration.regions) == 2
    assert len(config.regions_migration.routes) == 1
    lifecycle = config.population_lifecycle
    assert lifecycle.lifespan_ticks == 4 * ticks
    assert resolve_lifecycle_stage(5, lifecycle.stage_thresholds).value == "juvenile"
    assert resolve_lifecycle_stage(6, lifecycle.stage_thresholds).value == "adult"
    assert (
        resolve_lifecycle_stage(4 * ticks - 1, lifecycle.stage_thresholds).value
        == "adult"
    )
    assert not config.stop_policy.stop_on_all_agents_terminal
    assert not config.generational_run.stop_on_extinction


def test_closed_lanes_determinism_and_same_config_provider_pair():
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
        PopulationCell(PopulationLane.CORE, 128.0, 23, 128)


def test_canonical_request_is_closed_and_sealing_does_not_clobber(tmp_path):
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


def test_database_name_is_guarded_and_preserves_random_suffix():
    safe = "postgresql+asyncpg://test@localhost/" + "palimpsest_test_" + "x" * 44
    left, right = disposable_database_name(safe), disposable_database_name(safe)
    assert len(left) <= 63 and left != right
    assert left.startswith("palimpsest_test_")
    with pytest.raises(SettingsError):
        disposable_database_name("postgresql+asyncpg://test@localhost/palimpsest")


@pytest.mark.parametrize("kind", ["timeout", "artifact_limit"])
def test_supervisor_applies_limits(tmp_path, kind):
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


def test_timer_does_not_publish_incomplete_sample_percentiles():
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


@pytest.mark.asyncio
@pytest.mark.parametrize("corrupt", [False, True])
async def test_strict_recording_miss_cannot_pass_as_an_upstream_fallback(
    tmp_path, corrupt
):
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
    records = list(tmp_path.rglob("*.json"))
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
    await reader.close()


def test_envelope_provenance_and_digest_paths(tmp_path):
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


def _tier():
    def case(seed, mode):
        cell = PopulationCell(PopulationLane.CORE, 128, seed, 128)
        attempt = {
            "cell": cell.identity(),
            "mode": mode,
            "status": "completed",
            "reason": None,
            "measurement_started": True,
            "last_finalized_boundary": 128,
            "cleanup_failure": [],
            "supervisor": {"rss_peak_bytes": 1024, "rss_enforcement": "enforced"},
        }
        worker = {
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


def test_qualification_requires_all_work_and_parity():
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


def test_qualification_retains_mixed_failures_without_promoting_completed_subset():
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


def test_reference_performance_uses_only_matched_measured_ticks():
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


def test_research_query_under_sampling_prevents_qualification():
    tier = _research_tier()
    assert evaluate_tier(tier)["status"] == "qualified"
    tier[0][1]["queries"]["analytics_windows"]["warm"] = [(1, 10)] * 29
    result = evaluate_tier(tier)
    assert result["status"] == "tested_incomplete"
    assert result["seeds"][0]["reasons"]["reference"] == [
        "analytics_windows_samples_missing"
    ]


def _research_tier():
    tier = _tier()
    for attempt, worker in tier:
        attempt["cell"]["lane"] = PopulationLane.RESEARCH.value
        worker["fixture"]["lane"] = PopulationLane.RESEARCH.value
        worker["callback_ms"] = [1] * 128
        worker["coverage"] = {"native_complete": True}
        worker["replay"] = {"status": "verified"}
        worker["sql_statements"] = 100
        worker["analytics_terminal_ms"] = 100
        worker["queries"] = {
            name: {"warm": [(1, 10)] * 32}
            for name in ("observer_state", "analytics_summary", "analytics_windows")
        }
    return tier


def test_unverified_research_coverage_cannot_qualify():
    tier = _research_tier()
    tier[0][1]["coverage"]["native_complete"] = False
    result = evaluate_tier(tier)
    assert result["status"] == "tested_incomplete"
    assert result["seeds"][0]["reasons"]["reference"] == [
        "native_research_coverage_incomplete"
    ]


def test_diverging_fixture_closes_pair_parity():
    tier = _tier()
    tier[1][1]["fixture"]["seed"] = 47
    result = evaluate_tier(tier)
    assert result["status"] == "tested_incomplete"
    assert result["seeds"][0]["reasons"]["parity"] == ["fixture"]


@pytest.mark.asyncio
async def test_truncated_owner_export_is_rejected():
    class Engine:
        ordered_registrations = (SimpleNamespace(agent_id="agent-1"),)

    class Runner:
        engine = Engine()

        def export_runtime_checkpoint(self):
            return SimpleNamespace(
                runtime_states=(SimpleNamespace(agent_id="agent-1"),),
                pending_count=0,
                ticks_committed=1,
            )

        async def export_finalized_research_boundary(self):
            return SimpleNamespace(owners=(SimpleNamespace(owner_id="agent-2"),))

    with pytest.raises(ValueError, match="population_owner_export_incomplete"):
        await fingerprint_population_outcome(Runner(), None, [])


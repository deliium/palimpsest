"""Produce the V4-67 open-ended browser fixtures from the shipped image.

The producer creates ordinary durable runs through the public API, a real
parent/child fork pair, and a small native open-ended benchmark profile.  It
writes only a manifest and the benchmark sidecar; no world state, owner
evidence or visual marker is written directly.

Environment prerequisites are supplied by the Compose stack.  Missing
database, tokens, roots or source identity fail closed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx

from experiments.generational_runner_scenario import generational_runner_scenario
from experiments.reference_scenario import build_reference_scenario
from research_runner.open_ended_benchmark_composition import run_profile
from simulation.new_agent_initialization import (
    default_new_agent_initialization_spec,
)
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V26,
    MortalityMode,
    RunnerStopPolicy,
    V3CapabilityFlags,
    example_population_lifecycle_spec,
)
from simulation.runner_serialization import (
    encode_runner_config,
    runner_config_fingerprint,
)

FIXTURE_ROOT = "open-ended-v467"
MANIFEST_SCHEMA = "v4-67-open-ended-fixtures-v1"
LIVE_TICKS = 64
FINALIZED_TICKS = 16
FORK_TICKS = 16
BENCHMARK_CASES = ("organization-growth", "hypothesis-experiment")
BENCHMARK_SEED = 23


@dataclass(frozen=True, slots=True)
class _Run:
    run_id: str
    boundary: int
    state_tick: int
    state_digest: str
    generation: int | None
    living: int | None


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _digest_document(value: object) -> str:
    return _sha(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), default=str
        ).encode("utf-8")
    )


def _headers(token: str) -> dict[str, str]:
    return {"x-palimpsest-token": token} if token else {}


def _body(config: Any, run_id: str) -> dict[str, object]:
    payload = encode_runner_config(config)
    return {
        "run_id": run_id,
        "config_schema_version": config.schema_version,
        "config_fingerprint": runner_config_fingerprint(config),
        "config_payload_b64": base64.b64encode(payload).decode("ascii"),
    }


def _state(client: httpx.Client, run_id: str, token: str, tick: int) -> dict[str, Any]:
    response = client.get(
        f"/v1/simulations/{run_id}/observer/state",
        params={"tick": tick},
        headers=_headers(token),
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"observer_state_failed run={run_id} tick={tick} "
            f"status={response.status_code}"
        )
    document = response.json()
    if type(document) is not dict or "world" not in document:
        raise RuntimeError("observer_state_malformed")
    return document


def _demographics(
    client: httpx.Client, run_id: str, token: str, tick: int
) -> dict[str, Any]:
    response = client.get(
        f"/v1/simulations/{run_id}/observer/demographics",
        params={"tick": tick},
        headers=_headers(token),
    )
    if response.status_code != 200:
        raise RuntimeError("observer_demographics_failed")
    document: dict[str, Any] = response.json()
    if document.get("availability") != "available":
        raise RuntimeError("observer_demographics_unavailable")
    return document


def _tick_run(
    client: httpx.Client,
    run_id: str,
    control: str,
    *,
    ticks: int,
) -> int:
    boundary = 0
    for _ in range(ticks):
        response = client.post(
            f"/v1/simulations/{run_id}/tick", headers=_headers(control)
        )
        if response.status_code == 409:
            break
        if response.status_code != 200:
            raise RuntimeError(f"runner_tick_failed status={response.status_code}")
        boundary = int(response.json().get("ticks_committed", boundary))
    return boundary


def _live_config() -> Any:
    base = build_reference_scenario().config
    return replace(
        base,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(max_ticks=LIVE_TICKS),
    )


def _generational_config() -> Any:
    lifecycle = example_population_lifecycle_spec(
        lifespan_ticks=12,
        max_population=12,
        policy_id="fixed_interval_entry",
    )
    lifecycle = replace(
        lifecycle,
        demographic_policy_params={
            **lifecycle.demographic_policy_params,
            "spawn_location_id": "loc-camp",
        },
    )
    return replace(
        build_reference_scenario().config,
        schema_version=RUNNER_SCHEMA_VERSION_V26,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(max_ticks=FINALIZED_TICKS),
        v3_capability_flags=V3CapabilityFlags(generational_population=True),
        population_lifecycle=lifecycle,
        new_agent_initialization=default_new_agent_initialization_spec(),
    )


def _create_live(
    client: httpx.Client, *, control: str, inspection: str
) -> _Run:
    run_id = f"v467-live-{uuid.uuid4().hex[:10]}"
    config = _live_config()
    created = client.post(
        "/v1/simulations", json=_body(config, run_id), headers=_headers(control)
    )
    if created.status_code not in {200, 201}:
        raise RuntimeError(f"live_create_failed status={created.status_code}")
    started = client.post(
        f"/v1/simulations/{run_id}/start", headers=_headers(control)
    )
    if started.status_code not in {200, 202}:
        raise RuntimeError(f"live_start_failed status={started.status_code}")
    boundary = _tick_run(client, run_id, control, ticks=2)
    if boundary < 2:
        raise RuntimeError("live_fixture_not_live")
    state = _state(client, run_id, inspection, boundary)
    return _Run(
        run_id=run_id,
        boundary=boundary,
        state_tick=int(state["world"]["tick"]),
        state_digest=_digest_document(state),
        generation=None,
        living=None,
    )


def _create_finalized(
    client: httpx.Client, *, control: str, inspection: str
) -> _Run:
    run_id = f"v467-final-{uuid.uuid4().hex[:10]}"
    config = _generational_config()
    created = client.post(
        "/v1/simulations", json=_body(config, run_id), headers=_headers(control)
    )
    if created.status_code not in {200, 201}:
        raise RuntimeError(f"finalized_create_failed status={created.status_code}")
    started = client.post(
        f"/v1/simulations/{run_id}/start", headers=_headers(control)
    )
    if started.status_code not in {200, 202}:
        raise RuntimeError(f"finalized_start_failed status={started.status_code}")
    boundary = _tick_run(client, run_id, control, ticks=FINALIZED_TICKS)
    if boundary != FINALIZED_TICKS:
        raise RuntimeError("finalized_horizon_incomplete")
    state = _state(client, run_id, inspection, boundary)
    demographics = _demographics(client, run_id, inspection, boundary)
    population = demographics["population"]
    if int(population.get("dead", 0)) < 1:
        raise RuntimeError("finalized_death_missing")
    if int(population.get("max_generation_index", 0)) < 1:
        raise RuntimeError("finalized_generation_missing")
    return _Run(
        run_id=run_id,
        boundary=boundary,
        state_tick=int(state["world"]["tick"]),
        state_digest=_digest_document(state),
        generation=int(population["max_generation_index"]),
        living=int(population["living"]),
    )


def _fork_config() -> Any:
    definition = generational_runner_scenario(seed=29, max_ticks=FORK_TICKS)
    return next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "bl-generational-unassisted"
    )


def _create_forks(
    client: httpx.Client,
    *,
    control: str,
    inspection: str,
) -> tuple[str, list[str], None]:
    parent_id = f"v467-fork-parent-{uuid.uuid4().hex[:10]}"
    config = _fork_config()
    created = client.post(
        "/v1/simulations", json=_body(config, parent_id), headers=_headers(control)
    )
    if created.status_code not in {200, 201}:
        raise RuntimeError(f"fork_parent_create_failed status={created.status_code}")
    started = client.post(
        f"/v1/simulations/{parent_id}/start", headers=_headers(control)
    )
    if started.status_code not in {200, 202}:
        raise RuntimeError(f"fork_parent_start_failed status={started.status_code}")
    boundary = _tick_run(client, parent_id, control, ticks=FORK_TICKS)
    if boundary != FORK_TICKS:
        raise RuntimeError("fork_parent_horizon_incomplete")
    interventions = (
        {"kind": "alternate_seed_stream", "alternate_stochastic_identity": "v467-a"},
        {"kind": "alternate_seed_stream", "alternate_stochastic_identity": "v467-b"},
    )
    children: list[str] = []
    for body in interventions:
        response = client.post(
            f"/v1/simulations/{parent_id}/branches",
            json={"fork_tick": 0, "intervention": body},
            headers=_headers(control),
        )
        if response.status_code not in {200, 201}:
            raise RuntimeError(f"branch_create_failed status={response.status_code}")
        children.append(str(response.json()["child_run_id"]))
    for child in children:
        lineage = client.get(
            f"/v1/simulations/{child}/branch", headers=_headers(inspection)
        )
        if lineage.status_code != 200:
            raise RuntimeError("branch_lineage_missing")
        started = client.post(
            f"/v1/simulations/{child}/start", headers=_headers(control)
        )
        # Branch create may leave the child already started at the fork boundary.
        if started.status_code not in {200, 202, 409}:
            raise RuntimeError(f"fork_child_start_failed status={started.status_code}")
    return parent_id, children, None


def _open_ended_evidence(
    *,
    root: Path,
    revision: str,
    source_clean: bool,
    artifact_digest: str | None,
) -> dict[str, Any]:
    from experiments.open_ended_benchmark_models import OpenEndedProfile

    target = root / FIXTURE_ROOT
    summary = run_profile(
        root=str(target),
        profile=OpenEndedProfile.RESEARCH,
        source_revision=revision,
        source_clean=source_clean,
        source_artifact_digest=artifact_digest,
        case_ids=BENCHMARK_CASES,
        seeds=(BENCHMARK_SEED,),
    )
    manifest_path = target / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("open_ended_manifest_missing")
    return {
        "root": str(target),
        "summary": summary,
        "manifest_digest": _sha(manifest_path.read_bytes()),
        "cases": list(BENCHMARK_CASES),
        "seed": BENCHMARK_SEED,
    }


def produce(
    *,
    base_url: str,
    control_token: str,
    inspection_token: str,
    benchmark_root: Path,
    revision: str,
    source_clean: bool,
    artifact_digest: str | None,
) -> dict[str, Any]:
    if not revision:
        raise RuntimeError("source_revision_required")
    if not source_clean and not artifact_digest:
        raise RuntimeError("source_assertion_required")
    root = base_url.rstrip("/")
    with httpx.Client(base_url=root, timeout=300.0) as client:
        version = client.get("/version")
        if version.status_code != 200:
            raise RuntimeError("version_unavailable")
        version_document = version.json()
        live = _create_live(
            client, control=control_token, inspection=inspection_token
        )
        finalized = _create_finalized(
            client, control=control_token, inspection=inspection_token
        )
        fork_parent, children, _ = _create_forks(
            client,
            control=control_token,
            inspection=inspection_token,
        )
    benchmark_root.mkdir(parents=True, exist_ok=True)
    evidence = _open_ended_evidence(
        root=benchmark_root,
        revision=revision,
        source_clean=source_clean,
        artifact_digest=artifact_digest,
    )
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "source": {
            "revision": revision,
            "source_clean": source_clean,
            "artifact_digest": artifact_digest,
        },
        "version": version_document,
        "live": {
            "run_id": live.run_id,
            "tick": live.state_tick,
            "state_digest": live.state_digest,
        },
        "finalized": {
            "run_id": finalized.run_id,
            "tick": finalized.boundary,
            "generation": finalized.generation,
            "living": finalized.living,
            "state_digest": finalized.state_digest,
        },
        "fork": {
            "parent_run_id": fork_parent,
            "fork_tick": 0,
            "child_run_ids": children,
        },
        "evidence": evidence,
        "slots": {
            "live": live.run_id,
            "finalized": finalized.run_id,
            "parent": fork_parent,
            "children": children,
        },
    }
    manifest_path = benchmark_root / "open-ended-fixtures.json"
    manifest_path.write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--inspection-token", default="")
    parser.add_argument("--control-token", default="")
    parser.add_argument("--benchmark-root", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--source-clean", action="store_true")
    parser.add_argument("--source-artifact-digest", default=None)
    arguments = parser.parse_args(argv)
    try:
        manifest = produce(
            base_url=arguments.base_url,
            control_token=arguments.control_token,
            inspection_token=arguments.inspection_token,
            benchmark_root=Path(arguments.benchmark_root),
            revision=arguments.source_revision,
            source_clean=arguments.source_clean,
            artifact_digest=arguments.source_artifact_digest,
        )
    except Exception as exc:  # bounded diagnostics only
        print(
            json.dumps(
                {"error": type(exc).__name__, "reason": str(exc)[:400]},
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 1
    print(json.dumps(manifest, default=str, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Focused CLI test for the model-routing experiment."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from experiments.model_routing_experiment import (
    MODEL_ROUTING_EXPERIMENT_SCHEMA,
    MODEL_ROUTING_REPORT_SCHEMA,
)
from llm.factory import ProviderAdapterKind
from llm.routing import CognitiveModelTask, ModelRouter, ModelRoutingSpec
from research_runner.cli import main
from research_runner.model_routing_composition import reserve_comparison
from simulation.model_routing_provider import build_model_routing_provider_factory
from simulation.runner import ProviderCredentials
from simulation.runner_models import ExactReproducibilityMode, RecordingPolicy
from simulation.runner_serialization import encode_runner_config
from tests.unit.test_simulation_runner_e2e import _config

_TASKS = {
    "routine_social": "social-model",
    "planning": "plan-model",
    "reflection": "reflect-model",
    "institutional_reasoning": "inst-model",
    "critical_decision": "critical-model",
}


def test_model_routing_cli_fake_smoke(tmp_path: Path) -> None:
    config = replace(
        _config(), provider=replace(_config().provider, model="base-model")
    )
    spec = {
        "schema_version": MODEL_ROUTING_EXPERIMENT_SCHEMA,
        "runner_config": json.loads(encode_runner_config(config)),
        "comparison_id": "cli-smoke",
        "treatment_models": _TASKS,
        "seeds": [3],
        "prices": {},
    }
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    output = tmp_path / "report.json"

    code = main(
        ["model-routing", "--spec", str(spec_path), "--output", str(output)]
    )
    # The deterministic fake may not satisfy every production schema; the
    # report is still published and completeness is reported explicitly.
    assert code in {0, 1}
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["schema_version"] == MODEL_ROUTING_REPORT_SCHEMA
    assert report["comparison_id"] == "cli-smoke"
    assert len(report["rows"]) == 10
    assert set(report["summaries"]) == {
        f"{task}:{arm}" for task in _TASKS for arm in ("baseline", "treatment")
    }
    assert report["complete"] is False


def test_reserve_comparison_is_exclusive(tmp_path: Path) -> None:
    reserve_comparison(tmp_path, "cmp-a")
    assert (tmp_path / "comparisons" / "cmp-a.lock").exists()
    with pytest.raises(ValueError, match="comparison_id_in_use"):
        reserve_comparison(tmp_path, "cmp-a")


def test_model_routing_cli_record_requires_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PALIMPSEST_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("PALIMPSEST_LLM_API_KEY", raising=False)
    config = replace(
        _config(),
        provider=replace(
            _config().provider,
            adapter_kind=ProviderAdapterKind.OPENAI_COMPATIBLE,
            model="base-model",
            recording_policy=RecordingPolicy.RECORD,
            exact_reproducibility=ExactReproducibilityMode.NOT_REQUIRED,
        ),
    )
    spec = {
        "schema_version": MODEL_ROUTING_EXPERIMENT_SCHEMA,
        "runner_config": json.loads(encode_runner_config(config)),
        "comparison_id": "cli-record",
        "treatment_models": _TASKS,
        "seeds": [3],
        "prices": {},
    }
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    output = tmp_path / "report.json"
    recording = tmp_path / "recordings"
    code = main(
        [
            "model-routing",
            "--spec",
            str(spec_path),
            "--output",
            str(output),
            "--recording-root",
            str(recording),
        ]
    )
    assert code == 2
    assert not output.exists()
    assert not (recording / "comparisons" / "cli-record.lock").exists()


def test_record_factory_requires_credentials_and_builds_configured_adapter(
    tmp_path: Path,
) -> None:
    config = replace(
        _config(),
        provider=replace(
            _config().provider,
            adapter_kind=ProviderAdapterKind.OPENAI_COMPATIBLE,
            model="base-model",
            recording_policy=RecordingPolicy.RECORD,
            exact_reproducibility=ExactReproducibilityMode.NOT_REQUIRED,
        ),
    )
    router = ModelRouter(
        base_model="base-model",
        spec=ModelRoutingSpec(
            models=((CognitiveModelTask.PLANNING, "plan-model"),)
        ),
    )
    with pytest.raises(ValueError, match="record_credentials_required"):
        build_model_routing_provider_factory(
            config,
            recording_root=tmp_path,
            comparison_id="cmp-record",
            credentials=None,
        )
    factory = build_model_routing_provider_factory(
        config,
        recording_root=tmp_path,
        comparison_id="cmp-record",
        credentials=ProviderCredentials(
            api_key="test-key", base_url="http://llm.invalid"
        ),
        monotonic=lambda: 0.0,
    )
    provider = factory(router, seed=1, arm="baseline")
    assert cast(Any, provider).recording_mode == "record"
    assert cast(Any, provider).verified_replay_count == 0

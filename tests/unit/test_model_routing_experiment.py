"""Paired model-routing experiment validation and report tests."""

from __future__ import annotations

import json
from typing import Any

import pytest

from experiments.model_routing_experiment import (
    MODEL_ROUTING_EXPERIMENT_SCHEMA,
    build_cases,
    load_model_routing_experiment,
    run_model_routing_experiment,
)
from llm.models import (
    FinishReason,
    LLMRequest,
    LLMResult,
    LLMResultMetadata,
    TokenUsage,
)
from llm.routing import RoutedSelectionProvider

_TASKS = {
    "routine_social": "base-model",
    "planning": "plan-model",
    "reflection": "reflect-model",
    "institutional_reasoning": "inst-model",
    "critical_decision": "critical-model",
}


class _Fake:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, request: LLMRequest[Any]) -> LLMResult[Any]:
        self.calls += 1
        component = request.context.component
        if component == "theory_of_mind":
            output = request.response_model(selected_ids=("h-high",))
        elif component == "critical_prospective":
            output = request.response_model(selected_ids=("c-shallow",))
        elif component == "prospective":
            output = request.response_model(selected_ids=("t-shallow",))
        elif component == "reflection":
            output = request.response_model(selected_ids=("r-three",))
        else:
            output = request.response_model(candidate_id="i-new")
        return LLMResult(
            output=output,
            metadata=LLMResultMetadata(
                provider_name="fake",
                model_name="base-model",
                finish_reason=FinishReason.STOP,
                usage=TokenUsage(input_tokens=10, output_tokens=5, total_tokens=15),
            ),
        )


class _ReplayFake(_Fake):
    recording_mode = "replay"

    def __init__(self, *, hits: int) -> None:
        super().__init__()
        self.hits = hits
        self.verified_replay_count = 0

    async def generate(self, request: LLMRequest[Any]) -> LLMResult[Any]:
        result = await super().generate(request)
        self.verified_replay_count += self.hits
        return result


def _payload() -> bytes:
    return json.dumps(
        {
            "schema_version": MODEL_ROUTING_EXPERIMENT_SCHEMA,
            "runner_config": {"schema_version": "runner-config-v4"},
            "comparison_id": "mrx-smoke",
            "treatment_models": _TASKS,
            "seeds": [1, 2],
            "prices": {
                "base-model": {
                    "input_microunits_per_million": 1_000_000,
                    "output_microunits_per_million": 2_000_000,
                }
            },
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def test_spec_validation_and_prices() -> None:
    spec = load_model_routing_experiment(_payload())
    assert spec.seeds == (1, 2)
    assert spec.treatment_models["planning"] == "plan-model"
    assert spec.prices["base-model"].output_microunits_per_million == 2_000_000

    document = json.loads(_payload())
    document["prices"]["unknown-model"] = {
        "input_microunits_per_million": 0,
        "output_microunits_per_million": 0,
    }
    with pytest.raises(ValueError, match="extraneous_price"):
        load_model_routing_experiment(
            json.dumps(document).encode()
        )
    document = json.loads(_payload())
    document["seeds"] = [1, 1]
    with pytest.raises(ValueError, match="duplicate_seed"):
        load_model_routing_experiment(json.dumps(document).encode())


def test_cases_are_seed_stable_and_alternate_placement() -> None:
    first = build_cases(1)
    second = build_cases(1)
    assert [case.digest for case in first] == [case.digest for case in second]
    assert {case.task for case in first} == set(_TASKS)
    flipped = build_cases(2)
    assert first[0].candidate_json != flipped[0].candidate_json
    assert first[0].rubric_candidate_id == flipped[0].rubric_candidate_id


@pytest.mark.asyncio
async def test_report_covers_every_task_with_cost_and_pairs() -> None:
    spec = load_model_routing_experiment(_payload())
    calls = {"count": 0}

    def factory(router, *, seed: int, arm: str):  # type: ignore[no-untyped-def]
        calls["count"] += 1
        return RoutedSelectionProvider(_Fake(), router)

    clock = lambda: 0.0  # noqa: E731
    report = await run_model_routing_experiment(
        spec, base_model="base-model", provider_factory=factory, clock=clock
    )
    assert calls["count"] == 4
    assert len(report.rows) == 20
    assert report.complete is True
    assert {row.task for row in report.rows} == set(_TASKS)
    base_rows = [row for row in report.rows if row.arm == "baseline"]
    treat_rows = [row for row in report.rows if row.arm == "treatment"]
    assert all(row.cost_microunits is not None for row in base_rows)
    assert any(row.cost_microunits is None for row in treat_rows)
    # (10 * 1_000_000 + 5 * 2_000_000 + 500_000) // 1_000_000 == 20
    assert {row.cost_microunits for row in base_rows} == {20}
    assert all(row.rubric_hit for row in report.rows)
    document = report.document()
    summaries = document["summaries"]
    assert isinstance(summaries, dict)
    assert summaries["planning:treatment"]["rubric_hits"] == 2
    assert summaries["planning:treatment"]["fallback"] == 0
    assert summaries["planning:treatment"]["elapsed_p50_micros"] == 0
    paired = document["paired_differences"]
    assert isinstance(paired, dict)
    assert paired["planning:cost_microunits"] == {
        "pair_count": 0,
        "mean_difference": None,
    }


@pytest.mark.asyncio
async def test_replay_coverage_must_verify_exactly_one_hit_per_call() -> None:
    spec = load_model_routing_experiment(_payload())

    def factory(router, *, seed: int, arm: str):  # type: ignore[no-untyped-def]
        del router, seed, arm
        return _ReplayFake(hits=1)

    report = await run_model_routing_experiment(
        spec, base_model="base-model", provider_factory=factory, clock=lambda: 0.0
    )
    assert report.complete is True
    assert all(row.replay_verified is True for row in report.rows)

    def missing(router, *, seed: int, arm: str):  # type: ignore[no-untyped-def]
        del router, seed, arm
        return _ReplayFake(hits=0)

    incomplete = await run_model_routing_experiment(
        spec, base_model="base-model", provider_factory=missing, clock=lambda: 0.0
    )
    assert incomplete.complete is False
    assert all(row.replay_verified is False for row in incomplete.rows)

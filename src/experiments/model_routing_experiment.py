"""Paired model-routing experiment over production selector prompts.

A controlled selector benchmark: the same cases, prompts, schemas and
candidate sets are sent to a one-model baseline and a routed treatment. The
report separates structural success, selector acceptance, rubric hits, optional
successful-response cost, and live latency. It never feeds cognition or world
authority.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from simulation.model_routing_benchmark import (
    ROUTING_TASKS,
    build_cases,
    build_router,
    invoke_case,
)

__all__ = [
    "MODEL_ROUTING_EXPERIMENT_SCHEMA",
    "MODEL_ROUTING_REPORT_SCHEMA",
    "ModelRoutingExperimentSpec",
    "ModelRoutingReport",
    "RoutingPrice",
    "build_cases",
    "load_model_routing_experiment",
    "publish_report",
    "run_model_routing_experiment",
]

MODEL_ROUTING_EXPERIMENT_SCHEMA: Final[str] = "model-routing-experiment-v1"
MODEL_ROUTING_REPORT_SCHEMA: Final[str] = "model-routing-report-v1"
_MAX_INPUT_BYTES: Final[int] = 4 * 1024 * 1024
_MAX_REPORT_BYTES: Final[int] = 1024 * 1024
_MAX_SEEDS: Final[int] = 32
_MAX_PRICE: Final[int] = 10**12
_COMPARISON_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


@dataclass(frozen=True, slots=True)
class RoutingPrice:
    input_microunits_per_million: int
    output_microunits_per_million: int


@dataclass(frozen=True, slots=True)
class ModelRoutingExperimentSpec:
    runner_config_payload: bytes
    comparison_id: str
    treatment_models: Mapping[str, str]
    seeds: tuple[int, ...]
    prices: Mapping[str, RoutingPrice]

    @property
    def digest(self) -> str:
        return hashlib.sha256(self._canonical()).hexdigest()

    def _canonical(self) -> bytes:
        document = {
            "schema_version": MODEL_ROUTING_EXPERIMENT_SCHEMA,
            "comparison_id": self.comparison_id,
            "treatment_models": dict(sorted(self.treatment_models.items())),
            "seeds": list(self.seeds),
            "prices": {
                key: {
                    "input_microunits_per_million": (
                        value.input_microunits_per_million
                    ),
                    "output_microunits_per_million": (
                        value.output_microunits_per_million
                    ),
                }
                for key, value in sorted(self.prices.items())
            },
        }
        return json.dumps(
            document, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate_key:{key}")
        result[key] = value
    return result


def _require_int(value: object, *, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"invalid_type:{name}")
    if value < minimum or value > maximum:
        raise ValueError(f"out_of_range:{name}")
    return value


def load_model_routing_experiment(payload: bytes) -> ModelRoutingExperimentSpec:
    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")
    if len(payload) > _MAX_INPUT_BYTES:
        raise ValueError("input_too_large")
    try:
        data = json.loads(payload, object_pairs_hook=_reject_duplicate_keys)
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid_json") from exc
    if not isinstance(data, dict):
        raise ValueError("invalid_object")
    if set(data) != {
        "schema_version",
        "runner_config",
        "comparison_id",
        "treatment_models",
        "seeds",
        "prices",
    }:
        raise ValueError("invalid_keys")
    if data["schema_version"] != MODEL_ROUTING_EXPERIMENT_SCHEMA:
        raise ValueError("unsupported_schema_version")
    comparison_id = data["comparison_id"]
    if not isinstance(comparison_id, str) or not _COMPARISON_ID_RE.fullmatch(
        comparison_id
    ):
        raise ValueError("invalid_comparison_id")
    runner_config = data["runner_config"]
    if not isinstance(runner_config, dict):
        raise ValueError("invalid_runner_config")
    models = data["treatment_models"]
    if not isinstance(models, dict) or set(models) != set(ROUTING_TASKS):
        raise ValueError("invalid_treatment_models")
    for task, model in models.items():
        if not isinstance(model, str) or not model:
            raise ValueError(f"invalid_treatment_model:{task}")
    seeds_raw = data["seeds"]
    if not isinstance(seeds_raw, list) or not 1 <= len(seeds_raw) <= _MAX_SEEDS:
        raise ValueError("invalid_seeds")
    seeds = tuple(
        _require_int(seed, name="seeds", minimum=0, maximum=2**63 - 1)
        for seed in seeds_raw
    )
    if len(set(seeds)) != len(seeds):
        raise ValueError("duplicate_seed")
    prices_raw = data["prices"]
    if not isinstance(prices_raw, dict):
        raise ValueError("invalid_prices")
    if set(prices_raw) - set(models.values()):
        raise ValueError("extraneous_price")
    prices: dict[str, RoutingPrice] = {}
    for model, price in prices_raw.items():
        if not isinstance(price, dict) or set(price) != {
            "input_microunits_per_million",
            "output_microunits_per_million",
        }:
            raise ValueError(f"invalid_price:{model}")
        prices[model] = RoutingPrice(
            input_microunits_per_million=_require_int(
                price["input_microunits_per_million"],
                name=f"price:{model}:input",
                minimum=0,
                maximum=_MAX_PRICE,
            ),
            output_microunits_per_million=_require_int(
                price["output_microunits_per_million"],
                name=f"price:{model}:output",
                minimum=0,
                maximum=_MAX_PRICE,
            ),
        )
    runner_payload = json.dumps(
        runner_config, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return ModelRoutingExperimentSpec(
        runner_config_payload=runner_payload,
        comparison_id=comparison_id,
        treatment_models=dict(models),
        seeds=seeds,
        prices=prices,
    )


def _estimate_cost(
    input_tokens: int | None,
    output_tokens: int | None,
    price: RoutingPrice | None,
) -> int | None:
    if input_tokens is None or output_tokens is None or price is None:
        return None
    return (
        input_tokens * price.input_microunits_per_million
        + output_tokens * price.output_microunits_per_million
        + 500_000
    ) // 1_000_000


@dataclass(frozen=True, slots=True)
class RoutingRow:
    seed: int
    arm: str
    task: str
    model: str
    attempted: bool
    structured: bool
    accepted: bool
    rubric_hit: bool
    input_tokens: int | None
    output_tokens: int | None
    elapsed_micros: int | None
    cost_microunits: int | None
    replay_verified: bool | None = None

    def document(self) -> dict[str, object]:
        return {
            "seed": self.seed,
            "arm": self.arm,
            "task": self.task,
            "model": self.model,
            "attempted": self.attempted,
            "structured": self.structured,
            "accepted": self.accepted,
            "rubric_hit": self.rubric_hit,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "elapsed_micros": self.elapsed_micros,
            "cost_microunits": self.cost_microunits,
            "replay_verified": self.replay_verified,
        }


def _nearest_rank(values: list[int], percentile: int) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(percentile / 100 * len(ordered)) - 1)
    return ordered[index]


@dataclass(frozen=True, slots=True)
class ModelRoutingReport:
    spec: ModelRoutingExperimentSpec
    rows: tuple[RoutingRow, ...]
    fixture_digest: str
    complete: bool

    def document(self) -> dict[str, object]:
        summaries: dict[str, dict[str, object]] = {}
        for task in ROUTING_TASKS:
            for arm in ("baseline", "treatment"):
                task_rows = [
                    row for row in self.rows if row.task == task and row.arm == arm
                ]
                latencies = [
                    row.elapsed_micros
                    for row in task_rows
                    if row.elapsed_micros is not None
                ]
                summaries[f"{task}:{arm}"] = {
                    "expected": len(self.spec.seeds),
                    "attempted": sum(1 for row in task_rows if row.attempted),
                    "structured": sum(1 for row in task_rows if row.structured),
                    "accepted": sum(1 for row in task_rows if row.accepted),
                    "fallback": sum(1 for row in task_rows if not row.accepted),
                    "rubric_hits": sum(1 for row in task_rows if row.rubric_hit),
                    "verified_replay": sum(
                        1 for row in task_rows if row.replay_verified is True
                    ),
                    "known_cost": sum(
                        1 for row in task_rows if row.cost_microunits is not None
                    ),
                    "known_latency": len(latencies),
                    "elapsed_p50_micros": _nearest_rank(latencies, 50),
                    "elapsed_p95_micros": _nearest_rank(latencies, 95),
                }
        pairs: dict[str, dict[str, object]] = {}
        for task in ROUTING_TASKS:
            for metric in ("cost_microunits", "elapsed_micros"):
                paired: list[int] = []
                for seed in self.spec.seeds:
                    baseline = next(
                        (
                            row
                            for row in self.rows
                            if row.seed == seed
                            and row.task == task
                            and row.arm == "baseline"
                        ),
                        None,
                    )
                    treatment = next(
                        (
                            row
                            for row in self.rows
                            if row.seed == seed
                            and row.task == task
                            and row.arm == "treatment"
                        ),
                        None,
                    )
                    if baseline is None or treatment is None:
                        continue
                    left = getattr(baseline, metric)
                    right = getattr(treatment, metric)
                    if left is None or right is None:
                        continue
                    paired.append(right - left)
                pairs[f"{task}:{metric}"] = {
                    "pair_count": len(paired),
                    "mean_difference": (
                        None if not paired else round(sum(paired) / len(paired), 3)
                    ),
                }
        return {
            "schema_version": MODEL_ROUTING_REPORT_SCHEMA,
            "comparison_id": self.spec.comparison_id,
            "experiment_digest": self.spec.digest,
            "fixture_digest": self.fixture_digest,
            "complete": self.complete,
            "rows": [row.document() for row in self.rows],
            "summaries": summaries,
            "paired_differences": pairs,
        }

    def encode(self) -> bytes:
        encoded = json.dumps(
            self.document(), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        if len(encoded) > _MAX_REPORT_BYTES:
            raise ValueError("report_too_large")
        return encoded


async def run_model_routing_experiment(
    spec: ModelRoutingExperimentSpec,
    *,
    base_model: str,
    provider_factory: Any,
    clock: Any,
) -> ModelRoutingReport:
    """Run every seed/case under a one-model baseline and a routed treatment."""
    rows: list[RoutingRow] = []
    digests: list[str] = []
    for ordinal, seed in enumerate(spec.seeds):
        cases = build_cases(seed)
        digests.extend(case.digest for case in cases)
        order = (
            ("baseline", "treatment") if ordinal % 2 == 0 else ("treatment", "baseline")
        )
        for arm in order:
            models = (
                {task: base_model for task in ROUTING_TASKS}
                if arm == "baseline"
                else dict(spec.treatment_models)
            )
            router = build_router(base_model=base_model, models=dict(models))
            provider = provider_factory(router, seed=seed, arm=arm)
            try:
                for case in cases:
                    started = clock()
                    outcome = await invoke_case(
                        provider,
                        case,
                        comparison_id=spec.comparison_id,
                        seed=seed,
                    )
                    elapsed = int((clock() - started) * 1_000_000)
                    selected = outcome.selected_id
                    price = spec.prices.get(models[case.task])
                    rows.append(
                        RoutingRow(
                            seed=seed,
                            arm=arm,
                            task=case.task,
                            model=models[case.task],
                            attempted=True,
                            structured=outcome.structured,
                            accepted=selected is not None,
                            rubric_hit=selected == case.rubric_candidate_id,
                            input_tokens=outcome.input_tokens,
                            output_tokens=outcome.output_tokens,
                            elapsed_micros=elapsed,
                            cost_microunits=_estimate_cost(
                                outcome.input_tokens, outcome.output_tokens, price
                            ),
                            replay_verified=outcome.replay_verified,
                        )
                    )
            finally:
                close = getattr(provider, "close", None)
                if close is not None:
                    await close()
    fixture_digest = hashlib.sha256("|".join(digests).encode("utf-8")).hexdigest()
    complete = all(
        row.structured and row.accepted and row.replay_verified is not False
        for row in rows
    )
    return ModelRoutingReport(
        spec=spec,
        rows=tuple(rows[:320]),
        fixture_digest=fixture_digest,
        complete=complete,
    )


def publish_report(
    path: Path, report: ModelRoutingReport, *, audit_writer: object | None = None
) -> None:
    payload = report.encode()
    if path.exists():
        if path.read_bytes() == payload:
            return
        raise ValueError("report_exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(payload)
    try:
        tmp.replace(path)
    except OSError:
        if path.exists() and path.read_bytes() == payload:
            return
        raise
    if audit_writer is not None:
        from simulation.research_audit import ResearchAuditWorkflowKind

        digest = hashlib.sha256(payload).hexdigest()
        start = audit_writer.begin_detached(  # type: ignore[attr-defined]
            run_id=f"routing:{hashlib.sha256(report.spec.comparison_id.encode()).hexdigest()[:48]}",
            experiment_id="model_routing@1",
            native_execution_id=report.fixture_digest,
            unit_id="report",
            workflow_kind=ResearchAuditWorkflowKind.GROUPED,
            fixture_id="model-routing",
        )
        audit_writer.publish_report(  # type: ignore[attr-defined]
            start,
            native_input_digest=report.fixture_digest,
            native_terminal_digest=digest,
            dataset_schema="model-routing-report-v1",
            dataset_digest=digest,
            dataset_payload=payload,
            report_digest=digest,
            report_payload=payload,
            method_id="model-routing",
            method_version="1",
            coverage="complete" if report.complete else "partial",
        )

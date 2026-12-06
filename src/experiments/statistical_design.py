"""Frozen matched-study design for detached V4 statistical experiments.

The design layer is registry-independent: callers supply an already resolved
control/treatment design plus narrow normalization hooks. It validates that all
arms are materially identical except for one declared factor, computes the
study digest, materializes the ordered roster, and emits the retained manifest.
It never constructs a runner and never reads a live preset registry.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, cast

from experiments.coordinator import ExperimentAssignment, materialize_assignments
from experiments.models import (
    EXPERIMENT_SCHEMA_VERSION,
    ExperimentCondition,
    ExperimentDefinition,
    ExperimentSeedMatrix,
)
from simulation.models import DERIVATION_VERSION_V3, RunId
from simulation.runner_models import RunnerStopPolicy, SimulationRunnerConfig
from simulation.runner_serialization import (
    runner_config_fingerprint,
    scenario_fingerprint,
)
from world.identifiers import require_stable_id

__all__ = [
    "ENDPOINT_EFFECT_DIRECTIONS",
    "ENDPOINT_EFFECT_SIZES",
    "MAX_STATISTICAL_SPEC_BYTES",
    "STATISTICAL_MANIFEST_SCHEMA",
    "STATISTICAL_STUDY_SPEC_SCHEMA",
    "ArmTemplate",
    "EndpointSpec",
    "ExecutionProvenance",
    "FrozenStudy",
    "PreparedStudy",
    "ResolvedArm",
    "ResolvedDesign",
    "RosterExclusion",
    "RosterRow",
    "StatisticalDesignError",
    "StatisticalStudySpec",
    "StudyDescriptor",
    "canonical_json_bytes",
    "decode_frozen_study",
    "decode_statistical_study_spec",
    "freeze_study",
    "load_frozen_study",
    "manifest_to_document",
    "spec_to_document",
]

_LOG: Final[logging.Logger] = logging.getLogger("experiments.statistical_design")

STATISTICAL_STUDY_SPEC_SCHEMA: Final[str] = "statistical-study-spec-v1"
STATISTICAL_MANIFEST_SCHEMA: Final[str] = "statistical-study-manifest-v1"
STATISTICAL_DIGEST_SCHEMA: Final[str] = "statistical-study-digest-v1"

MAX_STATISTICAL_SPEC_BYTES: Final[int] = 512 * 1024
MAX_STATISTICAL_MANIFEST_BYTES: Final[int] = 2 * 1024 * 1024

_MAX_SEEDS: Final[int] = 64
_MAX_LEVELS: Final[int] = 4
_MAX_SEED: Final[int] = (2**32) - 1
_MAX_REASON_DETAIL: Final[int] = 240
_CONFIDENCES: Final[frozenset[float]] = frozenset({0.90, 0.95, 0.99})
_PROTOCOL_EXCLUSION: Final[str] = "protocol_exclusion"
_CODE_REVISION = re.compile(r"^[0-9a-f]{7,64}$")
_CONTROL_ARM: Final[str] = "control"

ENDPOINT_EFFECT_DIRECTIONS: Final[tuple[str, ...]] = ("treatment_minus_control",)
ENDPOINT_EFFECT_SIZES: Final[tuple[str, ...]] = ("native_only", "paired_dz")


class StatisticalDesignError(ValueError):
    """Closed validation failure for a statistical study design."""

    def __init__(self, code: str, path: str = "$") -> None:
        super().__init__(code)
        self.code = code
        self.path = path


def _fail(code: str, path: str = "$") -> StatisticalDesignError:
    return StatisticalDesignError(code, path)


def _require_mapping(value: object, path: str) -> Mapping[str, object]:
    if type(value) is not dict:
        raise _fail("invalid_type", path)
    return value


def _require_exact_keys(
    value: Mapping[str, object], expected: frozenset[str], path: str
) -> None:
    keys = frozenset(value.keys())
    if keys != expected:
        raise _fail("unknown_or_missing_keys", path)


def _require_text(value: object, path: str, *, maximum: int = 128) -> str:
    if type(value) is not str:
        raise _fail("invalid_text", path)
    if not value or len(value) > maximum:
        raise _fail("invalid_text_length", path)
    if value != value.strip():
        raise _fail("invalid_text_whitespace", path)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise _fail("invalid_text_control", path)
    return value


def _require_reason_detail(value: object, path: str) -> str:
    if type(value) is not str:
        raise _fail("invalid_exclusion_detail", path)
    if not (1 <= len(value) <= _MAX_REASON_DETAIL):
        raise _fail("invalid_exclusion_detail_length", path)
    if value != value.strip():
        raise _fail("invalid_exclusion_detail_whitespace", path)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise _fail("invalid_exclusion_detail_control", path)
    return value


def _require_seed(value: object, path: str) -> int:
    if isinstance(value, bool) or type(value) is not int:
        raise _fail("invalid_seed", path)
    if value < 0 or value > _MAX_SEED:
        raise _fail("invalid_seed_range", path)
    return value


def _require_confidence(value: object, path: str) -> float:
    if isinstance(value, bool) or type(value) not in {int, float}:
        raise _fail("invalid_confidence", path)
    number = float(cast(float | int, value))
    if not math.isfinite(number) or number not in _CONFIDENCES:
        raise _fail("invalid_confidence", path)
    return number


def _canonical_dumps(document: object) -> str:
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonical_json_bytes(document: object) -> bytes:
    """Canonical UTF-8 JSON with sorted keys, compact separators, one LF."""

    return (_canonical_dumps(document) + "\n").encode("utf-8")


def _reject_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _fail("duplicate_key", f"$.{key}")
        result[key] = value
    return result


def _decode_json(payload: bytes | str, *, maximum: int) -> object:
    if isinstance(payload, bytes):
        if len(payload) > maximum:
            raise _fail("input_too_large")
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _fail("invalid_utf8") from exc
    elif isinstance(payload, str):
        if len(payload.encode("utf-8")) > maximum:
            raise _fail("input_too_large")
        text = payload
    else:
        raise TypeError("payload must be bytes or str")
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicate_pairs)
    except StatisticalDesignError:
        raise
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise _fail("invalid_json") from exc


@dataclass(frozen=True, slots=True)
class EndpointSpec:
    """One declared scalar primary endpoint for a preset."""

    endpoint_id: str
    unit: str
    revision: str
    effect_direction: str = ENDPOINT_EFFECT_DIRECTIONS[0]
    effect_size: str = "native_only"

    def __post_init__(self) -> None:
        require_stable_id("endpoint_id", self.endpoint_id)
        _require_text(self.unit, "$.endpoint.unit", maximum=64)
        require_stable_id("endpoint.revision", self.revision)
        if self.effect_direction not in ENDPOINT_EFFECT_DIRECTIONS:
            raise ValueError("unsupported endpoint effect_direction")
        if self.effect_size not in ENDPOINT_EFFECT_SIZES:
            raise ValueError("unsupported endpoint effect_size")

    def to_document(self) -> dict[str, object]:
        return {
            "endpoint_id": self.endpoint_id,
            "unit": self.unit,
            "revision": self.revision,
            "effect_direction": self.effect_direction,
            "effect_size": self.effect_size,
        }


def _endpoint_from_document(value: object) -> EndpointSpec:
    document = _require_mapping(value, "$.endpoint")
    _require_exact_keys(
        document,
        frozenset(
            {
                "endpoint_id",
                "unit",
                "revision",
                "effect_direction",
                "effect_size",
            }
        ),
        "$.endpoint",
    )
    return EndpointSpec(
        endpoint_id=_require_text(
            document["endpoint_id"], "$.endpoint.endpoint_id"
        ),
        unit=_require_text(document["unit"], "$.endpoint.unit", maximum=64),
        revision=_require_text(document["revision"], "$.endpoint.revision"),
        effect_direction=_require_text(
            document["effect_direction"], "$.endpoint.effect_direction"
        ),
        effect_size=_require_text(
            document["effect_size"], "$.endpoint.effect_size"
        ),
    )


@dataclass(frozen=True, slots=True)
class StatisticalStudySpec:
    """Researcher-authored study request decoded from strict JSON."""

    schema: str
    preset_id: str
    seeds: tuple[int, ...]
    levels: tuple[str, ...]
    confidence: float
    exclusions: tuple[RosterExclusion, ...]

    def __post_init__(self) -> None:
        if self.schema != STATISTICAL_STUDY_SPEC_SCHEMA:
            raise ValueError("unsupported statistical study schema")
        require_stable_id("preset_id", self.preset_id)
        if isinstance(self.seeds, (set, frozenset)) or not isinstance(
            self.seeds, Sequence
        ):
            raise TypeError("seeds must be ordered")
        seeds = tuple(_require_seed(value, "$.seeds") for value in self.seeds)
        if not (1 <= len(seeds) <= _MAX_SEEDS):
            raise ValueError("seeds count out of range")
        if len(set(seeds)) != len(seeds):
            raise ValueError("seeds must be unique")
        object.__setattr__(self, "seeds", tuple(sorted(seeds)))
        if isinstance(self.levels, (set, frozenset)) or not isinstance(
            self.levels, Sequence
        ):
            raise TypeError("levels must be ordered")
        levels = tuple(
            _require_text(value, "$.levels", maximum=110) for value in self.levels
        )
        if not (1 <= len(levels) <= _MAX_LEVELS):
            raise ValueError("levels count out of range")
        if len(set(levels)) != len(levels):
            raise ValueError("levels must be unique")
        object.__setattr__(self, "levels", levels)
        object.__setattr__(
            self, "confidence", _require_confidence(self.confidence, "$.confidence")
        )
        if isinstance(self.exclusions, (set, frozenset)) or not isinstance(
            self.exclusions, Sequence
        ):
            raise TypeError("exclusions must be ordered")
        allowed = {_CONTROL_ARM} | {f"treatment-{level}" for level in levels}
        seed_set = set(self.seeds)
        seen: set[tuple[str, int]] = set()
        for row in self.exclusions:
            if type(row) is not RosterExclusion:
                raise TypeError("exclusions entries must be RosterExclusion")
            if row.arm_id not in allowed:
                raise ValueError("exclusion arm_id is not in roster")
            if row.seed not in seed_set:
                raise ValueError("exclusion seed is not in roster")
            key = (row.arm_id, row.seed)
            if key in seen:
                raise ValueError("duplicate exclusion")
            seen.add(key)
        object.__setattr__(
            self,
            "exclusions",
            tuple(
                sorted(
                    self.exclusions,
                    key=lambda row: (
                        0 if row.arm_id == _CONTROL_ARM else levels.index(
                            row.arm_id.removeprefix("treatment-")
                        )
                        + 1,
                        row.seed,
                    ),
                )
            ),
        )

    def to_document(self) -> dict[str, object]:
        return spec_to_document(self)


@dataclass(frozen=True, slots=True)
class RosterExclusion:
    """Mandatory predeclared reason for skipping a planned assignment."""

    arm_id: str
    seed: int
    reason_code: str
    reason_detail: str

    def __post_init__(self) -> None:
        require_stable_id("arm_id", self.arm_id)
        _require_seed(self.seed, "$.exclusions.seed")
        if self.reason_code != _PROTOCOL_EXCLUSION:
            raise ValueError("unsupported exclusion reason_code")
        _require_reason_detail(self.reason_detail, "$.exclusions.reason_detail")

    def to_document(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "seed": self.seed,
            "reason_code": self.reason_code,
            "reason_detail": self.reason_detail,
        }


def spec_to_document(spec: StatisticalStudySpec) -> dict[str, object]:
    return {
        "schema": spec.schema,
        "preset_id": spec.preset_id,
        "seeds": list(spec.seeds),
        "levels": list(spec.levels),
        "confidence": spec.confidence,
        "exclusions": [row.to_document() for row in spec.exclusions],
    }


def decode_statistical_study_spec(
    payload: bytes | str | Mapping[str, object],
) -> StatisticalStudySpec:
    """Decode ``statistical-study-spec-v1`` with duplicate/unknown-key checks."""

    if isinstance(payload, Mapping):
        document: object = dict(payload)
    else:
        document = _decode_json(payload, maximum=MAX_STATISTICAL_SPEC_BYTES)
    top = _require_mapping(document, "$")
    _require_exact_keys(
        top,
        frozenset(
            {"schema", "preset_id", "seeds", "levels", "confidence", "exclusions"}
        ),
        "$",
    )
    if top["schema"] != STATISTICAL_STUDY_SPEC_SCHEMA:
        raise _fail("unsupported_schema", "$.schema")
    seeds_value = top["seeds"]
    if type(seeds_value) is not list:
        raise _fail("invalid_seeds", "$.seeds")
    levels_value = top["levels"]
    if type(levels_value) is not list:
        raise _fail("invalid_levels", "$.levels")
    exclusions_value = top["exclusions"]
    if type(exclusions_value) is not list:
        raise _fail("invalid_exclusions", "$.exclusions")
    exclusions: list[RosterExclusion] = []
    for index, item in enumerate(exclusions_value):
        path = f"$.exclusions[{index}]"
        row = _require_mapping(item, path)
        _require_exact_keys(
            row,
            frozenset({"arm_id", "seed", "reason_code", "reason_detail"}),
            path,
        )
        exclusions.append(
            RosterExclusion(
                arm_id=_require_text(row["arm_id"], f"{path}.arm_id"),
                seed=_require_seed(row["seed"], f"{path}.seed"),
                reason_code=_require_text(
                    row["reason_code"], f"{path}.reason_code"
                ),
                reason_detail=_require_reason_detail(
                    row["reason_detail"], f"{path}.reason_detail"
                ),
            )
        )
    try:
        return StatisticalStudySpec(
            schema=STATISTICAL_STUDY_SPEC_SCHEMA,
            preset_id=_require_text(top["preset_id"], "$.preset_id"),
            seeds=tuple(
                _require_seed(value, f"$.seeds[{index}]")
                for index, value in enumerate(seeds_value)
            ),
            levels=tuple(
                _require_text(value, f"$.levels[{index}]", maximum=110)
                for index, value in enumerate(levels_value)
            ),
            confidence=_require_confidence(top["confidence"], "$.confidence"),
            exclusions=tuple(exclusions),
        )
    except StatisticalDesignError:
        raise
    except (TypeError, ValueError) as exc:
        raise _fail("invalid_spec") from exc


@dataclass(frozen=True, slots=True)
class StudyDescriptor:
    """Trusted metadata for the single registered factor and endpoint."""

    preset_id: str
    preset_revision: str
    factor_id: str
    control_value: str
    level_values: tuple[str, ...]
    horizon: int
    stochastic_identity: str
    endpoint: EndpointSpec

    def __post_init__(self) -> None:
        require_stable_id("descriptor.preset_id", self.preset_id)
        require_stable_id("descriptor.preset_revision", self.preset_revision)
        require_stable_id("descriptor.factor_id", self.factor_id)
        _require_text(self.control_value, "$.descriptor.control_value")
        if isinstance(self.level_values, (str, bytes)) or not isinstance(
            self.level_values, Sequence
        ):
            raise TypeError("level_values must be ordered")
        values = tuple(
            _require_text(value, "$.descriptor.level_values")
            for value in self.level_values
        )
        if not values or len(values) > _MAX_LEVELS:
            raise ValueError("descriptor level_values count out of range")
        if len(set(values)) != len(values):
            raise ValueError("descriptor level_values must be unique")
        if self.control_value in values:
            raise ValueError("control value must differ from treatment levels")
        object.__setattr__(self, "level_values", values)
        if isinstance(self.horizon, bool) or type(self.horizon) is not int:
            raise TypeError("horizon must be a positive int")
        if self.horizon < 1:
            raise ValueError("horizon must be a positive int")
        require_stable_id("descriptor.stochastic_identity", self.stochastic_identity)
        if type(self.endpoint) is not EndpointSpec:
            raise TypeError("endpoint must be EndpointSpec")

    def to_document(self) -> dict[str, object]:
        return {
            "preset_id": self.preset_id,
            "preset_revision": self.preset_revision,
            "factor_id": self.factor_id,
            "control_value": self.control_value,
            "level_values": list(self.level_values),
            "horizon": self.horizon,
            "stochastic_identity": self.stochastic_identity,
            "endpoint": self.endpoint.to_document(),
        }


def _descriptor_from_document(value: object) -> StudyDescriptor:
    document = _require_mapping(value, "$.descriptor")
    _require_exact_keys(
        document,
        frozenset(
            {
                "preset_id",
                "preset_revision",
                "factor_id",
                "control_value",
                "level_values",
                "horizon",
                "stochastic_identity",
                "endpoint",
            }
        ),
        "$.descriptor",
    )
    levels_value = document["level_values"]
    if type(levels_value) is not list:
        raise _fail("invalid_levels", "$.descriptor.level_values")
    return StudyDescriptor(
        preset_id=_require_text(document["preset_id"], "$.descriptor.preset_id"),
        preset_revision=_require_text(
            document["preset_revision"], "$.descriptor.preset_revision"
        ),
        factor_id=_require_text(document["factor_id"], "$.descriptor.factor_id"),
        control_value=_require_text(
            document["control_value"], "$.descriptor.control_value"
        ),
        level_values=tuple(
            _require_text(item, "$.descriptor.level_values")
            for item in levels_value
        ),
        horizon=document["horizon"],  # type: ignore[arg-type]
        stochastic_identity=_require_text(
            document["stochastic_identity"], "$.descriptor.stochastic_identity"
        ),
        endpoint=_endpoint_from_document(document["endpoint"]),
    )


@dataclass(frozen=True, slots=True)
class ExecutionProvenance:
    """Execution identity retained with a frozen study and verified report."""

    package_version: str
    code_revision: str
    python_version: str
    numpy_version: str
    scipy_version: str

    def __post_init__(self) -> None:
        _require_text(self.package_version, "$.provenance.package_version")
        if type(self.code_revision) is not str or not _CODE_REVISION.fullmatch(
            self.code_revision
        ):
            raise ValueError("code_revision must be 7-64 lowercase hex characters")
        _require_text(self.python_version, "$.provenance.python_version")
        _require_text(self.numpy_version, "$.provenance.numpy_version")
        _require_text(self.scipy_version, "$.provenance.scipy_version")

    def to_document(self) -> dict[str, object]:
        return {
            "package_version": self.package_version,
            "code_revision": self.code_revision,
            "python_version": self.python_version,
            "numpy_version": self.numpy_version,
            "scipy_version": self.scipy_version,
        }


def _provenance_from_document(value: object) -> ExecutionProvenance:
    document = _require_mapping(value, "$.provenance")
    _require_exact_keys(
        document,
        frozenset(
            {
                "package_version",
                "code_revision",
                "python_version",
                "numpy_version",
                "scipy_version",
            }
        ),
        "$.provenance",
    )
    return ExecutionProvenance(
        package_version=_require_text(
            document["package_version"], "$.provenance.package_version"
        ),
        code_revision=_require_text(
            document["code_revision"], "$.provenance.code_revision"
        ),
        python_version=_require_text(
            document["python_version"], "$.provenance.python_version"
        ),
        numpy_version=_require_text(
            document["numpy_version"], "$.provenance.numpy_version"
        ),
        scipy_version=_require_text(
            document["scipy_version"], "$.provenance.scipy_version"
        ),
    )


@dataclass(frozen=True, slots=True)
class ResolvedArm:
    """One live-resolved arm before seed expansion."""

    arm_id: str
    level_id: str | None
    factor_value: str
    config: SimulationRunnerConfig

    def __post_init__(self) -> None:
        require_stable_id("arm_id", self.arm_id)
        if self.level_id is not None:
            _require_text(self.level_id, "$.arm.level_id", maximum=110)
        _require_text(self.factor_value, "$.arm.factor_value")
        if type(self.config) is not SimulationRunnerConfig:
            raise TypeError("config must be SimulationRunnerConfig")


@dataclass(frozen=True, slots=True)
class ResolvedDesign:
    """Trusted resolved arms plus narrow normalization hooks from a preset."""

    descriptor: StudyDescriptor
    control: ResolvedArm
    treatments: tuple[ResolvedArm, ...]
    normalize_config: Callable[[SimulationRunnerConfig], SimulationRunnerConfig]
    read_factor: Callable[[SimulationRunnerConfig], str]

    def __post_init__(self) -> None:
        if type(self.descriptor) is not StudyDescriptor:
            raise TypeError("descriptor must be StudyDescriptor")
        if type(self.control) is not ResolvedArm:
            raise TypeError("control must be ResolvedArm")
        if isinstance(self.treatments, (str, bytes)) or not isinstance(
            self.treatments, Sequence
        ):
            raise TypeError("treatments must be ordered")
        for arm in self.treatments:
            if type(arm) is not ResolvedArm:
                raise TypeError("treatments entries must be ResolvedArm")
        if not callable(self.normalize_config):
            raise TypeError("normalize_config must be callable")
        if not callable(self.read_factor):
            raise TypeError("read_factor must be callable")


@dataclass(frozen=True, slots=True)
class ArmTemplate:
    """Seed-independent arm identity retained inside the study digest."""

    arm_id: str
    role: str
    level_id: str | None
    factor_value: str
    config_fingerprint: str
    scenario_fingerprint: str

    def to_document(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "role": self.role,
            "level_id": self.level_id,
            "factor_value": self.factor_value,
            "config_fingerprint": self.config_fingerprint,
            "scenario_fingerprint": self.scenario_fingerprint,
        }


@dataclass(frozen=True, slots=True)
class RosterRow:
    """One planned assignment and its optional predeclared exclusion."""

    arm_id: str
    role: str
    level_id: str | None
    seed: int
    run_id: str
    config_fingerprint: str
    exclusion: RosterExclusion | None

    def __post_init__(self) -> None:
        require_stable_id("roster.arm_id", self.arm_id)
        if self.role not in {"control", "treatment"}:
            raise ValueError("roster role must be control or treatment")
        _require_seed(self.seed, "$.roster.seed")
        require_stable_id("roster.run_id", self.run_id)
        if type(self.config_fingerprint) is not str or len(
            self.config_fingerprint
        ) != 64:
            raise ValueError("roster config_fingerprint must be a sha256 hex")
        if self.exclusion is not None and type(self.exclusion) is not RosterExclusion:
            raise TypeError("roster exclusion must be RosterExclusion or None")

    def to_document(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "role": self.role,
            "level_id": self.level_id,
            "seed": self.seed,
            "run_id": self.run_id,
            "config_fingerprint": self.config_fingerprint,
            "exclusion": (
                None if self.exclusion is None else self.exclusion.to_document()
            ),
        }


@dataclass(frozen=True, slots=True)
class FrozenStudy:
    """Retained manifest only; never contains a live config or callable."""

    schema: str
    study_digest: str
    spec: StatisticalStudySpec
    descriptor: StudyDescriptor
    provenance: ExecutionProvenance
    scenario_fingerprint: str
    arm_templates: tuple[ArmTemplate, ...]
    roster: tuple[RosterRow, ...]

    def to_document(self) -> dict[str, object]:
        return manifest_to_document(self)


@dataclass(frozen=True, slots=True)
class PreparedStudy:
    """Frozen manifest plus in-process seed-expanded assignments."""

    manifest: FrozenStudy
    assignments: tuple[ExperimentAssignment, ...]


def _arm_order(spec: StatisticalStudySpec) -> dict[str, int]:
    order = {_CONTROL_ARM: 0}
    for index, level in enumerate(spec.levels):
        order[f"treatment-{level}"] = index + 1
    return order


def _arm_id_for(level: str) -> str:
    return f"treatment-{level}"


def _validate_template_config(
    config: SimulationRunnerConfig, descriptor: StudyDescriptor, path: str
) -> None:
    if config.seed != 0:
        raise _fail("template_seed_not_zero", path)
    stop = config.stop_policy
    if type(stop) is not RunnerStopPolicy:
        raise _fail("invalid_stop_policy", path)
    if stop.max_ticks != descriptor.horizon:
        raise _fail("horizon_mismatch", path)
    if stop.stop_on_all_agents_terminal:
        raise _fail("runtime_terminal_stop_not_disabled", path)
    if stop.allow_injected_stop:
        raise _fail("injected_stop_not_disabled", path)
    if config.derivation_version != DERIVATION_VERSION_V3:
        raise _fail("derivation_version_mismatch", path)
    if config.stochastic_identity.value != descriptor.stochastic_identity:
        raise _fail("stochastic_identity_mismatch", path)
    if config.provider.recording_policy.value != "deterministic_fake":
        raise _fail("provider_not_deterministic_fake", path)
    if config.provider.adapter_kind.value != "disabled":
        raise _fail("provider_adapter_not_disabled", path)
    if config.persistence.durable:
        raise _fail("durable_persistence_forbidden", path)
    if config.generational_run is not None:
        raise _fail("generational_recipe_forbidden", path)


def _validate_arms(
    spec: StatisticalStudySpec, resolved: ResolvedDesign
) -> tuple[
    tuple[ResolvedArm, ...],
    tuple[SimulationRunnerConfig, ...],
    str,
    tuple[ArmTemplate, ...],
]:
    descriptor = resolved.descriptor
    if descriptor.preset_id != spec.preset_id:
        raise _fail("preset_id_mismatch", "$.preset_id")
    if descriptor.level_values != spec.levels:
        raise _fail("resolved_levels_mismatch", "$.levels")
    control = resolved.control
    if control.arm_id != _CONTROL_ARM or control.level_id is not None:
        raise _fail("control_arm_invalid", "$.control")
    if len(resolved.treatments) != len(spec.levels):
        raise _fail("treatment_count_mismatch", "$.treatments")
    for arm, level in zip(resolved.treatments, spec.levels, strict=True):
        if arm.arm_id != _arm_id_for(level):
            raise _fail("treatment_arm_id_mismatch", "$.treatments")
        if arm.level_id != level:
            raise _fail("treatment_level_mismatch", "$.treatments")

    try:
        factor_values = [resolved.read_factor(control.config)] + [
            resolved.read_factor(arm.config) for arm in resolved.treatments
        ]
        normalized = [resolved.normalize_config(control.config)] + [
            resolved.normalize_config(arm.config) for arm in resolved.treatments
        ]
    except StatisticalDesignError:
        raise
    except Exception as exc:
        raise _fail("normalization_failed") from exc

    if factor_values[0] != descriptor.control_value:
        raise _fail("control_factor_value_mismatch", "$.control")
    for index, (arm, level) in enumerate(
        zip(resolved.treatments, spec.levels, strict=True), start=1
    ):
        if factor_values[index] != level:
            raise _fail("treatment_factor_value_mismatch", "$.treatments")
        if arm.factor_value != level:
            raise _fail("declared_factor_value_mismatch", "$.treatments")
        if _require_text(arm.factor_value, "$.treatments.factor_value") == (
            descriptor.control_value
        ):
            raise _fail("undeclared_factor_change", "$.treatments")
        if runner_config_fingerprint(arm.config) == runner_config_fingerprint(
            control.config
        ):
            raise _fail("treatment_not_distinct", "$.treatments")

    arms = (control, *resolved.treatments)
    configs = (control.config, *(arm.config for arm in resolved.treatments))
    for index, config in enumerate(configs):
        _validate_template_config(
            config, descriptor, f"$.arms[{index}]"
        )

    baseline = normalized[0]
    baseline_encoded = runner_config_fingerprint(baseline)
    for config in normalized[1:]:
        if config != baseline or (
            runner_config_fingerprint(config) != baseline_encoded
        ):
            raise _fail("undeclared_change", "$.treatments")
    scenario_fp = scenario_fingerprint(control.config)
    for config in configs[1:]:
        if scenario_fingerprint(config) != scenario_fp:
            raise _fail("scenario_mismatch", "$.treatments")

    templates = tuple(
        ArmTemplate(
            arm_id=arm.arm_id,
            role="control" if arm.level_id is None else "treatment",
            level_id=arm.level_id,
            factor_value=arm.factor_value,
            config_fingerprint=runner_config_fingerprint(arm.config),
            scenario_fingerprint=scenario_fp,
        )
        for arm in arms
    )
    return arms, configs, scenario_fp, templates


def _digest_document(
    *,
    spec: StatisticalStudySpec,
    descriptor: StudyDescriptor,
    provenance: ExecutionProvenance,
    scenario_fp: str,
    templates: tuple[ArmTemplate, ...],
    roster_identity: Sequence[tuple[str, int, str]],
) -> dict[str, object]:
    return {
        "schema": STATISTICAL_DIGEST_SCHEMA,
        "spec": spec_to_document(spec),
        "descriptor": descriptor.to_document(),
        "provenance": provenance.to_document(),
        "scenario_fingerprint": scenario_fp,
        "arm_templates": [template.to_document() for template in templates],
        "roster": [
            {
                "arm_id": arm_id,
                "seed": seed,
                "config_fingerprint": fingerprint,
            }
            for arm_id, seed, fingerprint in roster_identity
        ],
    }


def _study_digest(document: Mapping[str, object]) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


def _run_id(study_digest: str, arm_id: str, seed: int) -> str:
    payload = canonical_json_bytes([study_digest, arm_id, seed])
    return f"stat-{hashlib.sha256(payload).hexdigest()[:48]}"


def freeze_study(
    spec: StatisticalStudySpec,
    provenance: ExecutionProvenance,
    resolved_design: ResolvedDesign,
) -> PreparedStudy:
    """Validate, digest, and materialize one matched study roster."""

    if type(spec) is not StatisticalStudySpec:
        raise TypeError("spec must be StatisticalStudySpec")
    if type(provenance) is not ExecutionProvenance:
        raise TypeError("provenance must be ExecutionProvenance")
    if type(resolved_design) is not ResolvedDesign:
        raise TypeError("resolved_design must be ResolvedDesign")
    try:
        arms, configs, scenario_fp, templates = _validate_arms(spec, resolved_design)
        conditions = tuple(
            ExperimentCondition(
                condition_id=arm.arm_id,
                label_code=arm.arm_id,
                runner_config=config,
            )
            for arm, config in zip(arms, configs, strict=True)
        )
        definition = ExperimentDefinition(
            experiment_id=spec.preset_id,
            schema_version=EXPERIMENT_SCHEMA_VERSION,
            seed_matrix=ExperimentSeedMatrix(seeds=spec.seeds),
            conditions=conditions,
            paired_world_group=f"{spec.preset_id}-world",
        )
        assignments = materialize_assignments(definition)
        expected = len(arms) * len(spec.seeds)
        if len(assignments) != expected:
            raise _fail("roster_size_mismatch")
        roster_identity = tuple(
            (
                assignment.condition_id,
                assignment.seed,
                runner_config_fingerprint(assignment.runner_config),
            )
            for assignment in assignments
        )
        digest_document = _digest_document(
            spec=spec,
            descriptor=resolved_design.descriptor,
            provenance=provenance,
            scenario_fp=scenario_fp,
            templates=templates,
            roster_identity=roster_identity,
        )
        digest = _study_digest(digest_document)
        exclusions = {
            (row.arm_id, row.seed): row for row in spec.exclusions
        }
        order = _arm_order(spec)
        rows: list[RosterRow] = []
        run_ids: set[str] = set()
        for assignment in assignments:
            key = (assignment.condition_id, assignment.seed)
            run_id = _run_id(digest, assignment.condition_id, assignment.seed)
            if run_id in run_ids:
                raise _fail("duplicate_run_id")
            run_ids.add(run_id)
            rows.append(
                RosterRow(
                    arm_id=assignment.condition_id,
                    role=(
                        "control"
                        if assignment.condition_id == _CONTROL_ARM
                        else "treatment"
                    ),
                    level_id=(
                        None
                        if assignment.condition_id == _CONTROL_ARM
                        else assignment.condition_id.removeprefix("treatment-")
                    ),
                    seed=assignment.seed,
                    run_id=run_id,
                    config_fingerprint=runner_config_fingerprint(
                        assignment.runner_config
                    ),
                    exclusion=exclusions.get(key),
                )
            )
        rows.sort(key=lambda row: (order[row.arm_id], row.seed))
        manifest = FrozenStudy(
            schema=STATISTICAL_MANIFEST_SCHEMA,
            study_digest=digest,
            spec=spec,
            descriptor=resolved_design.descriptor,
            provenance=provenance,
            scenario_fingerprint=scenario_fp,
            arm_templates=templates,
            roster=tuple(rows),
        )
        prepared_assignments = tuple(
            replace(
                assignment,
                run_id=RunId(
                    next(
                        row.run_id
                        for row in rows
                        if row.arm_id == assignment.condition_id
                        and row.seed == assignment.seed
                    )
                ),
            )
            for assignment in assignments
        )
        prepared_assignments = tuple(
            sorted(
                prepared_assignments,
                key=lambda item: (
                    order[item.condition_id],
                    item.seed,
                ),
            )
        )
        _LOG.info(
            "statistical_study_frozen preset_id=%s study_digest_prefix=%s "
            "seed_count=%s level_count=%s roster_count=%s",
            spec.preset_id,
            digest[:12],
            len(spec.seeds),
            len(spec.levels),
            len(rows),
        )
        return PreparedStudy(
            manifest=manifest, assignments=prepared_assignments
        )
    except StatisticalDesignError:
        _LOG.error(
            "statistical_study_invalid preset_id=%s reason_code=%s",
            spec.preset_id,
            "design_validation_failed",
        )
        raise


def manifest_to_document(manifest: FrozenStudy) -> dict[str, object]:
    if type(manifest) is not FrozenStudy:
        raise TypeError("manifest must be FrozenStudy")
    return {
        "schema": manifest.schema,
        "study_digest": manifest.study_digest,
        "spec": spec_to_document(manifest.spec),
        "descriptor": manifest.descriptor.to_document(),
        "provenance": manifest.provenance.to_document(),
        "scenario_fingerprint": manifest.scenario_fingerprint,
        "arm_templates": [row.to_document() for row in manifest.arm_templates],
        "roster": [row.to_document() for row in manifest.roster],
    }


def _manifest_document(document: Mapping[str, object]) -> dict[str, object]:
    return dict(document)


def _decode_manifest_document(document: object) -> FrozenStudy:
    top = _require_mapping(document, "$")
    _require_exact_keys(
        top,
        frozenset(
            {
                "schema",
                "study_digest",
                "spec",
                "descriptor",
                "provenance",
                "scenario_fingerprint",
                "arm_templates",
                "roster",
            }
        ),
        "$",
    )
    if top["schema"] != STATISTICAL_MANIFEST_SCHEMA:
        raise _fail("unsupported_manifest_schema", "$.schema")
    spec_document = top["spec"]
    if type(spec_document) is not dict:
        raise _fail("invalid_manifest_spec", "$.spec")
    spec = decode_statistical_study_spec(spec_document)
    descriptor = _descriptor_from_document(top["descriptor"])
    provenance = _provenance_from_document(top["provenance"])
    scenario_fp = _require_text(
        top["scenario_fingerprint"], "$.scenario_fingerprint"
    )
    templates_value = top["arm_templates"]
    if type(templates_value) is not list:
        raise _fail("invalid_arm_templates", "$.arm_templates")
    templates: list[ArmTemplate] = []
    for index, item in enumerate(templates_value):
        path = f"$.arm_templates[{index}]"
        row = _require_mapping(item, path)
        _require_exact_keys(
            row,
            frozenset(
                {
                    "arm_id",
                    "role",
                    "level_id",
                    "factor_value",
                    "config_fingerprint",
                    "scenario_fingerprint",
                }
            ),
            path,
        )
        level_value = row["level_id"]
        if level_value is not None:
            level_value = _require_text(level_value, f"{path}.level_id")
        templates.append(
            ArmTemplate(
                arm_id=_require_text(row["arm_id"], f"{path}.arm_id"),
                role=_require_text(row["role"], f"{path}.role"),
                level_id=level_value,
                factor_value=_require_text(
                    row["factor_value"], f"{path}.factor_value"
                ),
                config_fingerprint=_require_text(
                    row["config_fingerprint"], f"{path}.config_fingerprint"
                ),
                scenario_fingerprint=_require_text(
                    row["scenario_fingerprint"], f"{path}.scenario_fingerprint"
                ),
            )
        )
    roster_value = top["roster"]
    if type(roster_value) is not list:
        raise _fail("invalid_roster", "$.roster")
    roster: list[RosterRow] = []
    for index, item in enumerate(roster_value):
        path = f"$.roster[{index}]"
        row = _require_mapping(item, path)
        _require_exact_keys(
            row,
            frozenset(
                {
                    "arm_id",
                    "role",
                    "level_id",
                    "seed",
                    "run_id",
                    "config_fingerprint",
                    "exclusion",
                }
            ),
            path,
        )
        level_value = row["level_id"]
        if level_value is not None:
            level_value = _require_text(level_value, f"{path}.level_id")
        exclusion_value = row["exclusion"]
        exclusion: RosterExclusion | None = None
        if exclusion_value is not None:
            exclusion_document = _require_mapping(
                exclusion_value, f"{path}.exclusion"
            )
            _require_exact_keys(
                exclusion_document,
                frozenset(
                    {"arm_id", "seed", "reason_code", "reason_detail"}
                ),
                f"{path}.exclusion",
            )
            exclusion = RosterExclusion(
                arm_id=_require_text(
                    exclusion_document["arm_id"],
                    f"{path}.exclusion.arm_id",
                ),
                seed=_require_seed(
                    exclusion_document["seed"], f"{path}.exclusion.seed"
                ),
                reason_code=_require_text(
                    exclusion_document["reason_code"],
                    f"{path}.exclusion.reason_code",
                ),
                reason_detail=_require_reason_detail(
                    exclusion_document["reason_detail"],
                    f"{path}.exclusion.reason_detail",
                ),
            )
        roster.append(
            RosterRow(
                arm_id=_require_text(row["arm_id"], f"{path}.arm_id"),
                role=_require_text(row["role"], f"{path}.role"),
                level_id=level_value,
                seed=_require_seed(row["seed"], f"{path}.seed"),
                run_id=_require_text(row["run_id"], f"{path}.run_id"),
                config_fingerprint=_require_text(
                    row["config_fingerprint"], f"{path}.config_fingerprint"
                ),
                exclusion=exclusion,
            )
        )
    manifest = FrozenStudy(
        schema=STATISTICAL_MANIFEST_SCHEMA,
        study_digest=_require_text(top["study_digest"], "$.study_digest"),
        spec=spec,
        descriptor=descriptor,
        provenance=provenance,
        scenario_fingerprint=scenario_fp,
        arm_templates=tuple(templates),
        roster=tuple(roster),
    )
    _validate_manifest(manifest)
    return manifest


def _validate_manifest(manifest: FrozenStudy) -> None:
    if len(manifest.roster) != len(manifest.arm_templates) * len(
        manifest.spec.seeds
    ):
        raise _fail("roster_size_mismatch", "$.roster")
    expected_arms = [_CONTROL_ARM] + [
        _arm_id_for(level) for level in manifest.spec.levels
    ]
    if [template.arm_id for template in manifest.arm_templates] != expected_arms:
        raise _fail("arm_template_order_mismatch", "$.arm_templates")
    expected_rows = [
        (arm_id, seed)
        for arm_id in expected_arms
        for seed in manifest.spec.seeds
    ]
    if [(row.arm_id, row.seed) for row in manifest.roster] != expected_rows:
        raise _fail("roster_order_mismatch", "$.roster")
    exclusions = {
        (row.arm_id, row.seed): row for row in manifest.spec.exclusions
    }
    for row in manifest.roster:
        expected = exclusions.get((row.arm_id, row.seed))
        if (row.exclusion is None) != (expected is None):
            raise _fail("roster_exclusion_mismatch", "$.roster")
        if expected is not None and row.exclusion != expected:
            raise _fail("roster_exclusion_mismatch", "$.roster")
        if row.run_id != _run_id(manifest.study_digest, row.arm_id, row.seed):
            raise _fail("roster_run_id_mismatch", "$.roster")
    document = _digest_document(
        spec=manifest.spec,
        descriptor=manifest.descriptor,
        provenance=manifest.provenance,
        scenario_fp=manifest.scenario_fingerprint,
        templates=manifest.arm_templates,
        roster_identity=tuple(
            (row.arm_id, row.seed, row.config_fingerprint)
            for row in manifest.roster
        ),
    )
    if _study_digest(document) != manifest.study_digest:
        raise _fail("study_digest_mismatch", "$.study_digest")


def decode_frozen_study(payload: bytes | str) -> FrozenStudy:
    """Strict retained read; never invokes a live preset or runner."""

    document = _decode_json(payload, maximum=MAX_STATISTICAL_MANIFEST_BYTES)
    return _decode_manifest_document(document)


def load_frozen_study(path: object) -> FrozenStudy:
    """Load and validate a manifest from a local research directory."""

    from pathlib import Path

    if not isinstance(path, (str, Path)):
        raise TypeError("path must be str or Path")
    file_path = Path(path)
    if file_path.is_symlink():
        raise _fail("manifest_symlink_forbidden", "$")
    try:
        payload = file_path.read_bytes()
    except OSError as exc:
        raise _fail("manifest_unreadable", "$") from exc
    if len(payload) > MAX_STATISTICAL_MANIFEST_BYTES:
        raise _fail("manifest_too_large", "$")
    return decode_frozen_study(payload)

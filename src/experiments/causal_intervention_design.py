"""Frozen study design for matched V4-65 causal interventions.

The design layer is registry-independent: callers pass one resolved preset
descriptor plus a zero-seed fixture configuration. It validates the closed
spec, computes one ensemble digest, derives domain-separated parent and child
identities, and emits the retained manifest. It never constructs a runner.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from experiments.causal_intervention_design_helpers import (
    CausalDesignError,
    require_exact_keys,
    require_seed,
    require_text,
)
from experiments.statistical_design import (
    EndpointSpec,
    ExecutionProvenance,
    canonical_json_bytes,
)
from simulation.causal_interventions import (
    InterventionKind,
    InterventionPayload,
    canonical_payload_document,
    payload_fingerprint,
    validate_payload,
)
from simulation.runner_models import RunnerStopPolicy, SimulationRunnerConfig
from simulation.runner_serialization import (
    runner_config_fingerprint,
    scenario_fingerprint,
)

__all__ = [
    "CAUSAL_ENSEMBLE_SCHEMA",
    "CAUSAL_SPEC_SCHEMA",
    "MAX_CAUSAL_SPEC_BYTES",
    "CausalArmTemplate",
    "CausalInterventionArm",
    "CausalInterventionManifest",
    "CausalRosterRow",
    "CausalStudyDescriptor",
    "CausalStudySpec",
    "PreparedCausalStudy",
    "ResolvedCausalDesign",
    "decode_causal_manifest",
    "decode_causal_spec",
    "freeze_causal_study",
    "manifest_to_document",
    "spec_to_document",
    "stochastic_identity_for",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.causal_intervention_design"
)

CAUSAL_SPEC_SCHEMA: Final[str] = "causal-intervention-spec-v1"
CAUSAL_ENSEMBLE_SCHEMA: Final[str] = "causal-intervention-ensemble-v1"
CAUSAL_DIGEST_SCHEMA: Final[str] = "causal-intervention-digest-v1"
MAX_CAUSAL_SPEC_BYTES: Final[int] = 256 * 1024
MAX_CAUSAL_MANIFEST_BYTES: Final[int] = 2 * 1024 * 1024

MAX_SEEDS: Final[int] = 64
MAX_TREATMENTS: Final[int] = 8
MAX_TICK: Final[int] = 512
MAX_SEED: Final[int] = (2**32) - 1
LABEL_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_ALIAS_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


def stochastic_identity_for(preset_id: str, revision: str, seed: int) -> str:
    """Preset- and seed-derived identity, independent of study/arm/run IDs."""
    digest = hashlib.sha256(
        canonical_json_bytes([preset_id, revision, seed])
    ).hexdigest()
    return f"causal-{digest[:32]}"


@dataclass(frozen=True, slots=True)
class CausalInterventionArm:
    """One named arm with an optional closed treatment payload."""

    arm_id: str
    label_code: str
    payload: InterventionPayload | None

    def __post_init__(self) -> None:
        require_text(self.arm_id, "$.arms.arm_id")
        if LABEL_PATTERN.fullmatch(self.label_code) is None:
            raise CausalDesignError("invalid_label", "$.arms.label_code")
        if self.payload is not None:
            validate_payload(self.payload)

    @property
    def is_control(self) -> bool:
        return self.payload is None or self.payload.kind is InterventionKind.CONTROL

    def to_document(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "label_code": self.label_code,
            "payload": (
                None
                if self.payload is None
                else canonical_payload_document(self.payload)
            ),
        }


@dataclass(frozen=True, slots=True)
class CausalStudySpec:
    """Researcher-authored V4-65 study request decoded from strict JSON."""

    schema: str
    preset_id: str
    seeds: tuple[int, ...]
    arms: tuple[CausalInterventionArm, ...]

    def __post_init__(self) -> None:
        if self.schema != CAUSAL_SPEC_SCHEMA:
            raise CausalDesignError("unsupported_schema", "$.schema")
        require_text(self.preset_id, "$.preset_id")
        if isinstance(self.seeds, (str, bytes, set, frozenset)) or not isinstance(
            self.seeds, Sequence
        ):
            raise CausalDesignError("invalid_seeds", "$.seeds")
        seeds = tuple(require_seed(value, "$.seeds") for value in self.seeds)
        if not 1 <= len(seeds) <= MAX_SEEDS:
            raise CausalDesignError("invalid_seed_count", "$.seeds")
        if len(set(seeds)) != len(seeds):
            raise CausalDesignError("duplicate_seed", "$.seeds")
        object.__setattr__(self, "seeds", tuple(sorted(seeds)))
        if isinstance(self.arms, (str, bytes, set, frozenset)) or not isinstance(
            self.arms, Sequence
        ):
            raise CausalDesignError("invalid_arms", "$.arms")
        arms = tuple(self.arms)
        if not 1 <= len(arms) <= MAX_TREATMENTS + 1:
            raise CausalDesignError("invalid_arm_count", "$.arms")
        arm_ids = [arm.arm_id for arm in arms]
        labels = [arm.label_code for arm in arms]
        if len(set(arm_ids)) != len(arm_ids):
            raise CausalDesignError("duplicate_arm_id", "$.arms")
        if len(set(labels)) != len(labels):
            raise CausalDesignError("duplicate_label", "$.arms")
        controls = [arm for arm in arms if arm.is_control]
        if len(controls) != 1:
            raise CausalDesignError("control_arm_count", "$.arms")
        treatments = [arm for arm in arms if not arm.is_control]
        if len(treatments) > MAX_TREATMENTS:
            raise CausalDesignError("too_many_treatments", "$.arms")
        fingerprints: set[str] = set()
        for arm in arms:
            generated = (
                "control"
                if arm.payload is None
                else payload_fingerprint(arm.payload)
            )
            if generated in fingerprints:
                raise CausalDesignError("duplicate_payload", "$.arms")
            fingerprints.add(generated)
        object.__setattr__(self, "arms", arms)

    def to_document(self) -> dict[str, object]:
        return spec_to_document(self)


def spec_to_document(spec: CausalStudySpec) -> dict[str, object]:
    return {
        "schema": spec.schema,
        "preset_id": spec.preset_id,
        "seeds": list(spec.seeds),
        "arms": [arm.to_document() for arm in spec.arms],
    }


def _reject_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise CausalDesignError("duplicate_key", f"$.{key}")
        result[key] = value
    return result


def decode_causal_spec(payload: bytes | str | Mapping[str, object]) -> CausalStudySpec:
    """Strict ``causal-intervention-spec-v1`` decode."""
    if isinstance(payload, Mapping):
        document: object = dict(payload)
    else:
        if isinstance(payload, bytes):
            if len(payload) > MAX_CAUSAL_SPEC_BYTES:
                raise CausalDesignError("input_too_large", "$")
        elif isinstance(payload, str):
            if len(payload.encode("utf-8")) > MAX_CAUSAL_SPEC_BYTES:
                raise CausalDesignError("input_too_large", "$")
        else:
            raise TypeError("payload must be bytes, str, or mapping")
        try:
            document = json.loads(
                payload if isinstance(payload, str) else payload.decode("utf-8"),
                object_pairs_hook=_reject_duplicate_pairs,
            )
        except CausalDesignError:
            raise
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise CausalDesignError("invalid_json", "$") from exc
    top = document
    if type(top) is not dict:
        raise CausalDesignError("invalid_type", "$")
    require_exact_keys(
        top, frozenset({"schema", "preset_id", "seeds", "arms"}), "$"
    )
    if top["schema"] != CAUSAL_SPEC_SCHEMA:
        raise CausalDesignError("unsupported_schema", "$.schema")
    seeds_value = top["seeds"]
    if type(seeds_value) is not list:
        raise CausalDesignError("invalid_seeds", "$.seeds")
    arms_value = top["arms"]
    if type(arms_value) is not list:
        raise CausalDesignError("invalid_arms", "$.arms")
    arms: list[CausalInterventionArm] = []
    for index, raw in enumerate(arms_value):
        path = f"$.arms[{index}]"
        if type(raw) is not dict:
            raise CausalDesignError("invalid_arm", path)
        require_exact_keys(
            raw, frozenset({"arm_id", "label_code", "payload"}), path
        )
        payload_value = raw["payload"]
        if payload_value is None:
            payload_obj = None
        elif type(payload_value) is dict:
            payload_obj = _payload_from_document(payload_value, f"{path}.payload")
        else:
            raise CausalDesignError("invalid_payload", f"{path}.payload")
        arms.append(
            CausalInterventionArm(
                arm_id=require_text(raw["arm_id"], f"{path}.arm_id"),
                label_code=require_text(
                    raw["label_code"], f"{path}.label_code", maximum=64
                ),
                payload=payload_obj,
            )
        )
    return CausalStudySpec(
        schema=CAUSAL_SPEC_SCHEMA,
        preset_id=require_text(top["preset_id"], "$.preset_id"),
        seeds=tuple(
            require_seed(value, f"$.seeds[{index}]")
            for index, value in enumerate(seeds_value)
        ),
        arms=tuple(arms),
    )


_PAYLOAD_KEYS: Final[frozenset[str]] = frozenset(
    {
        "kind",
        "repository_id",
        "agent_id",
        "origin_id",
        "destination_id",
        "artifact_id",
        "expected_marks_sha256",
        "replacement_marks",
        "asset_id",
        "operation",
        "mode",
    }
)


def _payload_from_document(
    document: Mapping[str, object], path: str
) -> InterventionPayload:
    keys = frozenset(document.keys())
    if not keys <= _PAYLOAD_KEYS or "kind" not in keys:
        raise CausalDesignError("unknown_or_missing_keys", path)
    kind_value = document["kind"]
    if type(kind_value) is not str:
        raise CausalDesignError("invalid_payload", f"{path}.kind")
    try:
        kind = InterventionKind(kind_value)
    except ValueError as exc:
        raise CausalDesignError("invalid_payload", f"{path}.kind") from exc
    replacement = document.get("replacement_marks", ())
    if isinstance(replacement, list):
        replacement_values = tuple(replacement)
    elif replacement == ():
        replacement_values = ()
    else:
        raise CausalDesignError("invalid_payload", f"{path}.replacement_marks")
    payload = InterventionPayload(
        kind=kind,
        repository_id=_optional_text(document.get("repository_id"), path),
        agent_id=_optional_text(document.get("agent_id"), path),
        origin_id=_optional_text(document.get("origin_id"), path),
        destination_id=_optional_text(document.get("destination_id"), path),
        artifact_id=_optional_text(document.get("artifact_id"), path),
        expected_marks_sha256=_optional_text(
            document.get("expected_marks_sha256"), path
        ),
        replacement_marks=replacement_values,
        asset_id=_optional_text(document.get("asset_id"), path),
        operation=_optional_text(document.get("operation"), path),
        mode=_optional_text(document.get("mode"), path),
    )
    _validate_alias_shape(payload)
    return payload


def _optional_text(value: object, path: str) -> str | None:
    if value is None:
        return None
    return require_text(value, path)


def _validate_alias_shape(payload: InterventionPayload) -> None:
    for name in (
        "repository_id",
        "agent_id",
        "origin_id",
        "destination_id",
        "artifact_id",
        "asset_id",
    ):
        value = getattr(payload, name)
        if value is not None and _ALIAS_PATTERN.fullmatch(value) is None:
            raise CausalDesignError("invalid_alias", f"$.{name}")


@dataclass(frozen=True, slots=True)
class CausalStudyDescriptor:
    """Trusted preset identity, fixed ticks, endpoint and alias policy."""

    preset_id: str
    preset_revision: str
    fixture_id: str
    fork_tick: int
    horizon: int
    endpoint: EndpointSpec
    allowed_kinds: tuple[InterventionKind, ...]
    aliases: tuple[str, ...]

    def __post_init__(self) -> None:
        require_text(self.preset_id, "$.descriptor.preset_id")
        require_text(self.preset_revision, "$.descriptor.preset_revision")
        require_text(self.fixture_id, "$.descriptor.fixture_id")
        for name, value in (
            ("fork_tick", self.fork_tick),
            ("horizon", self.horizon),
        ):
            if isinstance(value, bool) or type(value) is not int:
                raise CausalDesignError("invalid_tick", f"$.descriptor.{name}")
            if value < 0 or value > MAX_TICK:
                raise CausalDesignError("invalid_tick", f"$.descriptor.{name}")
        if not 0 < self.fork_tick < self.horizon:
            raise CausalDesignError("invalid_tick_order", "$.descriptor")
        if type(self.endpoint) is not EndpointSpec:
            raise CausalDesignError("invalid_endpoint", "$.descriptor.endpoint")
        kinds = tuple(self.allowed_kinds)
        if not kinds or len(set(kinds)) != len(kinds):
            raise CausalDesignError("invalid_kinds", "$.descriptor.allowed_kinds")
        if InterventionKind.CONTROL in kinds:
            raise CausalDesignError("control_as_treatment", "$.descriptor")
        object.__setattr__(self, "allowed_kinds", kinds)
        aliases = tuple(self.aliases)
        if len(set(aliases)) != len(aliases):
            raise CausalDesignError("duplicate_alias", "$.descriptor.aliases")
        for alias in aliases:
            if _ALIAS_PATTERN.fullmatch(alias) is None:
                raise CausalDesignError("invalid_alias", "$.descriptor.aliases")
        object.__setattr__(self, "aliases", aliases)

    def to_document(self) -> dict[str, object]:
        return {
            "preset_id": self.preset_id,
            "preset_revision": self.preset_revision,
            "fixture_id": self.fixture_id,
            "fork_tick": self.fork_tick,
            "horizon": self.horizon,
            "endpoint": self.endpoint.to_document(),
            "allowed_kinds": [kind.value for kind in self.allowed_kinds],
            "aliases": list(self.aliases),
        }


@dataclass(frozen=True, slots=True)
class ResolvedCausalDesign:
    """Trusted fixture config plus the descriptor it was resolved from."""

    descriptor: CausalStudyDescriptor
    fixture_config: SimulationRunnerConfig
    endpoint_method: str

    def __post_init__(self) -> None:
        if type(self.descriptor) is not CausalStudyDescriptor:
            raise TypeError("descriptor must be CausalStudyDescriptor")
        if type(self.fixture_config) is not SimulationRunnerConfig:
            raise TypeError("fixture_config must be SimulationRunnerConfig")
        require_text(self.endpoint_method, "$.endpoint_method")


@dataclass(frozen=True, slots=True)
class CausalArmTemplate:
    arm_id: str
    role: str
    label_code: str
    payload_fingerprint: str
    payload_document: Mapping[str, object] | None

    def to_document(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "role": self.role,
            "label_code": self.label_code,
            "payload_fingerprint": self.payload_fingerprint,
            "payload_document": (
                None
                if self.payload_document is None
                else dict(self.payload_document)
            ),
        }


@dataclass(frozen=True, slots=True)
class CausalRosterRow:
    assignment_id: str
    arm_id: str
    role: str
    seed: int
    stochastic_identity: str
    parent_run_id: str
    child_run_id: str
    config_fingerprint: str

    def to_document(self) -> dict[str, object]:
        return {
            "assignment_id": self.assignment_id,
            "arm_id": self.arm_id,
            "role": self.role,
            "seed": self.seed,
            "stochastic_identity": self.stochastic_identity,
            "parent_run_id": self.parent_run_id,
            "child_run_id": self.child_run_id,
            "config_fingerprint": self.config_fingerprint,
        }


@dataclass(frozen=True, slots=True)
class CausalInterventionManifest:
    schema: str
    ensemble_digest: str
    spec: CausalStudySpec
    descriptor: CausalStudyDescriptor
    provenance: ExecutionProvenance
    fixture_fingerprint: str
    scenario_fingerprint: str
    endpoint_method: str
    arm_templates: tuple[CausalArmTemplate, ...]
    roster: tuple[CausalRosterRow, ...]

    def to_document(self) -> dict[str, object]:
        return manifest_to_document(self)


@dataclass(frozen=True, slots=True)
class PreparedCausalStudy:
    manifest: CausalInterventionManifest


def _digest_document(
    *,
    spec: CausalStudySpec,
    descriptor: CausalStudyDescriptor,
    provenance: ExecutionProvenance,
    fixture_fingerprint: str,
    scenario_fp: str,
    endpoint_method: str,
    arms: tuple[CausalArmTemplate, ...],
) -> dict[str, object]:
    return {
        "schema": CAUSAL_DIGEST_SCHEMA,
        "spec": spec_to_document(spec),
        "descriptor": descriptor.to_document(),
        "provenance": provenance.to_document(),
        "fixture_fingerprint": fixture_fingerprint,
        "scenario_fingerprint": scenario_fp,
        "endpoint_method": endpoint_method,
        "arm_templates": [arm.to_document() for arm in arms],
    }


def _digest(document: Mapping[str, object]) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


def _derived_id(domain: str, ensemble_digest: str, *parts: object) -> str:
    payload = canonical_json_bytes([domain, ensemble_digest, *parts])
    return f"{domain}-{hashlib.sha256(payload).hexdigest()[:48]}"


def _validate_fixture(
    config: SimulationRunnerConfig, descriptor: CausalStudyDescriptor
) -> None:
    if config.seed != 0:
        raise CausalDesignError("template_seed_not_zero", "$.fixture")
    stop = config.stop_policy
    if type(stop) is not RunnerStopPolicy:
        raise CausalDesignError("invalid_stop_policy", "$.fixture")
    if stop.max_ticks != descriptor.horizon:
        raise CausalDesignError("horizon_mismatch", "$.fixture")
    if stop.stop_on_all_agents_terminal:
        raise CausalDesignError("runtime_terminal_stop_not_disabled", "$.fixture")
    if stop.allow_injected_stop:
        raise CausalDesignError("injected_stop_not_disabled", "$.fixture")
    if config.provider.recording_policy.value != "deterministic_fake":
        raise CausalDesignError("provider_not_deterministic_fake", "$.fixture")
    if config.provider.adapter_kind.value != "disabled":
        raise CausalDesignError("provider_adapter_not_disabled", "$.fixture")
    if config.persistence.durable:
        raise CausalDesignError("durable_persistence_forbidden", "$.fixture")
    if config.generational_run is not None:
        raise CausalDesignError("generational_recipe_forbidden", "$.fixture")
    if config.event_driven_cognition is not None:
        raise CausalDesignError("scheduler_forbidden", "$.fixture")
    if config.hierarchical_scheduler is not None:
        raise CausalDesignError("scheduler_forbidden", "$.fixture")
    if config.routine_policy is not None:
        raise CausalDesignError("routine_policy_forbidden", "$.fixture")
    if config.model_routing is not None:
        raise CausalDesignError("model_routing_forbidden", "$.fixture")


def _validate_spec_against_descriptor(
    spec: CausalStudySpec,
    descriptor: CausalStudyDescriptor,
    config: SimulationRunnerConfig,
) -> tuple[CausalArmTemplate, ...]:
    if spec.preset_id != descriptor.preset_id:
        raise CausalDesignError("preset_id_mismatch", "$.preset_id")
    _validate_fixture(config, descriptor)
    allowed = set(descriptor.allowed_kinds)
    aliases = set(descriptor.aliases)
    templates: list[CausalArmTemplate] = []
    for arm in spec.arms:
        payload = arm.payload
        if payload is None or payload.kind is InterventionKind.CONTROL:
            templates.append(
                CausalArmTemplate(
                    arm_id=arm.arm_id,
                    role="control",
                    label_code=arm.label_code,
                    payload_fingerprint="control",
                    payload_document=None,
                )
            )
            continue
        if payload.kind not in allowed:
            raise CausalDesignError("unsupported_treatment", "$.arms")
        for name in (
            "repository_id",
            "agent_id",
            "origin_id",
            "destination_id",
            "artifact_id",
            "asset_id",
        ):
            value = getattr(payload, name)
            if value is not None and value not in aliases:
                raise CausalDesignError("unregistered_alias", f"$.arms.{name}")
        templates.append(
            CausalArmTemplate(
                arm_id=arm.arm_id,
                role="treatment",
                label_code=arm.label_code,
                payload_fingerprint=payload_fingerprint(payload),
                payload_document=canonical_payload_document(payload),
            )
        )
    return tuple(templates)


def freeze_causal_study(
    spec: CausalStudySpec,
    provenance: ExecutionProvenance,
    resolved: ResolvedCausalDesign,
) -> PreparedCausalStudy:
    """Validate, digest, and materialize one matched V4-65 roster."""
    if type(spec) is not CausalStudySpec:
        raise TypeError("spec must be CausalStudySpec")
    if type(provenance) is not ExecutionProvenance:
        raise TypeError("provenance must be ExecutionProvenance")
    if type(resolved) is not ResolvedCausalDesign:
        raise TypeError("resolved must be ResolvedCausalDesign")
    descriptor = resolved.descriptor
    fixtures = _validate_spec_against_descriptor(
        spec, descriptor, resolved.fixture_config
    )
    fixture_fp = runner_config_fingerprint(resolved.fixture_config)
    scenario_fp = scenario_fingerprint(resolved.fixture_config)
    digest_document = _digest_document(
        spec=spec,
        descriptor=descriptor,
        provenance=provenance,
        fixture_fingerprint=fixture_fp,
        scenario_fp=scenario_fp,
        endpoint_method=resolved.endpoint_method,
        arms=fixtures,
    )
    ensemble_digest = _digest(digest_document)
    roster: list[CausalRosterRow] = []
    for seed in spec.seeds:
        parent_id = _derived_id("parent", ensemble_digest, seed)
        identity = stochastic_identity_for(
            descriptor.preset_id, descriptor.preset_revision, seed
        )
        for arm in spec.arms:
            child_id = _derived_id("child", ensemble_digest, seed, arm.arm_id)
            assignment_id = _derived_id(
                "assignment", ensemble_digest, seed, arm.arm_id
            )
            roster.append(
                CausalRosterRow(
                    assignment_id=assignment_id,
                    arm_id=arm.arm_id,
                    role="control" if arm.is_control else "treatment",
                    seed=seed,
                    stochastic_identity=identity,
                    parent_run_id=parent_id,
                    child_run_id=child_id,
                    config_fingerprint=fixture_fp,
                )
            )
    manifest = CausalInterventionManifest(
        schema=CAUSAL_ENSEMBLE_SCHEMA,
        ensemble_digest=ensemble_digest,
        spec=spec,
        descriptor=descriptor,
        provenance=provenance,
        fixture_fingerprint=fixture_fp,
        scenario_fingerprint=scenario_fp,
        endpoint_method=resolved.endpoint_method,
        arm_templates=fixtures,
        roster=tuple(roster),
    )
    _LOG.info(
        "causal_study_frozen preset_id=%s ensemble_digest_prefix=%s seed_count=%s "
        "arm_count=%s assignment_count=%s",
        descriptor.preset_id,
        ensemble_digest[:12],
        len(spec.seeds),
        len(spec.arms),
        len(roster),
    )
    return PreparedCausalStudy(manifest=manifest)


def manifest_to_document(
    manifest: CausalInterventionManifest,
) -> dict[str, object]:
    if type(manifest) is not CausalInterventionManifest:
        raise TypeError("manifest must be CausalInterventionManifest")
    return {
        "schema": manifest.schema,
        "ensemble_digest": manifest.ensemble_digest,
        "spec": spec_to_document(manifest.spec),
        "descriptor": manifest.descriptor.to_document(),
        "provenance": manifest.provenance.to_document(),
        "fixture_fingerprint": manifest.fixture_fingerprint,
        "scenario_fingerprint": manifest.scenario_fingerprint,
        "endpoint_method": manifest.endpoint_method,
        "arm_templates": [arm.to_document() for arm in manifest.arm_templates],
        "roster": [row.to_document() for row in manifest.roster],
    }


def _arm_from_document(value: object, path: str) -> CausalInterventionArm:
    if type(value) is not dict:
        raise CausalDesignError("invalid_arm", path)
    require_exact_keys(value, frozenset({"arm_id", "label_code", "payload"}), path)
    payload_value = value["payload"]
    payload_obj: InterventionPayload | None
    if payload_value is None:
        payload_obj = None
    elif type(payload_value) is dict:
        payload_obj = _payload_from_document(payload_value, f"{path}.payload")
    else:
        raise CausalDesignError("invalid_payload", f"{path}.payload")
    return CausalInterventionArm(
        arm_id=require_text(value["arm_id"], f"{path}.arm_id"),
        label_code=require_text(value["label_code"], f"{path}.label_code", maximum=64),
        payload=payload_obj,
    )


def _descriptor_from_document(value: object) -> CausalStudyDescriptor:
    if type(value) is not dict:
        raise CausalDesignError("invalid_descriptor", "$.descriptor")
    require_exact_keys(
        value,
        frozenset(
            {
                "preset_id",
                "preset_revision",
                "fixture_id",
                "fork_tick",
                "horizon",
                "endpoint",
                "allowed_kinds",
                "aliases",
            }
        ),
        "$.descriptor",
    )
    endpoint = value["endpoint"]
    if type(endpoint) is not dict:
        raise CausalDesignError("invalid_endpoint", "$.descriptor.endpoint")
    require_exact_keys(
        endpoint,
        frozenset(
            {
                "endpoint_id",
                "unit",
                "revision",
                "effect_direction",
                "effect_size",
            }
        ),
        "$.descriptor.endpoint",
    )
    kinds_value = value["allowed_kinds"]
    if type(kinds_value) is not list:
        raise CausalDesignError("invalid_kinds", "$.descriptor.allowed_kinds")
    aliases_value = value["aliases"]
    if type(aliases_value) is not list:
        raise CausalDesignError("invalid_aliases", "$.descriptor.aliases")
    return CausalStudyDescriptor(
        preset_id=require_text(value["preset_id"], "$.descriptor.preset_id"),
        preset_revision=require_text(
            value["preset_revision"], "$.descriptor.preset_revision"
        ),
        fixture_id=require_text(value["fixture_id"], "$.descriptor.fixture_id"),
        fork_tick=value["fork_tick"],
        horizon=value["horizon"],
        endpoint=EndpointSpec(
            endpoint_id=require_text(
                endpoint["endpoint_id"], "$.descriptor.endpoint.endpoint_id"
            ),
            unit=require_text(
                endpoint["unit"], "$.descriptor.endpoint.unit", maximum=64
            ),
            revision=require_text(
                endpoint["revision"], "$.descriptor.endpoint.revision"
            ),
            effect_direction=require_text(
                endpoint["effect_direction"],
                "$.descriptor.endpoint.effect_direction",
            ),
            effect_size=require_text(
                endpoint["effect_size"], "$.descriptor.endpoint.effect_size"
            ),
        ),
        allowed_kinds=tuple(
            InterventionKind(require_text(item, "$.descriptor.allowed_kinds"))
            for item in kinds_value
        ),
        aliases=tuple(
            require_text(item, "$.descriptor.aliases") for item in aliases_value
        ),
    )


def decode_causal_manifest(
    payload: bytes | str | Mapping[str, object],
) -> CausalInterventionManifest:
    """Strict retained read; never invokes a live preset or runner."""
    if isinstance(payload, Mapping):
        document: object = dict(payload)
    else:
        if isinstance(payload, bytes):
            if len(payload) > MAX_CAUSAL_MANIFEST_BYTES:
                raise CausalDesignError("input_too_large", "$")
            text = payload.decode("utf-8")
        else:
            text = payload
        try:
            document = json.loads(text, object_pairs_hook=_reject_duplicate_pairs)
        except (json.JSONDecodeError, ValueError) as exc:
            raise CausalDesignError("invalid_json", "$") from exc
    top = document
    if type(top) is not dict:
        raise CausalDesignError("invalid_type", "$")
    require_exact_keys(
        top,
        frozenset(
            {
                "schema",
                "ensemble_digest",
                "spec",
                "descriptor",
                "provenance",
                "fixture_fingerprint",
                "scenario_fingerprint",
                "endpoint_method",
                "arm_templates",
                "roster",
            }
        ),
        "$",
    )
    if top["schema"] != CAUSAL_ENSEMBLE_SCHEMA:
        raise CausalDesignError("unsupported_schema", "$.schema")
    spec_document = top["spec"]
    if type(spec_document) is not dict:
        raise CausalDesignError("invalid_spec", "$.spec")
    spec = decode_causal_spec(spec_document)
    descriptor = _descriptor_from_document(top["descriptor"])
    provenance = ExecutionProvenance(
        package_version=require_text(
            top["provenance"]["package_version"], "$.provenance.package_version"
        ),
        code_revision=require_text(
            top["provenance"]["code_revision"], "$.provenance.code_revision"
        ),
        python_version=require_text(
            top["provenance"]["python_version"], "$.provenance.python_version"
        ),
        numpy_version=require_text(
            top["provenance"]["numpy_version"], "$.provenance.numpy_version"
        ),
        scipy_version=require_text(
            top["provenance"]["scipy_version"], "$.provenance.scipy_version"
        ),
    )
    templates_value = top["arm_templates"]
    if type(templates_value) is not list:
        raise CausalDesignError("invalid_arm_templates", "$.arm_templates")
    templates: list[CausalArmTemplate] = []
    for index, raw in enumerate(templates_value):
        path = f"$.arm_templates[{index}]"
        if type(raw) is not dict:
            raise CausalDesignError("invalid_arm_template", path)
        require_exact_keys(
            raw,
            frozenset(
                {
                    "arm_id",
                    "role",
                    "label_code",
                    "payload_fingerprint",
                    "payload_document",
                }
            ),
            path,
        )
        payload_document = raw["payload_document"]
        if payload_document is not None and type(payload_document) is not dict:
            raise CausalDesignError("invalid_payload", f"{path}.payload_document")
        templates.append(
            CausalArmTemplate(
                arm_id=require_text(raw["arm_id"], f"{path}.arm_id"),
                role=require_text(raw["role"], f"{path}.role"),
                label_code=require_text(
                    raw["label_code"], f"{path}.label_code", maximum=64
                ),
                payload_fingerprint=require_text(
                    raw["payload_fingerprint"], f"{path}.payload_fingerprint"
                ),
                payload_document=payload_document,
            )
        )
    roster_value = top["roster"]
    if type(roster_value) is not list:
        raise CausalDesignError("invalid_roster", "$.roster")
    roster: list[CausalRosterRow] = []
    for index, raw in enumerate(roster_value):
        path = f"$.roster[{index}]"
        if type(raw) is not dict:
            raise CausalDesignError("invalid_roster_row", path)
        require_exact_keys(
            raw,
            frozenset(
                {
                    "assignment_id",
                    "arm_id",
                    "role",
                    "seed",
                    "stochastic_identity",
                    "parent_run_id",
                    "child_run_id",
                    "config_fingerprint",
                }
            ),
            path,
        )
        roster.append(
            CausalRosterRow(
                assignment_id=require_text(
                    raw["assignment_id"], f"{path}.assignment_id"
                ),
                arm_id=require_text(raw["arm_id"], f"{path}.arm_id"),
                role=require_text(raw["role"], f"{path}.role"),
                seed=require_seed(raw["seed"], f"{path}.seed"),
                stochastic_identity=require_text(
                    raw["stochastic_identity"], f"{path}.stochastic_identity"
                ),
                parent_run_id=require_text(
                    raw["parent_run_id"], f"{path}.parent_run_id"
                ),
                child_run_id=require_text(
                    raw["child_run_id"], f"{path}.child_run_id"
                ),
                config_fingerprint=require_text(
                    raw["config_fingerprint"], f"{path}.config_fingerprint"
                ),
            )
        )
    manifest = CausalInterventionManifest(
        schema=CAUSAL_ENSEMBLE_SCHEMA,
        ensemble_digest=require_text(top["ensemble_digest"], "$.ensemble_digest"),
        spec=spec,
        descriptor=descriptor,
        provenance=provenance,
        fixture_fingerprint=require_text(
            top["fixture_fingerprint"], "$.fixture_fingerprint"
        ),
        scenario_fingerprint=require_text(
            top["scenario_fingerprint"], "$.scenario_fingerprint"
        ),
        endpoint_method=require_text(top["endpoint_method"], "$.endpoint_method"),
        arm_templates=tuple(templates),
        roster=tuple(roster),
    )
    _validate_manifest(manifest)
    return manifest


def _validate_manifest(manifest: CausalInterventionManifest) -> None:
    spec = manifest.spec
    if [arm.arm_id for arm in spec.arms] != [
        arm.arm_id for arm in manifest.arm_templates
    ]:
        raise CausalDesignError("arm_template_mismatch", "$.arm_templates")
    expected = [
        (seed, arm.arm_id)
        for seed in spec.seeds
        for arm in spec.arms
    ]
    if [(row.seed, row.arm_id) for row in manifest.roster] != expected:
        raise CausalDesignError("roster_order_mismatch", "$.roster")
    for row in manifest.roster:
        if row.parent_run_id != _derived_id(
            "parent", manifest.ensemble_digest, row.seed
        ):
            raise CausalDesignError("roster_parent_mismatch", "$.roster")
        if row.child_run_id != _derived_id(
            "child", manifest.ensemble_digest, row.seed, row.arm_id
        ):
            raise CausalDesignError("roster_child_mismatch", "$.roster")
        if row.assignment_id != _derived_id(
            "assignment", manifest.ensemble_digest, row.seed, row.arm_id
        ):
            raise CausalDesignError("roster_assignment_mismatch", "$.roster")
        if row.stochastic_identity != stochastic_identity_for(
            manifest.descriptor.preset_id,
            manifest.descriptor.preset_revision,
            row.seed,
        ):
            raise CausalDesignError("roster_identity_mismatch", "$.roster")
    document = _digest_document(
        spec=manifest.spec,
        descriptor=manifest.descriptor,
        provenance=manifest.provenance,
        fixture_fingerprint=manifest.fixture_fingerprint,
        scenario_fp=manifest.scenario_fingerprint,
        endpoint_method=manifest.endpoint_method,
        arms=manifest.arm_templates,
    )
    if _digest(document) != manifest.ensemble_digest:
        raise CausalDesignError("ensemble_digest_mismatch", "$.ensemble_digest")

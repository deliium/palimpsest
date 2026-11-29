import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from simulation.cognitive_lod import CognitiveLodSpec
from simulation.compatibility import compatibility_entry
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V64,
    RUNNER_SCHEMA_VERSION_V65,
    RUNNER_SCHEMA_VERSION_V66,
    SUPPORTED_RUNNER_SCHEMA_VERSIONS,
    SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS,
    SimulationRunnerConfig,
)
from simulation.runner_serialization import (
    RunnerSerializationError,
    cognition_fingerprint,
    decode_runner_config,
    encode_runner_config,
    provider_fingerprint,
    runner_config_fingerprint,
    scenario_fingerprint,
)
from tests.unit.test_cognitive_lod_config import _spec, _v55_config
from tests.unit.test_simulation_runner_e2e import _config


def _routine(base: SimulationRunnerConfig) -> SimulationRunnerConfig:
    return replace(base, routine_policy=RoutinePolicySpec())


@pytest.mark.parametrize("policy_id", ["routine-policies.v2", "", "v1", 1, None])
def test_routine_policy_spec_is_fixed(policy_id: object) -> None:
    if isinstance(policy_id, str) or policy_id is None:
        with pytest.raises((TypeError, ValueError)):
            RoutinePolicySpec(policy_id=policy_id)  # type: ignore[arg-type]
    else:
        with pytest.raises(TypeError):
            RoutinePolicySpec(policy_id=policy_id)  # type: ignore[arg-type]
    assert RoutinePolicySpec().policy_id == "routine-policies.v1"


def test_wire_versions_are_separate_from_domain_bases() -> None:
    assert RUNNER_SCHEMA_VERSION_V66 == "runner-config-v66"
    assert RUNNER_SCHEMA_VERSION_V66 not in SUPPORTED_RUNNER_SCHEMA_VERSIONS
    assert RUNNER_SCHEMA_VERSION_V66 in SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS
    with pytest.raises(ValueError, match="wire_schema_version_requires_envelope"):
        replace(_v55_config(), schema_version=RUNNER_SCHEMA_VERSION_V66)
    entry = compatibility_entry("runner_config")
    assert RUNNER_SCHEMA_VERSION_V64 in entry.accepted_restore
    assert RUNNER_SCHEMA_VERSION_V65 in entry.accepted_restore
    assert RUNNER_SCHEMA_VERSION_V66 in entry.accepted_restore
    assert RUNNER_SCHEMA_VERSION_V66 in entry.bump_trigger


@pytest.mark.parametrize("factory", [_config, _v55_config])
def test_v66_wraps_supported_base_without_changing_base_bytes(
    factory: Callable[[], SimulationRunnerConfig],
) -> None:
    base = factory()
    base_bytes = encode_runner_config(base)
    config = _routine(base)
    assert config.schema_version == base.schema_version
    assert config.wire_schema_version == RUNNER_SCHEMA_VERSION_V66
    document = json.loads(encode_runner_config(config).decode("utf-8"))
    assert set(document) == {"schema_version", "base_config", "routine_policy"}
    assert document["schema_version"] == RUNNER_SCHEMA_VERSION_V66
    assert document["base_config"] == json.loads(base_bytes.decode("utf-8"))
    assert document["routine_policy"] == {"policy_id": "routine-policies.v1"}
    assert set(document["routine_policy"]) == {"policy_id"}
    decoded = decode_runner_config(encode_runner_config(config))
    assert encode_runner_config(decoded) == encode_runner_config(config)
    assert decoded.schema_version == base.schema_version
    assert decoded.stochastic_identity == base.stochastic_identity
    assert decoded.routine_policy == RoutinePolicySpec()
    assert decoded.cognitive_lod is None
    assert decoded.event_driven_cognition is None


@pytest.mark.parametrize("lod", [None, _spec()])
@pytest.mark.parametrize(
    "scheduler", [None, EventDrivenCognitionSpec(max_idle_ticks=8)]
)
def test_all_v66_sibling_combinations_round_trip(
    lod: CognitiveLodSpec | None,
    scheduler: EventDrivenCognitionSpec | None,
) -> None:
    base = _v55_config()
    config = replace(
        base,
        cognitive_lod=lod,
        event_driven_cognition=scheduler,
        routine_policy=RoutinePolicySpec(),
    )
    payload = encode_runner_config(config)
    document = json.loads(payload.decode("utf-8"))
    expected = {"schema_version", "base_config", "routine_policy"}
    if lod is not None:
        expected.add("cognitive_lod")
    if scheduler is not None:
        expected.add("event_driven_cognition")
    assert set(document) == expected
    assert document["schema_version"] == RUNNER_SCHEMA_VERSION_V66
    decoded = decode_runner_config(payload)
    assert decoded.cognitive_lod == lod
    assert decoded.event_driven_cognition == scheduler
    assert decoded.routine_policy == RoutinePolicySpec()
    assert encode_runner_config(decoded) == payload
    # Removing the routine spec restores the prior envelope selection verbatim.
    prior = replace(config, routine_policy=None)
    assert encode_runner_config(replace(decoded, routine_policy=None)) == (
        encode_runner_config(prior)
    )
    assert prior.wire_schema_version in {
        RUNNER_SCHEMA_VERSION_V64,
        RUNNER_SCHEMA_VERSION_V65,
        base.schema_version,
    }


def test_legacy_bytes_and_fingerprints_stay_unchanged() -> None:
    for base in (_config(), _v55_config()):
        payload = encode_runner_config(base)
        decoded = decode_runner_config(payload)
        assert decoded.routine_policy is None
        assert decoded.wire_schema_version == decoded.schema_version
        assert encode_runner_config(decoded) == payload
        assert runner_config_fingerprint(decoded) == runner_config_fingerprint(base)
        assert scenario_fingerprint(decoded) == scenario_fingerprint(base)
        assert provider_fingerprint(decoded) == provider_fingerprint(base)
        assert cognition_fingerprint(decoded) == cognition_fingerprint(base)
    lod_only = replace(_v55_config(), cognitive_lod=_spec())
    scheduler_only = replace(
        _v55_config(), event_driven_cognition=EventDrivenCognitionSpec()
    )
    for prior in (lod_only, scheduler_only):
        payload = encode_runner_config(prior)
        decoded = decode_runner_config(payload)
        assert decode_runner_config(payload).routine_policy is None
        assert encode_runner_config(decoded) == payload


_LEGACY_FIXTURES = {
    "v4": (
        "runner-config-v4",
        "06e7f205ddaa53e91210c06eaa6c35394cb30a726557ad0b85be4f92f14af8b4",
        3405,
    ),
    "v55": (
        "runner-config-v49",
        "0c25bfb74f3f7fff565c139c05b1e722ca9c9997f434bc5a144e9d3280af3a67",
        13873,
    ),
    "v64": (
        "runner-config-v64",
        "83002d7649567a544f42f9e7a19f5a534a2f05987bf645c533f0932a045b6c32",
        14020,
    ),
    "v65": (
        "runner-config-v65",
        "bcb0dd26799e1a8caa7b0c95a1a4f192bd31435991c3f7a65938c419d68953e1",
        14031,
    ),
}


def test_pre_v66_byte_and_hash_fixtures_are_stable() -> None:
    fixtures = {
        "v4": _config(),
        "v55": _v55_config(),
        "v64": replace(_v55_config(), cognitive_lod=_spec()),
        "v65": replace(
            _v55_config(), event_driven_cognition=EventDrivenCognitionSpec()
        ),
    }
    for name, config in fixtures.items():
        wire_version, fingerprint, byte_length = _LEGACY_FIXTURES[name]
        payload = encode_runner_config(config)
        assert config.wire_schema_version == wire_version
        assert len(payload) == byte_length
        assert runner_config_fingerprint(config) == fingerprint
        assert encode_runner_config(decode_runner_config(payload)) == payload


def test_routine_only_changes_config_and_cognition_fingerprints() -> None:
    base = _v55_config()
    config = _routine(base)
    assert runner_config_fingerprint(config) != runner_config_fingerprint(base)
    assert cognition_fingerprint(config) != cognition_fingerprint(base)
    assert scenario_fingerprint(config) == scenario_fingerprint(base)
    assert provider_fingerprint(config) == provider_fingerprint(base)


def _document(base: SimulationRunnerConfig) -> dict[str, object]:
    from typing import cast

    return cast(
        "dict[str, object]",
        json.loads(encode_runner_config(_routine(base)).decode("utf-8")),
    )


def test_decode_rejects_malformed_v66_documents() -> None:
    base = _v55_config()
    document = _document(base)
    cases: list[tuple[str, dict[str, object]]] = []
    missing = json.loads(json.dumps(document))
    del missing["routine_policy"]
    cases.append(("missing_leaf", missing))
    for label, value in (
        ("null_leaf", None),
        ("empty_leaf", {}),
        ("extra_leaf_key", {"policy_id": "routine-policies.v1", "enabled": True}),
        ("unknown_policy", {"policy_id": "routine-policies.v9"}),
        ("wrong_policy_type", {"policy_id": 1}),
    ):
        mutated = json.loads(json.dumps(document))
        mutated["routine_policy"] = value
        cases.append((label, mutated))
    for nested_version in (
        RUNNER_SCHEMA_VERSION_V64,
        RUNNER_SCHEMA_VERSION_V65,
        RUNNER_SCHEMA_VERSION_V66,
    ):
        nested = json.loads(json.dumps(document))
        nested["base_config"] = dict(document)
        nested["base_config"]["schema_version"] = nested_version
        cases.append((f"nested_{nested_version}", nested))
    unknown_root = json.loads(json.dumps(document))
    unknown_root["extra"] = True
    cases.append(("unknown_root", unknown_root))
    for label, payload in cases:
        with pytest.raises(RunnerSerializationError):
            decode_runner_config(json.dumps(payload).encode("utf-8"))
        assert label


def test_v66_is_the_only_wire_version_accepting_routine_policy() -> None:
    for version in (RUNNER_SCHEMA_VERSION_V64, RUNNER_SCHEMA_VERSION_V65):
        document = _document(_v55_config())
        document["schema_version"] = version
        if version == RUNNER_SCHEMA_VERSION_V64:
            document.pop("event_driven_cognition", None)
        with pytest.raises(RunnerSerializationError):
            decode_runner_config(json.dumps(document).encode("utf-8"))


def test_v66_rejects_a_legacy_mixed_sibling_on_older_version() -> None:
    document = _document(_v55_config())
    document["schema_version"] = RUNNER_SCHEMA_VERSION_V65
    document["event_driven_cognition"] = {
        "max_idle_ticks": 16,
        "urgent_need_threshold": 75,
        "critical_health_threshold": 35,
    }
    with pytest.raises(RunnerSerializationError):
        decode_runner_config(json.dumps(document).encode("utf-8"))


def test_decode_rejects_duplicate_routine_leaf_keys() -> None:
    payload = encode_runner_config(_routine(_v55_config())).decode("utf-8")
    duplicate = payload.replace(
        '"routine_policy":{"policy_id":"routine-policies.v1"}',
        '"routine_policy":{"policy_id":"routine-policies.v1",'
        '"policy_id":"routine-policies.v1"}',
        1,
    )
    assert duplicate != payload
    with pytest.raises(RunnerSerializationError):
        decode_runner_config(duplicate.encode("utf-8"))


def test_decode_rejects_invalid_base_with_prefixed_path() -> None:
    document = _document(_v55_config())
    base = document["base_config"]
    assert isinstance(base, dict)
    del base["seed"]
    with pytest.raises(RunnerSerializationError) as exc_info:
        decode_runner_config(json.dumps(document).encode("utf-8"))
    assert exc_info.value.path == "$.base_config"


def test_api_wire_guard_accepts_only_matching_v66_payload() -> None:
    from api.errors import ApiError
    from api.simulation_manager import _validate_event_driven_wire

    payload = encode_runner_config(_routine(_v55_config()))
    _validate_event_driven_wire(payload, "runner-config-v66", "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, "runner-config-v65", "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, "runner-config-v4", "run-1")

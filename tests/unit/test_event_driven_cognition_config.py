import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from simulation.cognitive_lod import CognitiveLodSpec
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.runner_models import SimulationRunnerConfig
from simulation.runner_serialization import (
    RunnerSerializationError,
    cognition_fingerprint,
    decode_runner_config,
    encode_runner_config,
    runner_config_fingerprint,
)
from tests.unit.test_cognitive_lod_config import _spec, _v55_config
from tests.unit.test_simulation_runner_e2e import _config


@pytest.mark.parametrize("factory", [_config, _v55_config])
@pytest.mark.parametrize("lod", [None, _spec()])
def test_wire_envelope_preserves_base_and_stochastic_identity(
    factory: Callable[[], SimulationRunnerConfig], lod: CognitiveLodSpec | None
) -> None:
    base = factory()
    prior = replace(base, cognitive_lod=lod)
    config = replace(prior, event_driven_cognition=EventDrivenCognitionSpec())
    payload = encode_runner_config(config)
    wire = json.loads(payload)
    assert wire.pop("base_config") == json.loads(encode_runner_config(base))
    assert (
        wire.pop("schema_version") == config.wire_schema_version == "runner-config-v65"
    )
    assert wire.pop("event_driven_cognition") == {
        "max_idle_ticks": 16,
        "urgent_need_threshold": 75,
        "critical_health_threshold": 35,
    }
    assert set(wire) == ({"cognitive_lod"} if lod is not None else set())
    decoded = decode_runner_config(payload)
    assert encode_runner_config(decoded) == payload
    assert decoded.schema_version == base.schema_version
    assert decoded.stochastic_identity == prior.stochastic_identity
    assert runner_config_fingerprint(decoded) != runner_config_fingerprint(prior)
    assert cognition_fingerprint(decoded) != cognition_fingerprint(prior)
    assert encode_runner_config(replace(decoded, event_driven_cognition=None)) == (
        encode_runner_config(prior)
    )


@pytest.mark.parametrize(
    ("path", "value", "field"),
    [
        (
            "base_config",
            {"schema_version": "runner-config-v64"},
            "base_config.schema_version",
        ),
        (
            "base_config",
            {"schema_version": "runner-config-v65"},
            "base_config.schema_version",
        ),
        ("base_config", {"schema_version": "future"}, "base_config.schema_version"),
        ("cognitive_lod", None, "cognitive_lod"),
        ("event_driven_cognition", {}, "event_driven_cognition"),
        ("event_driven_cognition.max_idle_ticks", True, "max_idle_ticks"),
        ("event_driven_cognition.max_idle_ticks", "16", "max_idle_ticks"),
        ("event_driven_cognition.max_idle_ticks", 16.0, "max_idle_ticks"),
        ("event_driven_cognition.max_idle_ticks", 1025, "max_idle_ticks"),
        ("event_driven_cognition.urgent_need_threshold", 0, "urgent_need_threshold"),
        (
            "event_driven_cognition.critical_health_threshold",
            100,
            "critical_health_threshold",
        ),
    ],
)
def test_rejects_malformed_envelope(path: str, value: object, field: str) -> None:
    config = replace(_config(), event_driven_cognition=EventDrivenCognitionSpec())
    wire = json.loads(encode_runner_config(config))
    parent, _, child = path.partition(".")
    if child:
        wire[parent][child] = value
    else:
        wire[parent] = value
    with pytest.raises(RunnerSerializationError) as caught:
        decode_runner_config(json.dumps(wire).encode())
    assert caught.value.path.endswith(field)


def test_rejects_duplicate_and_extra_wrapper_keys() -> None:
    config = replace(_config(), event_driven_cognition=EventDrivenCognitionSpec())
    payload = encode_runner_config(config)
    duplicate = payload.replace(
        b'"max_idle_ticks":16', b'"max_idle_ticks":16,"max_idle_ticks":4'
    )
    wire = json.loads(payload)
    wire["unexpected"] = True
    with pytest.raises(RunnerSerializationError, match="duplicate_key"):
        decode_runner_config(duplicate)
    with pytest.raises(RunnerSerializationError, match="invalid_fields"):
        decode_runner_config(json.dumps(wire).encode())

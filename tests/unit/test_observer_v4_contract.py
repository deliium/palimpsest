"""Closed V4 representation contract: pairs, coverage, variants and bounds."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import cast

import pytest
from pydantic import ValidationError

from api.observer_v4_schemas import (
    AnalyticalMacroSocietyResponseOut,
    AnalyticalSupplyNetworksResponseOut,
    AnalyticalTradeResponseOut,
    ObjectiveDiseaseResponseOut,
    ObjectiveInfrastructureResponseOut,
    ObserverV4CoverageOut,
    ObserverV4CursorOut,
    SubjectiveAgreementsResponseOut,
    SubjectiveScientificModelsResponseOut,
    validate_observer_v4_response,
)
from observer.capabilities import (
    OBSERVER_CAPABILITIES,
    RESERVED_OBSERVER_CAPABILITIES,
    SUPPORTED_OBSERVER_PROTOCOLS,
    observer_capability_payload,
    observer_v4_representation_payload,
)
from observer.v4_representations import (
    MAX_OBSERVER_V4_KEY_CHARS,
    OBSERVER_V4_PAIRS,
    OBSERVER_V4_REPRESENTATION_PROTOCOL,
    ObserverV4EvidenceBasis,
    ObserverV4Family,
    ObserverV4Gate,
    ObserverV4RepresentationChannel,
    RepresentationLookupError,
    observer_v4_pair,
    observer_v4_pairs_for_channel,
)

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "src" / "observer" / "v4_representations.py"
REVISION = "a" * 64


def _coverage(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "status": "available",
        "basis": "objective_fold",
        "completeness": "complete",
        "evidence_from_tick": 4,
        "evidence_through_tick": 4,
    }
    payload.update(overrides)
    return payload


def _infrastructure(**overrides: object) -> ObjectiveInfrastructureResponseOut:
    payload: dict[str, object] = {
        "run_id": "run-1",
        "requested_cursor": {"tick": 4, "through_sequence": None},
        "resolved_cursor": {"tick": 4, "through_sequence": None},
        "coverage": _coverage(),
        "revision": REVISION,
        "rows": [
            {
                "key": "asset-1",
                "asset_id": "asset-1",
                "kind": "road",
                "status": "operational",
                "integrity": 0.9,
                "location_id": "loc-1",
            }
        ],
    }
    payload.update(overrides)
    return ObjectiveInfrastructureResponseOut.model_validate(payload)


def test_registry_is_closed_and_channel_scoped() -> None:
    assert len(OBSERVER_V4_PAIRS) == 12
    assert len({(p.channel, p.family) for p in OBSERVER_V4_PAIRS}) == 12
    assert len({p.family for p in OBSERVER_V4_PAIRS}) == 12
    objective = observer_v4_pairs_for_channel(
        ObserverV4RepresentationChannel.OBJECTIVE
    )
    assert {p.family for p in objective} == {
        ObserverV4Family.INFRASTRUCTURE,
        ObserverV4Family.ROUTES,
        ObserverV4Family.ECOLOGICAL_STATE,
        ObserverV4Family.DISEASE_RESEARCHER_STATE,
    }
    assert sum(1 for p in OBSERVER_V4_PAIRS if p.presentation_visible) == 3
    disease = observer_v4_pair("OBJECTIVE", "disease-researcher-state")
    assert disease.gate is ObserverV4Gate.SUBJECTIVE_DEBUG
    assert disease.presentation_visible is False
    assert all(
        p.gate is ObserverV4Gate.SUBJECTIVE_DEBUG
        for p in OBSERVER_V4_PAIRS
        if p.basis is ObserverV4EvidenceBasis.RETAINED_PUBLICATION
    )


@pytest.mark.parametrize(
    ("channel", "family"),
    [
        ("OBJECTIVE", "representatives"),
        ("SUBJECTIVE", "infrastructure"),
        ("ANALYTICAL", "disputes"),
        ("Objective", "infrastructure"),
        ("OBJECTIVE", "bogus"),
    ],
)
def test_unknown_or_cross_channel_pairs_fail_closed(
    channel: str, family: str
) -> None:
    with pytest.raises(RepresentationLookupError) as raised:
        observer_v4_pair(channel, family)
    assert str(raised.value) == "observer_v4_representation_unknown"
    assert family not in str(raised.value)


def test_cursor_pair_and_coverage_shapes() -> None:
    assert ObserverV4CursorOut(tick=0).tick == 0
    assert ObserverV4CursorOut().tick is None
    with pytest.raises(ValidationError):
        ObserverV4CursorOut(through_sequence=2)
    with pytest.raises(ValidationError):
        ObserverV4CoverageOut(status="available", basis=None)
    with pytest.raises(ValidationError):
        ObserverV4CoverageOut(
            status="disabled", reason="source_missing"
        )
    with pytest.raises(ValidationError):
        ObserverV4CoverageOut(
            status="outside_coverage", reason="source_missing"
        )
    with pytest.raises(ValidationError):
        ObserverV4CoverageOut(
            status="available",
            basis="objective_fold",
            completeness="partial",
            evidence_from_tick=1,
        )
    assert (
        ObserverV4CoverageOut(
            status="not_captured", reason="source_missing"
        ).status
        == "not_captured"
    )


def test_available_vs_unavailable_vs_known_empty() -> None:
    empty = _infrastructure(rows=[])
    assert empty.rows == ()
    unavailable = _infrastructure(
        coverage={"status": "disabled", "reason": "feature_disabled"},
        revision=None,
        rows=[],
    )
    assert unavailable.coverage.status == "disabled"
    with pytest.raises(ValidationError):
        _infrastructure(
            coverage={"status": "disabled", "reason": "feature_disabled"},
            revision=None,
        )
    with pytest.raises(ValidationError):
        _infrastructure(
            coverage={"status": "disabled", "reason": "feature_disabled"},
            revision=None,
            rows=[],
            publication_id="pub-1",
        )


def test_rows_are_pair_specific_and_extra_free() -> None:
    with pytest.raises(ValidationError):
        _infrastructure(rows=[{"key": "a"}])
    with pytest.raises(ValidationError):
        _infrastructure(rows=[{**_infrastructure().rows[0].model_dump(), "owner": "x"}])
    with pytest.raises(ValidationError):
        ObjectiveDiseaseResponseOut.model_validate(
            {
                "run_id": "run-1",
                "resolved_cursor": {"tick": 4},
                "coverage": _coverage(),
                "revision": REVISION,
                "rows": [
                    {
                        "key": "totals",
                        "latent_count": 0,
                        "active_count": 0,
                        "immune_count": 0,
                        "symptomatic_active_count": 0,
                        "location_id": "loc-1",
                    }
                ],
            }
        )


def test_duplicate_keys_and_bounds_are_rejected() -> None:
    row = _infrastructure().rows[0].model_dump()
    with pytest.raises(ValidationError):
        _infrastructure(rows=[row, row])
    with pytest.raises(ValidationError):
        _infrastructure(rows=[{**row, "key": "x" * (MAX_OBSERVER_V4_KEY_CHARS + 1)}])
    with pytest.raises(ValidationError):
        _infrastructure(rows=[{**row, "key": "ключ"}])
    with pytest.raises(ValidationError):
        _infrastructure(
            rows=[row],
            next_after_key="other",
        )
    assert _infrastructure(rows=[row], next_after_key="asset-1").next_after_key == (
        "asset-1"
    )
    many = [
        {**row, "key": f"asset-{index:03d}"} for index in range(101)
    ]
    with pytest.raises(ValidationError):
        _infrastructure(rows=many)


def test_revision_and_publication_rules() -> None:
    with pytest.raises(ValidationError):
        _infrastructure(revision="A" * 64)
    with pytest.raises(ValidationError):
        _infrastructure(revision="a" * 63)
    with pytest.raises(ValidationError):
        _infrastructure(publication_id="pub-1")
    # A retained publication family always names the publication that proved
    # the boundary, even for a known-empty page.
    with pytest.raises(ValidationError):
        AnalyticalSupplyNetworksResponseOut.model_validate(
            {
                "run_id": "run-1",
                "resolved_cursor": {"tick": 4},
                "coverage": {
                    "status": "available",
                    "basis": "retained_publication",
                    "completeness": "complete",
                    "evidence_from_tick": 4,
                    "evidence_through_tick": 4,
                },
                "revision": REVISION,
                "rows": [],
            }
        )
    with pytest.raises(ValidationError):
        AnalyticalTradeResponseOut.model_validate(
            {
                "run_id": "run-1",
                "resolved_cursor": {"tick": 4},
                "coverage": {
                    "status": "available",
                    "basis": "retained_publication",
                    "completeness": "complete",
                    "evidence_from_tick": 4,
                    "evidence_through_tick": 4,
                },
                "revision": REVISION,
                "rows": [],
            }
        )
    with_publication = AnalyticalSupplyNetworksResponseOut.model_validate(
        {
            "run_id": "run-1",
            "resolved_cursor": {"tick": 4},
            "coverage": {
                "status": "available",
                "basis": "retained_publication",
                "completeness": "complete",
                "evidence_from_tick": 4,
                "evidence_through_tick": 4,
            },
            "revision": REVISION,
            "rows": [],
            "publication_id": "pub-1",
        }
    )
    assert with_publication.publication_id == "pub-1"


def test_agreements_are_discriminated() -> None:
    response = SubjectiveAgreementsResponseOut.model_validate(
        {
            "run_id": "run-1",
            "resolved_cursor": {"tick": 4},
            "coverage": {
                "status": "available",
                "basis": "retained_publication",
                "completeness": "complete",
                "evidence_from_tick": 4,
                "evidence_through_tick": 4,
            },
            "revision": REVISION,
            "rows": [
                {
                    "key": "instrument:agr-1",
                    "record_kind": "instrument",
                    "record_id": "agr-1",
                    "owner_token": "owner-1",
                    "party_tokens": ("owner-1", "owner-2"),
                    "instrument_kind": "agreement",
                    "term_kind": "cooperation",
                }
            ],
        }
    )
    assert response.rows[0].record_kind == "instrument"
    with pytest.raises(ValidationError):
        SubjectiveAgreementsResponseOut.model_validate(
            {
                "run_id": "run-1",
                "resolved_cursor": {"tick": 4},
                "coverage": {
                    "status": "available",
                    "basis": "retained_publication",
                    "completeness": "complete",
                    "evidence_from_tick": 4,
                    "evidence_through_tick": 4,
                },
                "revision": REVISION,
                "rows": [
                    {
                        "key": "instrument:agr-1",
                        "record_kind": "instrument",
                        "record_id": "agr-1",
                        "owner_token": "owner-1",
                        "party_tokens": ("owner-1", "owner-2"),
                        "instrument_kind": "agreement",
                        "term_kind": "cooperation",
                        "status": "active",
                    }
                ],
            }
        )


def test_response_union_rejects_relabelled_rows() -> None:
    payload = _infrastructure().model_dump()
    validated = cast(
        ObjectiveInfrastructureResponseOut,
        validate_observer_v4_response(payload),
    )
    assert validated.family == "infrastructure"
    relabelled = {**payload, "family": "routes"}
    with pytest.raises(ValidationError):
        validate_observer_v4_response(relabelled)


def test_two_twins_serialize_identically() -> None:
    first = _infrastructure()
    second = _infrastructure()
    assert first.model_dump_json() == second.model_dump_json()
    assert json.loads(first.model_dump_json())["rows"][0]["key"] == "asset-1"


def test_scientific_models_require_publication_token() -> None:
    with pytest.raises(ValidationError):
        SubjectiveScientificModelsResponseOut.model_validate(
            {
                "run_id": "run-1",
                "resolved_cursor": {"tick": 4},
                "coverage": {
                    "status": "available",
                    "basis": "retained_publication",
                    "completeness": "complete",
                    "evidence_from_tick": 4,
                    "evidence_through_tick": 4,
                },
                "revision": REVISION,
                "rows": [],
            }
        )
    macro = AnalyticalMacroSocietyResponseOut.model_validate(
        {
            "run_id": "run-1",
            "resolved_cursor": {"tick": 4},
            "coverage": {
                "status": "available",
                "basis": "retained_publication",
                "completeness": "complete",
                "evidence_from_tick": 4,
                "evidence_through_tick": 4,
            },
            "revision": REVISION,
            "publication_id": "pub-1",
            "rows": [
                {
                    "key": "0000000001",
                    "window_index": 1,
                    "tick_start": 1,
                    "tick_end": 4,
                    "candidate_count": 0,
                    "overlap_person_count": 0,
                    "known_person_count": 0,
                }
            ],
        }
    )
    assert macro.rows[0].window_index == 1


def test_discovery_is_additive_and_metadata_only() -> None:
    assert OBSERVER_V4_REPRESENTATION_PROTOCOL == "observer-v4-representations-v1"
    base = observer_capability_payload()
    extended = observer_v4_representation_payload()
    assert set(extended) == {
        "capabilities",
        "observer_representation_protocols",
    }
    assert extended["capabilities"] == ["v4_representations"]
    assert extended["observer_representation_protocols"] == [
        OBSERVER_V4_REPRESENTATION_PROTOCOL
    ]
    assert OBSERVER_CAPABILITIES
    base_capabilities = cast("list[str]", base["capabilities"])
    extended_capabilities = cast("list[str]", extended["capabilities"])
    assert set(base_capabilities).isdisjoint(set(extended_capabilities))
    assert SUPPORTED_OBSERVER_PROTOCOLS == ("observer-protocol-v1",)
    assert "run" not in json.dumps(extended)
    assert "token" not in json.dumps(extended)
    reserved_capabilities = cast("list[str]", base["reserved_capabilities"])
    assert set(reserved_capabilities) == {
        capability.value for capability in RESERVED_OBSERVER_CAPABILITIES
    }


def test_contract_module_has_no_runtime_adapters() -> None:
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            roots.add(node.module.split(".", 1)[0])
        elif isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
    assert roots & {
        "world",
        "simulation",
        "api",
        "persistence",
        "infrastructure",
        "agents",
        "memory",
        "social",
    } == set()

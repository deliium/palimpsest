"""Historical organization-lineage snapshot builder and codec."""

from __future__ import annotations

import pytest

from agents.cognition.organization_lineage_communication import (
    OrganizationLifecycleDeclaration,
    OrganizationLifecycleKind,
)
from analysis.organization_history import (
    OrganizationLineageSealedInput,
    build_organization_lineage_snapshot,
    organization_lineage_node_id,
)
from simulation.organization_lineage_codec import (
    OrganizationLineageCodecError,
    decode_organization_lineage_snapshot,
    encode_organization_lineage_snapshot,
    organization_lineage_snapshot_digest,
)
from simulation.organization_lineage_evidence import (
    OrganizationLineageBoundary,
    OrganizationLineageClaimRow,
    OrganizationLineageConceptRow,
    OrganizationLineageCoverageRow,
    OrganizationLineageDeclarationReceipt,
    OrganizationLineageNativeEdge,
    organization_lineage_concept_key,
)
from simulation.organization_lineage_models import (
    ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA,
    OrganizationLineageSnapshot,
)

pytestmark = pytest.mark.unit

_RUN = "run-history-1"
_CONFIG = "config-digest"
_OWNER = "ada"
_A = "orgc-0123456789abcdef"
_B = "orgc-1123456789abcdef"
_C = "orgc-2123456789abcdef"


def _concept(
    organization_id: str,
    *,
    creation_tick: int,
    boundary: int,
    marker: str = "other",
) -> OrganizationLineageConceptRow:
    key = organization_lineage_concept_key(
        run_id=_RUN, owner_agent_id=_OWNER, organization_id=organization_id
    )
    return OrganizationLineageConceptRow(
        run_id=_RUN,
        owner_agent_id=_OWNER,
        organization_id=organization_id,
        concept_key=key,
        creation_tick=creation_tick,
        lifecycle_marker=marker,  # type: ignore[arg-type]
        observed_boundary=boundary,
    )


def _boundary(
    tick: int,
    *,
    concepts: tuple[OrganizationLineageConceptRow, ...] = (),
    native_edges: tuple[OrganizationLineageNativeEdge, ...] = (),
    claims: tuple[OrganizationLineageClaimRow, ...] = (),
    declarations: tuple[OrganizationLineageDeclarationReceipt, ...] = (),
) -> OrganizationLineageBoundary:
    return OrganizationLineageBoundary(
        run_id=_RUN,
        config_fingerprint=_CONFIG,
        boundary_tick=tick,
        revision=tick,
        coverage=(
            OrganizationLineageCoverageRow(owner_agent_id=_OWNER, status="captured"),
        ),
        concepts=concepts,
        native_edges=native_edges,
        claims=claims,
        declarations=declarations,
        physical_facts=(),
        batch=None,
    )


def _declaration_receipt(
    *,
    kind: OrganizationLifecycleKind,
    predecessors: tuple[str, ...],
    successors: tuple[str, ...],
    occurrence_tick: int,
    communication_id: str,
    effective_tick: int | None = None,
) -> OrganizationLineageDeclarationReceipt:
    from simulation.organization_lineage_evidence import (
        _atom_digest,
        _endpoint_token,
    )

    declaration = OrganizationLifecycleDeclaration(
        kind=kind,
        predecessor_ids=predecessors,
        successor_ids=successors,
        effective_tick=effective_tick,
    )
    return OrganizationLineageDeclarationReceipt(
        run_id=_RUN,
        occurrence_tick=occurrence_tick,
        revision=occurrence_tick + 1,
        event_id=f"evt-{communication_id}",
        carrier="direct_delivery",
        speaker_agent_id=_OWNER,
        recipient_agent_id="ben",
        communication_id=communication_id,
        root_communication_id=communication_id,
        atom_digest=_atom_digest(declaration),
        kind=kind.value,
        predecessor_tokens=tuple(
            _endpoint_token(
                run_id=_RUN,
                carrier="direct_delivery",
                speaker_agent_id=_OWNER,
                concept_id=item,
            )
            for item in predecessors
        ),
        successor_tokens=tuple(
            _endpoint_token(
                run_id=_RUN,
                carrier="direct_delivery",
                speaker_agent_id=_OWNER,
                concept_id=item,
            )
            for item in successors
        ),
        effective_tick=effective_tick,
        observed_boundary=occurrence_tick + 1,
    )


def test_empty_prefix_round_trips() -> None:
    sealed = OrganizationLineageSealedInput(
        run_id=_RUN,
        config_fingerprint=_CONFIG,
        ticks_committed=0,
        boundaries=(_boundary(0),),
        coverage_reason="complete",
    )
    snapshot = build_organization_lineage_snapshot(sealed)
    assert type(snapshot) is OrganizationLineageSnapshot
    assert snapshot.schema_version == ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA
    assert snapshot.nodes == ()
    assert snapshot.transitions == ()
    encoded = encode_organization_lineage_snapshot(snapshot)
    assert decode_organization_lineage_snapshot(encoded) == snapshot
    assert len(organization_lineage_snapshot_digest(snapshot)) == 64


def test_native_split_is_owner_observed() -> None:
    edge = OrganizationLineageNativeEdge(
        run_id=_RUN,
        owner_agent_id=_OWNER,
        lineage_id="orgc-aaaaaaaaaaaaaaaa",
        kind="split",
        source_tick=1,
        from_ids=(_A,),
        to_ids=(_B, _C),
        observed_boundary=2,
    )
    boundaries = (
        _boundary(0, concepts=(_concept(_A, creation_tick=0, boundary=0),)),
        _boundary(1, concepts=(_concept(_A, creation_tick=0, boundary=1),)),
        _boundary(
            2,
            concepts=(
                _concept(_A, creation_tick=0, boundary=2),
                _concept(_B, creation_tick=2, boundary=2),
                _concept(_C, creation_tick=2, boundary=2),
            ),
            native_edges=(edge,),
        ),
    )
    snapshot = build_organization_lineage_snapshot(
        OrganizationLineageSealedInput(
            run_id=_RUN,
            config_fingerprint=_CONFIG,
            ticks_committed=2,
            boundaries=boundaries,
        )
    )
    assert len(snapshot.nodes) == 3
    splits = [row for row in snapshot.transitions if row.kind == "split"]
    assert len(splits) == 1
    assert splits[0].provenance == "native"
    assert splits[0].status == "owner_observed"
    assert len(splits[0].successor_node_ids) == 2


def test_declared_create_successor_without_legitimacy_copy() -> None:
    receipt = _declaration_receipt(
        kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
        predecessors=(_A,),
        successors=(_B,),
        occurrence_tick=1,
        communication_id="succ-1",
        effective_tick=1,
    )
    boundaries = (
        _boundary(0, concepts=(_concept(_A, creation_tick=0, boundary=0),)),
        _boundary(1, concepts=(_concept(_A, creation_tick=0, boundary=1),)),
        _boundary(
            2,
            concepts=(
                _concept(_A, creation_tick=0, boundary=2),
                _concept(_B, creation_tick=2, boundary=2),
            ),
            declarations=(receipt,),
        ),
    )
    snapshot = build_organization_lineage_snapshot(
        OrganizationLineageSealedInput(
            run_id=_RUN,
            config_fingerprint=_CONFIG,
            ticks_committed=2,
            boundaries=boundaries,
        )
    )
    created = [row for row in snapshot.transitions if row.kind == "create_successor"]
    assert len(created) == 1
    assert created[0].status in {"declared", "evidenced"}
    pred = organization_lineage_node_id(
        organization_lineage_concept_key(
            run_id=_RUN, owner_agent_id=_OWNER, organization_id=_A
        )
    )
    succ = organization_lineage_node_id(
        organization_lineage_concept_key(
            run_id=_RUN, owner_agent_id=_OWNER, organization_id=_B
        )
    )
    assert created[0].predecessor_node_ids == (pred,)
    assert created[0].successor_node_ids == (succ,)
    # No legitimacy / mandate / permission fields exist on the snapshot rows.
    encoded = encode_organization_lineage_snapshot(snapshot)
    assert b"legitimacy" not in encoded
    assert b"mandate" not in encoded
    assert b"permission" not in encoded


def test_absorb_keeps_surviving_destination_id() -> None:
    receipt = _declaration_receipt(
        kind=OrganizationLifecycleKind.ABSORB,
        predecessors=(_A,),
        successors=(_B,),
        occurrence_tick=1,
        communication_id="absorb-1",
        effective_tick=1,
    )
    edge = OrganizationLineageNativeEdge(
        run_id=_RUN,
        owner_agent_id=_OWNER,
        lineage_id="orgc-bbbbbbbbbbbbbbbb",
        kind="dissolved",
        source_tick=1,
        from_ids=(_A,),
        to_ids=(_A,),
        observed_boundary=2,
    )
    claim = OrganizationLineageClaimRow(
        run_id=_RUN,
        owner_agent_id=_OWNER,
        organization_id=_B,
        concept_key=organization_lineage_concept_key(
            run_id=_RUN, owner_agent_id=_OWNER, organization_id=_B
        ),
        lane="record",
        reference="c" * 64,
        status_token="artifact",
        first_tick=1,
        last_tick=1,
        evidence_ref_digests=("d" * 64,),
        independently_evidenced=None,
        expires_tick=None,
        observed_boundary=2,
    )
    boundaries = (
        _boundary(
            0,
            concepts=(
                _concept(_A, creation_tick=0, boundary=0),
                _concept(_B, creation_tick=0, boundary=0),
            ),
        ),
        _boundary(
            1,
            concepts=(
                _concept(_A, creation_tick=0, boundary=1),
                _concept(_B, creation_tick=0, boundary=1),
            ),
        ),
        _boundary(
            2,
            concepts=(
                _concept(_A, creation_tick=0, boundary=2, marker="dissolved"),
                _concept(_B, creation_tick=0, boundary=2),
            ),
            native_edges=(edge,),
            claims=(claim,),
            declarations=(receipt,),
        ),
    )
    snapshot = build_organization_lineage_snapshot(
        OrganizationLineageSealedInput(
            run_id=_RUN,
            config_fingerprint=_CONFIG,
            ticks_committed=2,
            boundaries=boundaries,
        )
    )
    absorbs = [row for row in snapshot.transitions if row.kind == "absorb"]
    assert len(absorbs) == 1
    survivor = organization_lineage_node_id(
        organization_lineage_concept_key(
            run_id=_RUN, owner_agent_id=_OWNER, organization_id=_B
        )
    )
    assert absorbs[0].successor_node_ids == (survivor,)


def test_codec_rejects_unknown_fields() -> None:
    sealed = OrganizationLineageSealedInput(
        run_id=_RUN,
        config_fingerprint=_CONFIG,
        ticks_committed=0,
        boundaries=(_boundary(0),),
    )
    snapshot = build_organization_lineage_snapshot(sealed)
    payload = encode_organization_lineage_snapshot(snapshot)
    import json

    data = json.loads(payload)
    data["legitimacy"] = True
    with pytest.raises(OrganizationLineageCodecError):
        decode_organization_lineage_snapshot(data)


def test_permutation_stable_digest() -> None:
    concepts = (
        _concept(_C, creation_tick=0, boundary=0),
        _concept(_A, creation_tick=0, boundary=0),
    )
    sealed_a = OrganizationLineageSealedInput(
        run_id=_RUN,
        config_fingerprint=_CONFIG,
        ticks_committed=0,
        boundaries=(_boundary(0, concepts=concepts),),
    )
    sealed_b = OrganizationLineageSealedInput(
        run_id=_RUN,
        config_fingerprint=_CONFIG,
        ticks_committed=0,
        boundaries=(_boundary(0, concepts=tuple(reversed(concepts))),),
    )
    first = build_organization_lineage_snapshot(sealed_a)
    second = build_organization_lineage_snapshot(sealed_b)
    assert organization_lineage_snapshot_digest(first) == (
        organization_lineage_snapshot_digest(second)
    )

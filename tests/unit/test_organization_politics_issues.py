"""Exact organization-politics issue classification."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

import pytest

from analysis.organization_politics_issues import (
    ORGANIZATION_POLITICS_WINDOW_TICKS,
    OrganizationPoliticsCalculatorInputs,
    adapt_politics_boundaries,
    adapt_politics_scope_to_harvest,
    classify_organization_politics,
    derive_politics_issue_id,
)
from simulation.organization_politics_evidence import (
    OrganizationPoliticsBoundary,
    OrganizationPoliticsReceiptBatch,
    PoliticsAgencyDeclarationReceipt,
    PoliticsDeathReceipt,
    PoliticsOfficeRow,
    PoliticsOperationDeclarationReceipt,
    PoliticsRegistrationRow,
    PoliticsScopeRow,
)

pytestmark = pytest.mark.unit

_RUN = "run-politics-issues"
_CTX = "aaaaaaaaaaaaaaaa"
_OFFICE = "office-chair"
_OFFICE_B = "office-steward"
_PROC_ANCHOR_ID = "record-anchor-1"
_ITEM_ID = "item-grain-1"
_MEMBERS = ("agent-a", "agent-b", "agent-c", "agent-d")

type _PoliticsReceipt = (
    PoliticsAgencyDeclarationReceipt
    | PoliticsOperationDeclarationReceipt
    | PoliticsDeathReceipt
)
_OWNERS = ("agent-a", "agent-b")


def _op_ref(value: str, *, namespace: str) -> str:
    return hashlib.sha256(
        "\x1f".join(
            ("palimpsest.organization.operation-ref.v1", namespace, value)
        ).encode("utf-8")
    ).hexdigest()[:16]


_PROC_REF = _op_ref(_PROC_ANCHOR_ID, namespace="anchor")
_ITEM_REF = _op_ref(_ITEM_ID, namespace="anchor")
_ROLE_REF = _op_ref(_OFFICE, namespace="role_signature")
_ROLE_REF_B = _op_ref(_OFFICE_B, namespace="role_signature")
_SIG = _op_ref("chair|aaaaaaaaaaaaaaaa|", namespace="role_signature")
_SIG_B = _op_ref("steward|aaaaaaaaaaaaaaaa|", namespace="role_signature")


def _regs() -> tuple[PoliticsRegistrationRow, ...]:
    return tuple(
        PoliticsRegistrationRow(
            entity_id=f"body-{suffix}",
            agent_id=f"agent-{suffix}",
            living=True,
        )
        for suffix in ("a", "b", "c", "d")
    )


def _scope(
    *,
    owner: str,
    concept: str = "concept-1",
    members: tuple[str, ...] = _MEMBERS,
    roles: tuple[str, ...] = (_OFFICE, _OFFICE_B),
    procedures: tuple[str, ...] = (_PROC_REF,),
    resources: tuple[str, ...] = (_ITEM_REF,),
    label: str | None = None,
    first: int = 0,
    last: int = 64,
) -> PoliticsScopeRow:
    return PoliticsScopeRow(
        owner_agent_id=owner,
        concept_id=concept,
        status="recognized",
        first_tick=first,
        last_tick=last,
        member_ids=members,
        label_token_digest=label,
        role_office_ids=roles,
        procedure_anchor_refs=procedures,
        physical_target_refs=resources,
        structural_signature="sig-org-1",
    )


def _offices() -> tuple[PoliticsOfficeRow, ...]:
    rows: list[PoliticsOfficeRow] = []
    for owner in _OWNERS:
        rows.append(
            PoliticsOfficeRow(
                owner_agent_id=owner,
                office_id=_OFFICE,
                function="chair",
                context_key=_CTX,
                recognized_status="recognized",
                role_ref_office_id=_ROLE_REF,
                role_ref_signature=_SIG,
                linked_concept_id="concept-1",
            )
        )
        rows.append(
            PoliticsOfficeRow(
                owner_agent_id=owner,
                office_id=_OFFICE_B,
                function="steward",
                context_key=_CTX,
                recognized_status="recognized",
                role_ref_office_id=_ROLE_REF_B,
                role_ref_signature=_SIG_B,
                linked_concept_id="concept-1",
            )
        )
    return tuple(rows)


def _boundary(
    tick: int,
    *,
    receipts: tuple[_PoliticsReceipt, ...] = (),
    scope: tuple[PoliticsScopeRow, ...] | None = None,
) -> OrganizationPoliticsBoundary:
    batch = None
    if tick > 0:
        batch = OrganizationPoliticsReceiptBatch(
            run_id=_RUN,
            tick=tick - 1,
            revision=tick,
            receipts=receipts,
            relay_excluded_count=0,
            missing_root_count=0,
            ambiguous_actor_count=0,
            ignored_unrelated_count=0,
            duplicate_frame_excluded_count=0,
        )
    scope_rows = scope
    if scope_rows is None:
        scope_rows = tuple(_scope(owner=owner) for owner in _OWNERS)
    return OrganizationPoliticsBoundary(
        run_id=_RUN,
        boundary_tick=tick,
        revision=tick,
        registrations=_regs(),
        scope_rows=scope_rows,
        offices=_offices(),
        batch=batch,
    )


def _agency(
    *,
    tick: int,
    ordinal: int,
    event_id: str,
    actor: str,
    recipient: str,
    root: str,
    act: str,
    stance: str,
    proposal_ref: str | None,
    revision: int | None = None,
    domain: str | None = "governance",
    target_ref: str | None = _ITEM_REF,
    procedure_ref: str | None = _PROC_REF,
    terms_ref: str | None = None,
) -> PoliticsAgencyDeclarationReceipt:
    return PoliticsAgencyDeclarationReceipt(
        run_id=_RUN,
        tick=tick,
        revision=tick + 1,
        batch_ordinal=ordinal,
        event_id=event_id,
        actor_id=actor,
        recipient_id=recipient,
        declared_root=root,
        first_person=True,
        act=act,
        stance=stance,
        proposal_ref=proposal_ref,
        procedure_ref=procedure_ref,
        domain=domain,
        effect=None,
        target_ref=target_ref,
        proposal_revision=revision,
        terms_ref=terms_ref,
        report_kind=None,
    )


def _operation(
    *,
    tick: int,
    ordinal: int,
    event_id: str,
    actor: str,
    recipient: str,
    root: str,
    act: str,
    stance: str,
    target_ref: str | None = None,
    anchor_kind: str = "unknown",
    anchor_ref: str | None = None,
    authority_ref: str | None = None,
    label: str | None = None,
) -> PoliticsOperationDeclarationReceipt:
    return PoliticsOperationDeclarationReceipt(
        run_id=_RUN,
        tick=tick,
        revision=tick + 1,
        batch_ordinal=ordinal,
        event_id=event_id,
        actor_id=actor,
        recipient_id=recipient,
        declared_root=root,
        first_person=True,
        act=act,
        stance=stance,
        label_token_digest=label,
        target_ref=target_ref,
        anchor_kind=anchor_kind,
        anchor_ref=anchor_ref,
        authority_ref=authority_ref,
        expires_tick=None,
    )


def _death(
    *,
    tick: int,
    ordinal: int,
    event_id: str,
    deceased: str,
) -> PoliticsDeathReceipt:
    return PoliticsDeathReceipt(
        run_id=_RUN,
        tick=tick,
        revision=tick + 1,
        batch_ordinal=ordinal,
        event_id=event_id,
        actor_id=deceased,
    )


def _inputs_from_receipts(
    by_tick: Mapping[int, tuple[_PoliticsReceipt, ...]],
) -> OrganizationPoliticsCalculatorInputs:
    boundaries: list[OrganizationPoliticsBoundary] = []
    for tick in range(0, ORGANIZATION_POLITICS_WINDOW_TICKS + 1):
        # Receipts for committed tick T live on boundary T+1.
        if tick == 0:
            boundaries.append(_boundary(0))
            continue
        boundaries.append(_boundary(tick, receipts=by_tick.get(tick - 1, ())))
    return adapt_politics_boundaries(
        run_id=_RUN,
        boundaries=boundaries,
        ticks_committed=ORGANIZATION_POLITICS_WINDOW_TICKS,
        uncovered_tail_ticks=0,
    )


def test_adapt_scope_preserves_owner_concepts_and_anchors() -> None:
    harvest = adapt_politics_scope_to_harvest(
        (_scope(owner="agent-a"), _scope(owner="agent-b")),
        _offices(),
    )
    assert len(harvest) == 2
    assert harvest[0].concepts[0].organization_id == "concept-1"
    assert _OFFICE in {row.office_id for row in harvest[0].roles}
    assert _PROC_REF in {row.anchor_id for row in harvest[0].procedures}
    assert _ITEM_REF in {row.anchor_id for row in harvest[0].resources}


def test_competing_proposals_positive_and_amendment_isolation() -> None:
    terms_a = "t" * 16
    terms_c = "u" * 16
    by_tick = {
        1: (
            _agency(
                tick=1,
                ordinal=0,
                event_id="e-propose-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-a",
                act="propose",
                stance="none",
                proposal_ref="proposal-a",
                revision=1,
                terms_ref=terms_a,
            ),
            _agency(
                tick=1,
                ordinal=1,
                event_id="e-propose-c",
                actor="agent-c",
                recipient="agent-b",
                root="root-c",
                act="propose",
                stance="none",
                proposal_ref="proposal-c",
                revision=1,
                terms_ref=terms_c,
            ),
        ),
        2: (
            _agency(
                tick=2,
                ordinal=0,
                event_id="e-support-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-sa",
                act="support",
                stance="support",
                proposal_ref="proposal-a",
                revision=1,
            ),
            _agency(
                tick=2,
                ordinal=1,
                event_id="e-oppose-c-by-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-oca",
                act="oppose",
                stance="oppose",
                proposal_ref="proposal-c",
                revision=1,
            ),
            _agency(
                tick=2,
                ordinal=2,
                event_id="e-support-c",
                actor="agent-c",
                recipient="agent-b",
                root="root-sc",
                act="support",
                stance="support",
                proposal_ref="proposal-c",
                revision=1,
            ),
            _agency(
                tick=2,
                ordinal=3,
                event_id="e-oppose-a-by-c",
                actor="agent-c",
                recipient="agent-b",
                root="root-oac",
                act="oppose",
                stance="oppose",
                proposal_ref="proposal-a",
                revision=1,
            ),
        ),
    }
    result = classify_organization_politics(_inputs_from_receipts(by_tick))
    competing = [row for row in result.issues if row.kind == "competing_proposals"]
    assert len(competing) == 1
    assert competing[0].issue_id == derive_politics_issue_id(
        run_id=_RUN,
        organization_id=competing[0].organization_id,
        window_start=0,
        kind="competing_proposals",
        comparison_key=competing[0].comparison_key,
    )
    assert any(row.stance == "support" for row in result.positions)

    # Near miss: amendment of one proposal is not a rival.
    by_tick_amend = {
        1: by_tick[1],
        2: (
            _agency(
                tick=2,
                ordinal=0,
                event_id="e-amend-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-amend",
                act="amend",
                stance="none",
                proposal_ref="proposal-a",
                revision=2,
                terms_ref="v" * 16,
            ),
        ),
        3: by_tick[2],
    }
    # After amend, revision-1 positions are stale; no competition.
    amended = classify_organization_politics(_inputs_from_receipts(by_tick_amend))
    assert [row for row in amended.issues if row.kind == "competing_proposals"] == []


def test_competing_proposals_withdrawal_near_miss() -> None:
    terms_a = "t" * 16
    terms_c = "u" * 16
    by_tick = {
        1: (
            _agency(
                tick=1,
                ordinal=0,
                event_id="e-propose-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-a",
                act="propose",
                stance="none",
                proposal_ref="proposal-a",
                revision=1,
                terms_ref=terms_a,
            ),
            _agency(
                tick=1,
                ordinal=1,
                event_id="e-propose-c",
                actor="agent-c",
                recipient="agent-b",
                root="root-c",
                act="propose",
                stance="none",
                proposal_ref="proposal-c",
                revision=1,
                terms_ref=terms_c,
            ),
        ),
        2: (
            _agency(
                tick=2,
                ordinal=0,
                event_id="e-withdraw-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-w",
                act="withdraw",
                stance="withdraw",
                proposal_ref="proposal-a",
                revision=1,
            ),
        ),
        3: (
            _agency(
                tick=3,
                ordinal=0,
                event_id="e-support-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-sa",
                act="support",
                stance="support",
                proposal_ref="proposal-a",
                revision=1,
            ),
            _agency(
                tick=3,
                ordinal=1,
                event_id="e-oppose-c-by-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-oca",
                act="oppose",
                stance="oppose",
                proposal_ref="proposal-c",
                revision=1,
            ),
            _agency(
                tick=3,
                ordinal=2,
                event_id="e-support-c",
                actor="agent-c",
                recipient="agent-b",
                root="root-sc",
                act="support",
                stance="support",
                proposal_ref="proposal-c",
                revision=1,
            ),
            _agency(
                tick=3,
                ordinal=3,
                event_id="e-oppose-a-by-c",
                actor="agent-c",
                recipient="agent-b",
                root="root-oac",
                act="oppose",
                stance="oppose",
                proposal_ref="proposal-a",
                revision=1,
            ),
        ),
    }
    result = classify_organization_politics(_inputs_from_receipts(by_tick))
    assert [row for row in result.issues if row.kind == "competing_proposals"] == []


def test_role_competition_positive_and_near_miss_without_challenge() -> None:
    by_tick = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-assign-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-as-a",
                act="assign",
                stance="assigned",
                target_ref=_op_ref("agent-a", namespace="target"),
                authority_ref=_ROLE_REF,
            ),
            _operation(
                tick=1,
                ordinal=1,
                event_id="e-assign-b",
                actor="agent-b",
                recipient="agent-a",
                root="root-as-b",
                act="assign",
                stance="assigned",
                target_ref=_op_ref("agent-b", namespace="target"),
                authority_ref=_ROLE_REF,
            ),
            _operation(
                tick=1,
                ordinal=2,
                event_id="e-dispute-c",
                actor="agent-c",
                recipient="agent-a",
                root="root-as-c",
                act="assign",
                stance="disputed",
                target_ref=_op_ref("agent-a", namespace="target"),
                authority_ref=_ROLE_REF,
            ),
        ),
    }
    result = classify_organization_politics(_inputs_from_receipts(by_tick))
    roles = [row for row in result.issues if row.kind == "role_competition"]
    assert len(roles) == 1

    near = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-assign-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-as-a",
                act="assign",
                stance="assigned",
                target_ref=_op_ref("agent-a", namespace="target"),
                authority_ref=_ROLE_REF,
            ),
            _operation(
                tick=1,
                ordinal=1,
                event_id="e-assign-b",
                actor="agent-b",
                recipient="agent-a",
                root="root-as-b",
                act="assign",
                stance="assigned",
                target_ref=_op_ref("agent-b", namespace="target"),
                authority_ref=_ROLE_REF,
            ),
        ),
    }
    miss = classify_organization_politics(_inputs_from_receipts(near))
    assert [row for row in miss.issues if row.kind == "role_competition"] == []


def test_resource_dispute_positive_and_same_speaker_near_miss() -> None:
    by_tick = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-auth",
                actor="agent-a",
                recipient="agent-b",
                root="root-auth",
                act="authorize_control",
                stance="recognized",
                anchor_kind="item",
                anchor_ref=_ITEM_REF,
            ),
            _operation(
                tick=1,
                ordinal=1,
                event_id="e-revoke",
                actor="agent-b",
                recipient="agent-a",
                root="root-rev",
                act="revoke_control",
                stance="former",
                anchor_kind="item",
                anchor_ref=_ITEM_REF,
            ),
        ),
    }
    result = classify_organization_politics(_inputs_from_receipts(by_tick))
    assert len([row for row in result.issues if row.kind == "resource_dispute"]) == 1

    same = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-auth",
                actor="agent-a",
                recipient="agent-b",
                root="root-auth",
                act="authorize_control",
                stance="recognized",
                anchor_kind="item",
                anchor_ref=_ITEM_REF,
            ),
            _operation(
                tick=1,
                ordinal=1,
                event_id="e-revoke",
                actor="agent-a",
                recipient="agent-b",
                root="root-rev",
                act="revoke_control",
                stance="former",
                anchor_kind="item",
                anchor_ref=_ITEM_REF,
            ),
        ),
    }
    miss = classify_organization_politics(_inputs_from_receipts(same))
    assert [row for row in miss.issues if row.kind == "resource_dispute"] == []


def test_succession_dispute_positive_and_death_alone_near_miss() -> None:
    by_tick: dict[int, tuple[_PoliticsReceipt, ...]] = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-incumbent",
                actor="agent-a",
                recipient="agent-b",
                root="root-inc",
                act="assign",
                stance="assigned",
                target_ref=_op_ref("agent-d", namespace="target"),
                authority_ref=_ROLE_REF_B,
            ),
        ),
        2: (_death(tick=2, ordinal=0, event_id="e-death", deceased="agent-d"),),
        3: (
            _operation(
                tick=3,
                ordinal=0,
                event_id="e-succ-a",
                actor="agent-a",
                recipient="agent-b",
                root="root-sa",
                act="assign",
                stance="assigned",
                target_ref=_op_ref("agent-a", namespace="target"),
                authority_ref=_ROLE_REF_B,
            ),
            _operation(
                tick=3,
                ordinal=1,
                event_id="e-succ-c",
                actor="agent-c",
                recipient="agent-b",
                root="root-sc",
                act="assign",
                stance="assigned",
                target_ref=_op_ref("agent-c", namespace="target"),
                authority_ref=_ROLE_REF_B,
            ),
        ),
    }
    result = classify_organization_politics(_inputs_from_receipts(by_tick))
    assert len([row for row in result.issues if row.kind == "succession_dispute"]) == 1

    death_only: dict[int, tuple[_PoliticsReceipt, ...]] = {
        1: by_tick[1],
        2: by_tick[2],
    }
    miss = classify_organization_politics(_inputs_from_receipts(death_only))
    assert [row for row in miss.issues if row.kind == "succession_dispute"] == []


def test_procedural_conflict_positive_and_authority_only_near_miss() -> None:
    by_tick = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-proc-ok",
                actor="agent-a",
                recipient="agent-b",
                root="root-pok",
                act="invoke_procedure",
                stance="recognized",
                anchor_kind="artifact",
                anchor_ref=_PROC_REF,
            ),
            _operation(
                tick=1,
                ordinal=1,
                event_id="e-proc-bad",
                actor="agent-b",
                recipient="agent-a",
                root="root-pbad",
                act="invoke_procedure",
                stance="disputed",
                anchor_kind="artifact",
                anchor_ref=_PROC_REF,
            ),
        ),
    }
    result = classify_organization_politics(_inputs_from_receipts(by_tick))
    assert len([row for row in result.issues if row.kind == "procedural_conflict"]) == 1

    authority_only = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-proc-ok",
                actor="agent-a",
                recipient="agent-b",
                root="root-pok",
                act="invoke_procedure",
                stance="recognized",
                anchor_kind="artifact",
                anchor_ref=_PROC_REF,
                authority_ref=_ROLE_REF,
            ),
            _operation(
                tick=1,
                ordinal=1,
                event_id="e-proc-auth",
                actor="agent-b",
                recipient="agent-a",
                root="root-pauth",
                act="invoke_procedure",
                stance="disputed",
                anchor_kind="unknown",
                anchor_ref=None,
                authority_ref=_ROLE_REF,
            ),
        ),
    }
    miss = classify_organization_politics(_inputs_from_receipts(authority_only))
    assert [row for row in miss.issues if row.kind == "procedural_conflict"] == []


def test_work_limit_returns_report_error_without_partial() -> None:
    by_tick = {
        1: (
            _operation(
                tick=1,
                ordinal=0,
                event_id="e-auth",
                actor="agent-a",
                recipient="agent-b",
                root="root-auth",
                act="authorize_control",
                stance="recognized",
                anchor_kind="item",
                anchor_ref=_ITEM_REF,
            ),
            _operation(
                tick=1,
                ordinal=1,
                event_id="e-revoke",
                actor="agent-b",
                recipient="agent-a",
                root="root-rev",
                act="revoke_control",
                stance="former",
                anchor_kind="item",
                anchor_ref=_ITEM_REF,
            ),
        ),
    }
    result = classify_organization_politics(
        _inputs_from_receipts(by_tick),
        work_budget=0,
    )
    assert result.report_error == "analysis_work_limit"
    assert result.issues == ()
    assert result.positions == ()


def test_mid_window_join_cannot_backfill_attribution() -> None:
    # Opening boundary lacks agent-c as owner contribution; late scope cannot
    # mint a new organization for earlier receipts.
    opening_scope = (
        _scope(owner="agent-a", members=("agent-a", "agent-b")),
        _scope(owner="agent-b", members=("agent-a", "agent-b")),
    )
    late_scope = (
        _scope(owner="agent-a", members=("agent-a", "agent-b", "agent-c")),
        _scope(owner="agent-b", members=("agent-a", "agent-b", "agent-c")),
        _scope(owner="agent-c", members=("agent-a", "agent-b", "agent-c")),
    )
    boundaries: list[OrganizationPoliticsBoundary] = []
    for tick in range(0, ORGANIZATION_POLITICS_WINDOW_TICKS + 1):
        if tick == 0:
            boundaries.append(_boundary(0, scope=opening_scope))
            continue
        receipts: tuple[_PoliticsReceipt, ...] = ()
        if tick - 1 == 1:
            receipts = (
                _operation(
                    tick=1,
                    ordinal=0,
                    event_id="e-auth",
                    actor="agent-c",
                    recipient="agent-a",
                    root="root-late",
                    act="authorize_control",
                    stance="recognized",
                    anchor_kind="item",
                    anchor_ref=_ITEM_REF,
                ),
            )
        scope = late_scope if tick >= 2 else opening_scope
        boundaries.append(_boundary(tick, receipts=receipts, scope=scope))
    result = classify_organization_politics(
        OrganizationPoliticsCalculatorInputs(
            run_id=_RUN,
            boundaries=tuple(boundaries),
            ticks_committed=ORGANIZATION_POLITICS_WINDOW_TICKS,
        )
    )
    assert result.issues == ()


def test_analysis_does_not_import_experiments() -> None:
    import ast
    from pathlib import Path

    import analysis.organization_politics_issues as mod

    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in (
            node.names
            if isinstance(node, ast.Import)
            else [ast.alias(name=node.module or "", asname=None)]
        )
    }
    assert "experiments" not in imported
    assert "CivilizationCollapsed" not in Path(mod.__file__).read_text(
        encoding="utf-8"
    )

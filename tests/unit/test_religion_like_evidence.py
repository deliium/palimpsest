"""Study contract and native adapter coverage for religion-like evidence."""

from __future__ import annotations

from typing import Any

import pytest

from agents.cognition import (
    ConventionBelief,
    ConventionContent,
    ConventionEvidenceChannel,
    ConventionEvidenceItem,
    ConventionLedger,
    ConventionSituation,
    ConventionStatus,
    GroupChannel,
    GroupEvidenceItem,
    GroupLedger,
    GroupMembershipBelief,
    GroupStance,
    GroupStatus,
    InstitutionConcept,
    InstitutionConceptEvidence,
    InstitutionConceptLedger,
    InstitutionConceptStatus,
    InstitutionConceptualization,
    InstitutionEvidenceChannel,
    InstitutionPatternChannel,
    NamingReferentKind,
    NarrativeContent,
    NarrativeEvidenceChannel,
    NarrativeEvidenceItem,
    NarrativeLedger,
    NarrativeOrigin,
    NarrativeStatus,
    NarrativeVariant,
    NormBelief,
    NormContext,
    NormEvidenceChannel,
    NormEvidenceItem,
    NormExpectation,
    NormLedger,
    NormPattern,
    NormStatus,
    OfficeAuthorityBelief,
    OfficeAuthorityKind,
    OfficeConcept,
    OfficeConceptLedger,
    OfficeConceptStatus,
    OfficeEvidence,
    OfficeEvidenceChannel,
    OfficeFunction,
    SymbolicComposition,
    SymbolicCompositionKind,
    SymbolicEvidenceChannel,
    SymbolicEvidenceItem,
    SymbolicLedger,
    SymbolicReferentHypothesis,
    SymbolicStatus,
    composition_evidence_id,
    composition_id,
    convention_belief_id,
    convention_evidence_id,
    group_belief_id,
    institution_concept_id,
    institution_evidence_id,
    narrative_content_fingerprint,
    narrative_evidence_id,
    narrative_variant_id,
    norm_belief_id,
    norm_evidence_id,
    office_concept_id,
    office_evidence_id,
)
from agents.cognition.models import InternalAgentState
from agents.models import AgentId
from simulation.agent_runtime import AgentRuntimeStatus
from simulation.religion_like_evidence import (
    CodedEvidenceRow,
    NativeScanBudget,
    NativeSourceRef,
    OwnerLaneCoverage,
    ReligionLikeBoundary,
    ReligionLikeEvidenceError,
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
    project_religion_like_owner,
)
from simulation.run_control import AgentRuntimeCheckpoint
from world.values import DayPhase

pytestmark = pytest.mark.unit

OWNER = AgentId("alice")
OTHER = AgentId("bob")
_NARRATIVE_CONTENT = NarrativeContent(concepts=("water",))
FINGERPRINT = narrative_content_fingerprint(_NARRATIVE_CONTENT)
_HISTORY_CONTENT = NarrativeContent(concepts=("stone",))
HISTORY_FINGERPRINT = narrative_content_fingerprint(_HISTORY_CONTENT)
ANCHOR = "b" * 16
OFFICE_CONTEXT = "c" * 16
OFFICE_INCEPTION = "d" * 16


def _selector_set() -> tuple[ReligionLikeSelector, ...]:
    return (
        ReligionLikeSelector("myth_a", "myths", (FINGERPRINT,)),
        ReligionLikeSelector(
            "history_a", "historical_narratives", (HISTORY_FINGERPRINT,)
        ),
        ReligionLikeSelector(
            "rite_a",
            "rituals",
            (
                "timed_gathering",
                "wait",
                None,
                "day",
                "none",
                None,
            ),
        ),
        ReligionLikeSelector(
            "symbol_a",
            "symbols",
            ("attributive", "red", "stone", "location"),
        ),
        ReligionLikeSelector(
            "norm_a", "norms", ("return_transfer", "give_back", None, None)
        ),
        ReligionLikeSelector("inst_a", "institutions", (ANCHOR,)),
        ReligionLikeSelector("group_a", "identity", ("we", "alice", "bob")),
        ReligionLikeSelector(
            "office_a",
            "authority_roles",
            ("teaching", OFFICE_CONTEXT, "deference"),
        ),
    )


def _study(
    *,
    selectors: tuple[ReligionLikeSelector, ...] | None = None,
    profiles: tuple[ReligionLikeProfile, ...] | None = None,
) -> ReligionLikeStudy:
    return ReligionLikeStudy(
        selectors=selectors or _selector_set(),
        profiles=profiles
        or (
            ReligionLikeProfile(
                "profile_a",
                ("myth_a", "rite_a", "norm_a", "symbol_a", "group_a"),
                ("myths", "rituals", "norms"),
                3,
                1,
                2,
                ("myths",),
            ),
        ),
    )


def _checkpoint(**kwargs: Any) -> AgentRuntimeCheckpoint:
    return AgentRuntimeCheckpoint(
        agent_id=OWNER,
        status=AgentRuntimeStatus.ACTIVE,
        internal_state=InternalAgentState(owner_id=OWNER),
        last_observation_key=None,
        processed_invocation_count=0,
        finalized_hash_count=0,
        goals=(),
        **kwargs,
    )


def _narrative_ledger(*, repetition: int = 2) -> NarrativeLedger:
    content = _NARRATIVE_CONTENT
    fingerprint = FINGERPRINT
    variant_id = narrative_variant_id(OWNER, fingerprint, 0, "")
    evidence = NarrativeEvidenceItem(
        evidence_id=narrative_evidence_id(
            variant_id, 0, NarrativeEvidenceChannel.OBSERVED, "evt-1"
        ),
        ordinal=0,
        channel=NarrativeEvidenceChannel.OBSERVED,
        lineage_ref="evt-1",
        tick=3,
    )
    variant = NarrativeVariant(
        variant_id=variant_id,
        owner_id=OWNER,
        content=content,
        content_fingerprint=fingerprint,
        origin=NarrativeOrigin.OBSERVED_EVENT,
        status=NarrativeStatus.ACTIVE,
        strength=0.5,
        repetition_count=repetition,
        first_tick=3,
        evidence=(evidence,),
        source_event_id="evt-1",
    )
    history_id = narrative_variant_id(
        OWNER, HISTORY_FINGERPRINT, 0, ""
    )
    history_evidence = NarrativeEvidenceItem(
        evidence_id=narrative_evidence_id(
            history_id, 0, NarrativeEvidenceChannel.OBSERVED, "evt-8"
        ),
        ordinal=0,
        channel=NarrativeEvidenceChannel.OBSERVED,
        lineage_ref="evt-8",
        tick=3,
    )
    history = NarrativeVariant(
        variant_id=history_id,
        owner_id=OWNER,
        content=_HISTORY_CONTENT,
        content_fingerprint=HISTORY_FINGERPRINT,
        origin=NarrativeOrigin.OBSERVED_EVENT,
        status=NarrativeStatus.ACTIVE,
        strength=0.5,
        repetition_count=1,
        first_tick=3,
        evidence=(history_evidence,),
        source_event_id="evt-8",
    )
    return NarrativeLedger(owner_id=OWNER, variants=(variant, history))


def _convention_ledger() -> ConventionLedger:
    content = ConventionContent(
        situation=ConventionSituation.TIMED_GATHERING,
        usual_action="wait",
        day_phase=DayPhase.DAY,
    )
    belief_id = convention_belief_id(OWNER, content)
    observed = ConventionEvidenceItem(
        evidence_id=convention_evidence_id(
            belief_id, 0, ConventionEvidenceChannel.OBSERVED, "evt-2"
        ),
        ordinal=0,
        channel=ConventionEvidenceChannel.OBSERVED,
        lineage_ref="evt-2",
        tick=4,
    )
    remembered = ConventionEvidenceItem(
        evidence_id=convention_evidence_id(
            belief_id, 1, ConventionEvidenceChannel.REMEMBERED, "mem-2"
        ),
        ordinal=1,
        channel=ConventionEvidenceChannel.REMEMBERED,
        lineage_ref="mem-2",
        tick=4,
    )
    belief = ConventionBelief(
        belief_id=belief_id,
        owner_id=OWNER,
        content=content,
        status=ConventionStatus.ACTIVE,
        strength=0.5,
        repetition_count=3,
        first_tick=4,
        last_tick=5,
        evidence=(observed, remembered),
    )
    return ConventionLedger(owner_id=OWNER, beliefs=(belief,))


def _symbolic_ledger() -> SymbolicLedger:
    parts = ("red", "stone")
    composition_id_value = composition_id(
        OWNER, SymbolicCompositionKind.ATTRIBUTIVE, parts
    )
    evidence = SymbolicEvidenceItem(
        evidence_id=composition_evidence_id(
            composition_id_value,
            0,
            SymbolicEvidenceChannel.OBSERVED,
            "evt-3",
        ),
        ordinal=0,
        channel=SymbolicEvidenceChannel.OBSERVED,
        lineage_ref="evt-3",
        tick=5,
    )
    composition = SymbolicComposition(
        composition_id=composition_id_value,
        owner_id=OWNER,
        kind=SymbolicCompositionKind.ATTRIBUTIVE,
        parts=parts,
        referent_hypothesis=SymbolicReferentHypothesis(
            NamingReferentKind.LOCATION, 0.5
        ),
        status=SymbolicStatus.ACTIVE,
        strength=0.6,
        sense_revision=2,
        evidence=(evidence,),
    )
    return SymbolicLedger(owner_id=OWNER, compositions=(composition,))


def _norm_ledger(*, window_until: int | None = None) -> NormLedger:
    context = NormContext(
        pattern=NormPattern.RETURN_TRANSFER, window_until_tick=window_until
    )
    belief_id = norm_belief_id(OWNER, NormPattern.RETURN_TRANSFER)
    evidence = NormEvidenceItem(
        evidence_id=norm_evidence_id(
            belief_id, 0, NormEvidenceChannel.CONFORMING, "evt-4"
        ),
        ordinal=0,
        channel=NormEvidenceChannel.CONFORMING,
        lineage_ref="evt-4",
        tick=5,
    )
    belief = NormBelief(
        belief_id=belief_id,
        owner_id=OWNER,
        pattern=NormPattern.RETURN_TRANSFER,
        expectation=NormExpectation.GIVE_BACK,
        context=context,
        status=NormStatus.ACTIVE,
        confidence=0.7,
        evidence=(evidence,),
    )
    return NormLedger(owner_id=OWNER, beliefs=(belief,))


def _group_ledger() -> GroupLedger:
    belief_id = group_belief_id(OWNER, GroupStance.WE, (OWNER, OTHER))
    evidence = GroupEvidenceItem(
        belief_id=belief_id,
        channel=GroupChannel.ASSISTANCE,
        lineage_ref="evt-5",
        ordinal=0,
        tick=6,
        actor_id=OWNER,
        counterpart_id=OTHER,
    )
    belief = GroupMembershipBelief(
        belief_id=belief_id,
        owner_id=OWNER,
        stance=GroupStance.WE,
        member_ids=(OWNER, OTHER),
        support=0.6,
        social_evidence=True,
        status=GroupStatus.ACTIVE,
        evidence=(evidence,),
    )
    return GroupLedger(owner_id=OWNER, beliefs=(belief,))


def _institution_ledger() -> InstitutionConceptLedger:
    concept_id_value = institution_concept_id(OWNER, (ANCHOR,))
    evidence = InstitutionConceptEvidence(
        evidence_id=institution_evidence_id(
            concept_id_value,
            0,
            InstitutionEvidenceChannel.OBSERVED,
            InstitutionPatternChannel.PROCEDURE_RECURRENCE,
            "evt-6",
        ),
        ordinal=0,
        channel=InstitutionEvidenceChannel.OBSERVED,
        pattern=InstitutionPatternChannel.PROCEDURE_RECURRENCE,
        lineage_ref="evt-6",
        tick=6,
        anchor_digest=ANCHOR,
    )
    concept = InstitutionConcept(
        concept_id=concept_id_value,
        owner_id=OWNER,
        group_key="f" * 64,
        anchor_digests=(ANCHOR,),
        status=InstitutionConceptStatus.RECOGNIZED,
        conceptualization=InstitutionConceptualization.NAMED_USUAL,
        role_recognition=0.4,
        procedure_recurrence=0.5,
        social_expectation=0.4,
        legitimacy_belief=0.3,
        succession_observed=0.0,
        generational_continuity=0.0,
        evidence_count=1,
        first_tick=6,
        last_tick=6,
        evidence=(evidence,),
    )
    return InstitutionConceptLedger(owner_id=OWNER, concepts=(concept,))


def _office_ledger(
    *, status: OfficeConceptStatus = OfficeConceptStatus.RECOGNIZED
) -> OfficeConceptLedger:
    office_id = office_concept_id(OWNER, OFFICE_INCEPTION, 0)
    evidence = OfficeEvidence(
        evidence_id=office_evidence_id(
            office_id, 0, OfficeEvidenceChannel.OBSERVED, "evt-7"
        ),
        ordinal=0,
        channel=OfficeEvidenceChannel.OBSERVED,
        lineage_ref="evt-7",
        root_ref="root-7",
        tick=7,
        context_key=OFFICE_CONTEXT,
        function=OfficeFunction.TEACHING,
    )
    authority = OfficeAuthorityBelief(
        authority_id="e" * 64,
        kind=OfficeAuthorityKind.DEFERENCE,
        context_key=OFFICE_CONTEXT,
        strength=0.5,
        first_tick=7,
        last_tick=7,
        evidence_ids=(evidence.evidence_id,),
    )
    concept = OfficeConcept(
        office_id=office_id,
        owner_id=OWNER,
        function=OfficeFunction.TEACHING,
        context_key=OFFICE_CONTEXT,
        inception_digest=OFFICE_INCEPTION,
        collision_discriminator=0,
        role_signature="f" * 16,
        status=status,
        function_strength=0.5,
        expectation_strength=0.5,
        endorsement_strength=0.2,
        first_tick=7,
        last_tick=7,
        evidence_count=1,
        independent_root_count=1,
        authorities=(authority,),
        evidence=(evidence,),
    )
    return OfficeConceptLedger(owner_id=OWNER, concepts=(concept,))


def test_study_requires_ceremonial_and_social_contrast() -> None:
    selectors = (
        ReligionLikeSelector("myth_a", "myths", (FINGERPRINT,)),
        ReligionLikeSelector(
            "rite_a",
            "rituals",
            ("timed_gathering", "wait", None, "day", "none", None),
        ),
        ReligionLikeSelector(
            "norm_a", "norms", ("return_transfer", "give_back", None, None)
        ),
    )
    with pytest.raises(ReligionLikeEvidenceError):
        ReligionLikeStudy(
            selectors=selectors,
            profiles=(
                ReligionLikeProfile(
                    "pair_only",
                    ("myth_a", "rite_a"),
                    ("myths", "rituals"),
                    2,
                    1,
                    2,
                    ("myths",),
                ),
            ),
        )


def test_study_rejects_dual_narrative_coding_and_unknown_selectors() -> None:
    selectors = (
        ReligionLikeSelector("myth_a", "myths", (FINGERPRINT,)),
        ReligionLikeSelector(
            "history_a", "historical_narratives", (FINGERPRINT,)
        ),
        ReligionLikeSelector(
            "norm_a", "norms", ("return_transfer", "give_back", None, None)
        ),
    )
    with pytest.raises(ReligionLikeEvidenceError):
        ReligionLikeStudy(
            selectors=selectors,
            profiles=(
                ReligionLikeProfile(
                    "dual",
                    ("myth_a", "history_a", "norm_a"),
                    ("myths", "historical_narratives", "norms"),
                    3,
                    1,
                    None,
                    ("myths",),
                ),
            ),
        )
    with pytest.raises(ReligionLikeEvidenceError):
        ReligionLikeStudy(
            selectors=selectors,
            profiles=(
                ReligionLikeProfile(
                    "unknown",
                    ("missing", "norm_a"),
                    ("myths", "norms"),
                    3,
                    1,
                    None,
                    ("myths",),
                ),
            ),
        )


def test_study_digest_is_permutation_stable_and_sensitive() -> None:
    base = _study()
    reordered = ReligionLikeStudy(
        selectors=tuple(reversed(_selector_set())),
        profiles=tuple(reversed(base.profiles)),
    )
    assert reordered.digest == base.digest
    changed = _study(
        selectors=tuple(
            ReligionLikeSelector(
                "norm_a",
                "norms",
                ("return_transfer", "give_back", None, "bob"),
            )
            if item.selector_id == "norm_a"
            else item
            for item in _selector_set()
        ),
    )
    assert changed.digest != base.digest


def test_study_rejects_coercion_and_bad_thresholds() -> None:
    with pytest.raises(ReligionLikeEvidenceError):
        ReligionLikeSelector("myth_a", "myths", (FINGERPRINT, 1))
    with pytest.raises(ReligionLikeEvidenceError):
        ReligionLikeSelector("Myth", "myths", (FINGERPRINT,))
    with pytest.raises(ReligionLikeEvidenceError):
        ReligionLikeProfile(
            "profile_a",
            ("myth_a",),
            ("myths",),
            3,
            True,
            None,
            ("myths",),
        )


def test_all_eight_lanes_project_traceable_rows() -> None:
    study = _study(
        profiles=(
            ReligionLikeProfile(
                "all",
                tuple(selector.selector_id for selector in _selector_set()),
                tuple(selector.lane for selector in _selector_set()),
                8,
                1,
                2,
                ("myths", "symbols", "institutions"),
            ),
        )
    )
    checkpoint = _checkpoint(
        cultural_narratives=_narrative_ledger(),
        social_conventions=_convention_ledger(),
        symbolic_language=_symbolic_ledger(),
        social_norms=_norm_ledger(),
        institution_concepts=_institution_ledger(),
        group_formation=_group_ledger(),
        office_concepts=_office_ledger(),
    )
    projection = project_religion_like_owner(
        checkpoint,
        run_id="run-1",
        owner_id="alice",
        boundary_tick=16,
        study=study,
        budget=NativeScanBudget(),
    )
    assert {entry.lane for entry in projection.coverage} == set(
        study.selected_lanes
    )
    assert all(
        entry.status == "observed_retained" for entry in projection.coverage
    )
    rows = {row.lane: row for row in projection.rows}
    assert rows["myths"].source_ref.native_id
    assert rows["historical_narratives"].source_ref.native_id != (
        rows["myths"].source_ref.native_id
    )
    assert rows["rituals"].observation_witnesses == ((4, "evt-2"),)
    assert rows["rituals"].refs == (("evidence", rows["rituals"].refs[0][1]),)
    assert rows["symbols"].sense_revision == 2
    assert rows["norms"].selector_id == "norm_a"
    assert rows["institutions"].selector_id == "inst_a"
    assert rows["identity"].selector_id == "group_a"
    assert rows["authority_roles"].selector_id == "office_a"


def test_narrative_repetition_and_status_gate_myth_rows() -> None:
    study = _study()
    projection = project_religion_like_owner(
        _checkpoint(cultural_narratives=_narrative_ledger(repetition=1)),
        run_id="run-1",
        owner_id="alice",
        boundary_tick=16,
        study=study,
    )
    assert not [row for row in projection.rows if row.lane == "myths"]
    assert projection.coverage[0].status == "observed_retained"


def test_expired_norm_and_inactive_office_do_not_qualify() -> None:
    study = _study()
    projection = project_religion_like_owner(
        _checkpoint(
            social_norms=_norm_ledger(window_until=2),
            office_concepts=_office_ledger(
                status=OfficeConceptStatus.DISPUTED
            ),
        ),
        run_id="run-1",
        owner_id="alice",
        boundary_tick=16,
        study=study,
    )
    assert not [row for row in projection.rows if row.lane == "norms"]
    assert not [
        row for row in projection.rows if row.lane == "authority_roles"
    ]


def test_absent_ledger_is_unavailable_not_empty() -> None:
    study = _study()
    projection = project_religion_like_owner(
        _checkpoint(),
        run_id="run-1",
        owner_id="alice",
        boundary_tick=16,
        study=study,
    )
    assert projection.rows == ()
    assert {
        entry.lane: entry.status for entry in projection.coverage
    } == {lane: "unavailable" for lane in study.selected_lanes}
    assert all(
        entry.reason_code == "ledger_unavailable"
        for entry in projection.coverage
    )


def test_owner_and_tick_mismatch_fail_closed() -> None:
    study = _study()
    with pytest.raises(ReligionLikeEvidenceError):
        project_religion_like_owner(
            _checkpoint(),
            run_id="run-1",
            owner_id="bob",
            boundary_tick=16,
            study=study,
        )
    with pytest.raises(ReligionLikeEvidenceError):
        project_religion_like_owner(
            _checkpoint(social_conventions=_convention_ledger()),
            run_id="run-1",
            owner_id="alice",
            boundary_tick=3,
            study=study,
        )


def test_pruned_positive_authority_is_partial_but_keeps_resolved_row() -> None:
    from dataclasses import replace

    ledger = _office_ledger()
    concept = ledger.concepts[0]
    authority = concept.authorities[0]
    pruned_authority = replace(
        authority,
        evidence_ids=(authority.evidence_ids[0], "f" * 64),
    )
    pruned_concept = replace(
        concept,
        authorities=(pruned_authority,),
        pruned_evidence_count=1,
    )
    study = _study()
    projection = project_religion_like_owner(
        _checkpoint(
            office_concepts=OfficeConceptLedger(
                owner_id=OWNER, concepts=(pruned_concept,)
            )
        ),
        run_id="run-1",
        owner_id="alice",
        boundary_tick=16,
        study=study,
    )
    authority_coverage = next(
        entry
        for entry in projection.coverage
        if entry.lane == "authority_roles"
    )
    assert authority_coverage.status == "partial_retained"
    assert authority_coverage.reason_code == "native_pruned"
    row = next(
        row for row in projection.rows if row.lane == "authority_roles"
    )
    assert ("evidence", authority.evidence_ids[0]) in row.refs
    assert all("f" * 64 != ref_id for _, ref_id in row.refs)


def test_multiple_recurrence_receipts_project_one_institution_row() -> None:
    from dataclasses import replace

    concept = _institution_ledger().concepts[0]
    first = concept.evidence[0]
    second = replace(
        first,
        ordinal=1,
        evidence_id=institution_evidence_id(
            concept.concept_id,
            1,
            InstitutionEvidenceChannel.OBSERVED,
            InstitutionPatternChannel.PROCEDURE_RECURRENCE,
            "evt-6b",
        ),
        lineage_ref="evt-6b",
    )
    concept = replace(
        concept, evidence=(first, second), evidence_count=2
    )
    projection = project_religion_like_owner(
        _checkpoint(
            institution_concepts=InstitutionConceptLedger(
                owner_id=OWNER, concepts=(concept,)
            )
        ),
        run_id="run-1",
        owner_id="alice",
        boundary_tick=16,
        study=_study(),
    )
    rows = [row for row in projection.rows if row.lane == "institutions"]
    assert len(rows) == 1
    assert {entry for entry in rows[0].refs if entry[0] == "evidence"} == {
        ("evidence", first.evidence_id),
        ("evidence", second.evidence_id),
    }


def test_multiple_authorities_project_one_office_row() -> None:
    from dataclasses import replace

    concept = _office_ledger().concepts[0]
    first = concept.authorities[0]
    second = replace(first, authority_id="a" * 64)
    concept = replace(concept, authorities=(first, second))
    projection = project_religion_like_owner(
        _checkpoint(
            office_concepts=OfficeConceptLedger(
                owner_id=OWNER, concepts=(concept,)
            )
        ),
        run_id="run-1",
        owner_id="alice",
        boundary_tick=16,
        study=_study(),
    )
    rows = [
        row for row in projection.rows if row.lane == "authority_roles"
    ]
    assert len(rows) == 1
    assert {entry for entry in rows[0].refs if entry[0] == "authority"} == {
        ("authority", first.authority_id),
        ("authority", second.authority_id),
    }


def test_observation_witnesses_are_ritual_only() -> None:
    with pytest.raises(ReligionLikeEvidenceError):
        CodedEvidenceRow(
            owner_id="alice",
            lane="myths",
            selector_id="myth_a",
            source_ref=NativeSourceRef(
                run_id="run-1",
                owner_id="alice",
                source_kind="narrative",
                native_id="variant-1",
            ),
            observation_witnesses=((1, "evt-1"),),
        )


def test_boundary_keeps_owner_local_rows_with_same_native_id() -> None:
    rows = tuple(
        CodedEvidenceRow(
            owner_id=owner,
            lane="norms",
            selector_id="norm_a",
            source_ref=NativeSourceRef(
                run_id="run-1",
                owner_id=owner,
                source_kind="norm",
                native_id="shared-native",
            ),
        )
        for owner in ("alice", "bob")
    )
    coverage = tuple(
        OwnerLaneCoverage(
            owner_id=owner, lane="norms", status="observed_retained"
        )
        for owner in ("alice", "bob")
    )
    boundary = ReligionLikeBoundary(
        run_id="run-1",
        boundary_tick=8,
        revision=1,
        study_digest="a" * 64,
        living_owners=("alice", "bob"),
        rows=rows,
        coverage=coverage,
    )
    assert len(boundary.rows) == 2


def test_boundary_charge_counts_nested_refs() -> None:
    row = CodedEvidenceRow(
        owner_id="alice",
        lane="symbols",
        selector_id="symbol_a",
        source_ref=NativeSourceRef(
            run_id="run-1",
            owner_id="alice",
            source_kind="symbolic_composition",
            native_id="native-1",
        ),
        refs=(("evidence", "ev-1"),),
        sense_revision=1,
    )
    boundary = ReligionLikeBoundary(
        run_id="run-1",
        boundary_tick=8,
        revision=1,
        study_digest="a" * 64,
        living_owners=("alice",),
        rows=(row,),
        coverage=(
            OwnerLaneCoverage(
                owner_id="alice", lane="symbols", status="observed_retained"
            ),
        ),
    )
    units, encoded = boundary.capture_charge()
    assert units == 5
    assert encoded > 0

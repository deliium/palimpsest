# mypy: ignore-errors
"""Organization-politics controlled mechanism and capture noninterference."""

from __future__ import annotations

import hashlib
from dataclasses import replace

import pytest

from agents.cognition import (
    OrganizationAgencyAct,
    OrganizationAgencyClaim,
    OrganizationAgencyEffect,
    OrganizationConcept,
    OrganizationConceptLedger,
    OrganizationConceptualization,
    OrganizationEvidenceChannel,
    OrganizationIdentityBelief,
    OrganizationIdentityStance,
    OrganizationLineageKind,
    OrganizationLineageRecord,
    OrganizationMemberBelief,
    OrganizationMembershipBasis,
    OrganizationMembershipStatus,
    OrganizationOperationAct,
    OrganizationOperationClaim,
    OrganizationOperationDomain,
    OrganizationProcedureBelief,
    OrganizationProcedureKind,
    OrganizationRecordBelief,
    OrganizationRecordKind,
    OrganizationResourceBelief,
    OrganizationResourceKind,
    OrganizationRoleBelief,
    OrganizationStatus,
    OrganizationTemporalScope,
    office_concept_id,
    office_inception_digest,
    office_role_signature,
    organization_agency_claim_relation,
    organization_agency_ref,
    organization_concept_id,
    organization_lineage_id,
    organization_operation_claim_relation,
    organization_operation_ref,
)
from agents.cognition.models import InternalAgentState
from agents.cognition.offices import (
    OfficeConcept,
    OfficeConceptLedger,
    OfficeConceptStatus,
    OfficeFunction,
)
from agents.models import AgentId
from analysis.organization_politics_report import encode_organization_politics_report
from experiments.catalog import (
    base_runner_config_from_scenario,
    experiment_scientific_institutions,
)
from experiments.organization_politics_capture import (
    run_with_organization_politics_capture,
)
from simulation.agent_runtime import AgentRuntimeStatus
from simulation.models import RunId
from simulation.run_control import AgentRuntimeCheckpoint
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    ImaginationMode,
    MortalityMode,
    OfficeSuccessionMode,
    RunnerStopPolicy,
    SimulationRunnerConfig,
    V4CapabilityFlags,
    WorldScenarioSpec,
)
from tests.physical_helpers import make_item, stressed_body
from tests.simulation_helpers import make_location, make_weather
from tests.unit.test_scientific_institutions_scenario import _base
from world.actions import Attack, Help, Talk, Wait
from world.communications import origin_utterance
from world.events import Died, Helped, Talked
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import PhysicalRules, default_physical_rules

pytestmark = pytest.mark.unit

_RUN = "run-org-politics-e2e"
_MEMBERS = ("agent-a", "agent-b", "agent-c", "agent-d")
_OWNERS = ("agent-a", "agent-b")
_DIGEST = hashlib.sha256(b"organization-politics-e2e").hexdigest()
_CTX_ROLE = "a" * 16
_CTX_SUCC = "b" * 16
_PROC_ANCHOR = "proc-record-1"
_ITEM_ID = "item-grain-1"
_PROPOSAL_A = organization_agency_ref("proposal-a", namespace="proposal")
_PROPOSAL_C = organization_agency_ref("proposal-c", namespace="proposal")
_TERMS_A = organization_agency_ref("terms-a", namespace="terms")
_TERMS_C = organization_agency_ref("terms-c", namespace="terms")
_PROC_AGENCY = organization_agency_ref(_PROC_ANCHOR, namespace="procedure")
_PROC_OP = organization_operation_ref(_PROC_ANCHOR, namespace="anchor")
_ITEM_OP = organization_operation_ref(_ITEM_ID, namespace="anchor")


def _combined_config(*, max_ticks: int = 96) -> SimulationRunnerConfig:
    definition = experiment_scientific_institutions(_base(), max_ticks=max_ticks)
    conditions = {
        condition.condition_id: condition.runner_config
        for condition in definition.conditions
    }
    return conditions["institutions-combined-v56"]


def _history_fingerprint(runner: SimulationRunner) -> tuple[tuple[str, str, int], ...]:
    events = tuple(runner.engine.export_events().events)
    return tuple(
        (event.event_id.value, type(event.details).__name__, event.tick)
        for event in events
    )


def _quiet_rules() -> PhysicalRules:
    base = default_physical_rules()
    return replace(
        base,
        metabolism_hunger=0.0,
        metabolism_thirst=0.0,
        metabolism_fatigue=0.0,
        hunger_damage=0.0,
        thirst_damage=0.0,
        fatigue_damage=0.0,
        exposure_damage=0.0,
        help_health_gain=10.0,
        attack_hit_probability=1.0,
        attack_damage_min=50,
        attack_damage_max_exclusive=51,
    )


def _mechanism_config(*, max_ticks: int = 32) -> SimulationRunnerConfig:
    location = make_location(body_capacity=8, item_capacity=16)
    bodies = (
        stressed_body("body-a", health=50.0, hunger=0.0, thirst=0.0, fatigue=0.0),
        stressed_body("body-b", health=50.0, hunger=0.0, thirst=0.0, fatigue=0.0),
        stressed_body("body-c", health=100.0, hunger=0.0, thirst=0.0, fatigue=0.0),
        stressed_body("body-d", health=1.0, hunger=0.0, thirst=0.0, fatigue=0.0),
    )
    plain_agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(f"agent-{suffix}"),
            entity_id=EntityId(f"body-{suffix}"),
            cognition=AgentCognitionSpec(
                agent_id=AgentId(f"agent-{suffix}"),
                imagination_mode=ImaginationMode.DISABLED,
            ),
        )
        for suffix in ("a", "b", "c", "d")
    )
    office_agents = tuple(
        replace(
            agent,
            cognition=replace(
                agent.cognition,
                office_succession_mode=OfficeSuccessionMode.DETERMINISTIC,
            ),
        )
        for agent in plain_agents
    )
    base = base_runner_config_from_scenario(
        seed=41,
        stochastic_identity="cmp-v4-organization-politics-e2e",
        scenario=WorldScenarioSpec(
            world_id=WorldId("world-v4-organization-politics-e2e"),
            revision=WorldRevision(0),
            physical_rules=_quiet_rules(),
            locations=(location,),
            bodies=bodies,
            items=(make_item(_ITEM_ID, name="Grain", location_id="loc-1"),),
            weather=(make_weather(),),
        ),
        agents=plain_agents,
        max_ticks=max_ticks,
    )
    return replace(
        base,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        agents=office_agents,
        # ENABLED so attacks remain lethal; scenario rules already zero metabolism.
        mortality_mode=MortalityMode.ENABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks,
            stop_on_all_agents_terminal=False,
        ),
        v4_capability_flags=V4CapabilityFlags(organizations=True),
    )


def _office_pair(owner: AgentId) -> tuple[OfficeConcept, OfficeConcept]:
    inception_role = office_inception_digest(
        OfficeFunction.COORDINATION, _CTX_ROLE, "role-lineage"
    )
    inception_succ = office_inception_digest(
        OfficeFunction.HELP, _CTX_SUCC, "succ-lineage"
    )
    role = OfficeConcept(
        office_id=office_concept_id(owner, inception_role, 0),
        owner_id=owner,
        function=OfficeFunction.COORDINATION,
        context_key=_CTX_ROLE,
        inception_digest=inception_role,
        collision_discriminator=0,
        role_signature=office_role_signature(
            OfficeFunction.COORDINATION, _CTX_ROLE, ()
        ),
        status=OfficeConceptStatus.RECOGNIZED,
        function_strength=0.8,
        expectation_strength=0.7,
        endorsement_strength=0.7,
        first_tick=0,
        last_tick=64,
        evidence_count=4,
        independent_root_count=2,
    )
    succ = OfficeConcept(
        office_id=office_concept_id(owner, inception_succ, 0),
        owner_id=owner,
        function=OfficeFunction.HELP,
        context_key=_CTX_SUCC,
        inception_digest=inception_succ,
        collision_discriminator=0,
        role_signature=office_role_signature(OfficeFunction.HELP, _CTX_SUCC, ()),
        status=OfficeConceptStatus.RECOGNIZED,
        function_strength=0.8,
        expectation_strength=0.7,
        endorsement_strength=0.7,
        first_tick=0,
        last_tick=64,
        evidence_count=4,
        independent_root_count=2,
    )
    return role, succ


def _concept_ledger(owner: AgentId, role: OfficeConcept, succ: OfficeConcept):
    organization_id = organization_concept_id(
        owner.value, 0, _MEMBERS, (_PROC_ANCHOR, _ITEM_ID)
    )
    lineage = OrganizationLineageRecord(
        lineage_id=organization_lineage_id(
            owner.value, "emerged", 0, (organization_id,), (organization_id,)
        ),
        kind=OrganizationLineageKind.EMERGED,
        tick=0,
        from_ids=(organization_id,),
        to_ids=(organization_id,),
        evidence_digest=_DIGEST,
    )
    members = tuple(
        OrganizationMemberBelief(
            member_id=member_id,
            status=OrganizationMembershipStatus.EXPLICIT,
            basis=OrganizationMembershipBasis.PARTICIPATION,
            temporal_scope=OrganizationTemporalScope.ONGOING,
            first_tick=0,
            last_tick=64,
            strength=0.8,
            channels=(OrganizationEvidenceChannel.OBSERVED,),
            independently_evidenced=True,
        )
        for member_id in _MEMBERS
    )
    concept = OrganizationConcept(
        organization_id=organization_id,
        owner_id=owner,
        creation_tick=0,
        inception_digest=_DIGEST,
        status=OrganizationStatus.RECOGNIZED,
        temporal_scope=OrganizationTemporalScope.ONGOING,
        strength=0.8,
        member_evidence_count=4,
        structural_channel_count=4,
        first_tick=0,
        last_tick=64,
        members=members,
        roles=tuple(
            sorted(
                (
                    OrganizationRoleBelief(
                        office_id=role.office_id,
                        function=OfficeFunction.COORDINATION.value,
                        context_key=_CTX_ROLE,
                        occupant_ids=(),
                        status=OrganizationStatus.RECOGNIZED,
                        first_tick=0,
                        last_tick=64,
                    ),
                    OrganizationRoleBelief(
                        office_id=succ.office_id,
                        function=OfficeFunction.HELP.value,
                        context_key=_CTX_SUCC,
                        occupant_ids=(),
                        status=OrganizationStatus.RECOGNIZED,
                        first_tick=0,
                        last_tick=64,
                    ),
                ),
                key=lambda item: item.office_id,
            )
        ),
        procedures=(
            OrganizationProcedureBelief(
                procedure_kind=OrganizationProcedureKind.INSTITUTION_CONCEPT,
                anchor_id=_PROC_ANCHOR,
                recurrence=2,
                status=OrganizationStatus.RECOGNIZED,
                first_tick=0,
                last_tick=64,
            ),
        ),
        records=(
            OrganizationRecordBelief(
                record_kind=OrganizationRecordKind.ARTIFACT,
                anchor_id=_PROC_ANCHOR,
                integrity=1.0,
                custody_belief="claimed",
                first_tick=0,
                last_tick=64,
            ),
        ),
        resources=(
            OrganizationResourceBelief(
                resource_kind=OrganizationResourceKind.ARTIFACT,
                anchor_id=_ITEM_ID,
                access_belief="shared_use",
                first_tick=0,
                last_tick=64,
            ),
        ),
        identities=(
            OrganizationIdentityBelief(
                label_token="politics-circle",
                conceptualization=OrganizationConceptualization.NAMED_CUSTOM,
                stance=OrganizationIdentityStance.MEMBER,
                first_tick=0,
                last_tick=64,
            ),
        ),
        lineage=(lineage,),
    )
    return OrganizationConceptLedger(owner_id=owner, concepts=(concept,))


def _seed_owner_scope(runner: SimulationRunner) -> None:
    for runtime in runner.runtimes:
        if runtime.status is AgentRuntimeStatus.CREATED:
            runtime.start()
        owner = runtime.agent_id
        if owner.value not in _OWNERS:
            continue
        role, succ = _office_pair(owner)
        checkpoint = AgentRuntimeCheckpoint(
            agent_id=owner,
            status=AgentRuntimeStatus.ACTIVE,
            internal_state=InternalAgentState(owner_id=owner),
            last_observation_key=None,
            processed_invocation_count=0,
            finalized_hash_count=0,
            goals=(),
            organization_concepts=_concept_ledger(owner, role, succ),
            office_concepts=OfficeConceptLedger(
                owner_id=owner, concepts=(role, succ)
            ),
        )
        runtime.restore_runtime_checkpoint(checkpoint)


def _talk(
    *,
    speaker: str,
    recipient: str,
    communication_id: str,
    relations: tuple,
) -> Talk:
    return Talk(
        recipient_id=EntityId(recipient),
        utterance=origin_utterance(
            text="claim",
            speaker_id=EntityId(speaker),
            communication_id=communication_id,
            relations=relations,
        ),
    )


def _agency_talk(
    *,
    speaker: str,
    recipient: str,
    communication_id: str,
    claim: OrganizationAgencyClaim,
) -> Talk:
    return _talk(
        speaker=speaker,
        recipient=recipient,
        communication_id=communication_id,
        relations=(organization_agency_claim_relation(claim),),
    )


def _operation_talk(
    *,
    speaker: str,
    recipient: str,
    communication_id: str,
    claim: OrganizationOperationClaim,
) -> Talk:
    return _talk(
        speaker=speaker,
        recipient=recipient,
        communication_id=communication_id,
        relations=(organization_operation_claim_relation(claim),),
    )


def _role_sig_ref(function: OfficeFunction, context: str) -> str:
    return organization_operation_ref(
        office_role_signature(function, context, ()),
        namespace="role_signature",
    )


def _person_target(agent_id: str) -> str:
    return organization_operation_ref(agent_id, namespace="target")


class _MechanismArbiter:
    """Finite schedule for one measured window of disagreement + alliance."""

    def __init__(self, *, include_help: bool = True, include_positions: bool = True):
        self._include_help = include_help
        self._include_positions = include_positions
        role_ref = _role_sig_ref(OfficeFunction.COORDINATION, _CTX_ROLE)
        succ_ref = _role_sig_ref(OfficeFunction.HELP, _CTX_SUCC)
        schedule: dict[tuple[int, str], object] = {
            (0, "agent-a"): _agency_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-propose-a",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.PROPOSE,
                    proposal_ref=_PROPOSAL_A,
                    revision=1,
                    domain=OrganizationOperationDomain.PROCEDURE_ACTION,
                    effect=OrganizationAgencyEffect.NONE,
                    procedure_ref=_PROC_AGENCY,
                    terms_ref=_TERMS_A,
                ),
            ),
            (0, "agent-c"): _agency_talk(
                speaker="body-c",
                recipient="body-b",
                communication_id="comm-propose-c",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.PROPOSE,
                    proposal_ref=_PROPOSAL_C,
                    revision=1,
                    domain=OrganizationOperationDomain.PROCEDURE_ACTION,
                    effect=OrganizationAgencyEffect.NONE,
                    procedure_ref=_PROC_AGENCY,
                    terms_ref=_TERMS_C,
                ),
            ),
            (1, "agent-a"): _agency_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-support-a",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.SUPPORT,
                    proposal_ref=_PROPOSAL_A,
                    revision=1,
                    stance="support",
                ),
            ),
            (2, "agent-a"): _agency_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-oppose-c-by-a",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.OPPOSE,
                    proposal_ref=_PROPOSAL_C,
                    revision=1,
                    stance="oppose",
                ),
            ),
            (3, "agent-c"): _agency_talk(
                speaker="body-c",
                recipient="body-b",
                communication_id="comm-support-c",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.SUPPORT,
                    proposal_ref=_PROPOSAL_C,
                    revision=1,
                    stance="support",
                ),
            ),
            (4, "agent-c"): _agency_talk(
                speaker="body-c",
                recipient="body-b",
                communication_id="comm-oppose-a-by-c",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.OPPOSE,
                    proposal_ref=_PROPOSAL_A,
                    revision=1,
                    stance="oppose",
                ),
            ),
            (7, "agent-a"): _operation_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-assign-a-role",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.ASSIGN,
                    stance="assigned",
                    target_ref=_person_target("agent-a"),
                    authority_ref=role_ref,
                ),
            ),
            (7, "agent-b"): _operation_talk(
                speaker="body-b",
                recipient="body-a",
                communication_id="comm-assign-b-role",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.ASSIGN,
                    stance="assigned",
                    target_ref=_person_target("agent-b"),
                    authority_ref=role_ref,
                ),
            ),
            (7, "agent-c"): _operation_talk(
                speaker="body-c",
                recipient="body-a",
                communication_id="comm-dispute-role",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.ASSIGN,
                    stance="disputed",
                    target_ref=_person_target("agent-a"),
                    authority_ref=role_ref,
                ),
            ),
            (8, "agent-a"): _operation_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-assign-d",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.ASSIGN,
                    stance="assigned",
                    target_ref=_person_target("agent-d"),
                    authority_ref=succ_ref,
                ),
            ),
            (9, "agent-c"): Attack(target_id=EntityId("body-d")),
            (10, "agent-a"): _operation_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-succ-a",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.ASSIGN,
                    stance="assigned",
                    target_ref=_person_target("agent-a"),
                    authority_ref=succ_ref,
                ),
            ),
            (10, "agent-c"): _operation_talk(
                speaker="body-c",
                recipient="body-b",
                communication_id="comm-succ-c",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.ASSIGN,
                    stance="assigned",
                    target_ref=_person_target("agent-c"),
                    authority_ref=succ_ref,
                ),
            ),
            (11, "agent-a"): _operation_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-auth-item",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.AUTHORIZE_CONTROL,
                    stance="recognized",
                    anchor_kind="item",
                    anchor_ref=_ITEM_OP,
                ),
            ),
            (11, "agent-b"): _operation_talk(
                speaker="body-b",
                recipient="body-a",
                communication_id="comm-revoke-item",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.REVOKE_CONTROL,
                    stance="former",
                    anchor_kind="item",
                    anchor_ref=_ITEM_OP,
                ),
            ),
            (12, "agent-a"): _operation_talk(
                speaker="body-a",
                recipient="body-b",
                communication_id="comm-proc-ok",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.INVOKE_PROCEDURE,
                    stance="recognized",
                    anchor_kind="artifact",
                    anchor_ref=_PROC_OP,
                ),
            ),
            (12, "agent-b"): _operation_talk(
                speaker="body-b",
                recipient="body-a",
                communication_id="comm-proc-bad",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.INVOKE_PROCEDURE,
                    stance="disputed",
                    anchor_kind="artifact",
                    anchor_ref=_PROC_OP,
                ),
            ),
        }
        if include_positions:
            schedule[(5, "agent-b")] = _agency_talk(
                speaker="body-b",
                recipient="body-a",
                communication_id="comm-support-a-by-b",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.SUPPORT,
                    proposal_ref=_PROPOSAL_A,
                    revision=1,
                    stance="support",
                ),
            )
            schedule[(6, "agent-b")] = _agency_talk(
                speaker="body-b",
                recipient="body-a",
                communication_id="comm-oppose-c-by-b",
                claim=OrganizationAgencyClaim(
                    act=OrganizationAgencyAct.OPPOSE,
                    proposal_ref=_PROPOSAL_C,
                    revision=1,
                    stance="oppose",
                ),
            )
        if include_help:
            schedule[(13, "agent-a")] = Help(target_id=EntityId("body-b"))
            schedule[(14, "agent-b")] = Help(target_id=EntityId("body-a"))
        self._schedule = schedule

    def maybe_replace(self, *, tick, agent_id, proposed_command):
        del proposed_command
        command = self._schedule.get((tick, agent_id.value))
        if command is not None:
            return command
        return Wait()


def _preserve_seeded_offices(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep test-seeded office/org ledgers stable for the measured window.

    Office and organization updates otherwise drop seeded role links or rebuild
    lineage in ways that abort the controlled mechanism before capture seals.
    """

    import agents.cognition.offices as office_mod
    import agents.cognition.organization_concepts as organization_mod

    original_office = office_mod.apply_office_concept_update
    original_org = organization_mod.apply_organization_concept_update

    def _keep_office_previous(*args, **kwargs):
        previous = kwargs.get("previous")
        if previous is None and len(args) >= 3:
            previous = args[2]
        if previous is not None and getattr(previous, "concepts", ()):
            return previous
        return original_office(*args, **kwargs)

    def _keep_org_previous(*args, **kwargs):
        del args
        prior = kwargs.get("prior")
        if prior is not None and getattr(prior, "concepts", ()):
            return prior
        return original_org(**kwargs)

    monkeypatch.setattr(
        office_mod, "apply_office_concept_update", _keep_office_previous
    )
    monkeypatch.setattr(
        organization_mod, "apply_organization_concept_update", _keep_org_previous
    )


async def _run_mechanism(
    *,
    run_id: str,
    include_help: bool = True,
    include_positions: bool = True,
    monkeypatch: pytest.MonkeyPatch | None = None,
):
    if monkeypatch is not None:
        _preserve_seeded_offices(monkeypatch)
    config = _mechanism_config()
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(run_id),
        factories=RunnerDependencyFactories(),
    )
    _seed_owner_scope(runner)
    runner.set_intervention_arbiter(
        _MechanismArbiter(
            include_help=include_help, include_positions=include_positions
        )
    )
    async with runner:
        captured = await run_with_organization_politics_capture(runner, capture=True)
        events = tuple(runner.engine.export_events().events)
    return captured, events


def _issue_kinds(report) -> set[str]:
    return {
        issue["kind"]
        for window in report.windows
        for issue in window.issues
    }


def _pattern_actor_sets(report) -> list[tuple[str, ...]]:
    return [
        tuple(pattern["actor_ids"])
        for window in report.windows
        for pattern in window.patterns
    ]


def _assert_no_party_fields(report) -> None:
    encoded = encode_organization_politics_report(report)
    text = encoded.decode("utf-8")
    assert '"party"' not in text
    assert "faction_score" not in text
    assert "water-carriers" not in text
    assert "politics-circle" not in text


@pytest.mark.asyncio
async def test_controlled_mechanism_five_kinds_and_faction_pattern(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured, events = await _run_mechanism(
        run_id=_RUN + "-full", monkeypatch=monkeypatch
    )
    assert captured.status == "available"
    assert captured.report is not None
    assert captured.result.ticks_committed == 32

    talked = [event for event in events if type(event.details) is Talked]
    helped = [event for event in events if type(event.details) is Helped]
    died = [event for event in events if type(event.details) is Died]
    assert talked

    def _has_subject(event: object, subject: str) -> bool:
        relations = event.details.utterance.content.relations
        return any(relation.subject == subject for relation in relations)

    assert any(_has_subject(event, "org_ca_v1") for event in talked)
    assert any(_has_subject(event, "org_op_v1") for event in talked)
    assert helped
    assert all(
        event.details.health_delta is not None and event.details.health_delta > 0
        for event in helped
    )
    assert died

    kinds = _issue_kinds(captured.report)
    assert kinds == {
        "competing_proposals",
        "role_competition",
        "resource_dispute",
        "succession_dispute",
        "procedural_conflict",
    }
    patterns = _pattern_actor_sets(captured.report)
    assert ("agent-a", "agent-b") in patterns
    _assert_no_party_fields(captured.report)


@pytest.mark.asyncio
async def test_faction_twins_lose_pattern_without_help_or_positions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full, _ = await _run_mechanism(
        run_id=_RUN + "-twin-full", monkeypatch=monkeypatch
    )
    no_help, _ = await _run_mechanism(
        run_id=_RUN + "-twin-no-help",
        include_help=False,
        monkeypatch=monkeypatch,
    )
    no_pos, _ = await _run_mechanism(
        run_id=_RUN + "-twin-no-pos",
        include_positions=False,
        monkeypatch=monkeypatch,
    )
    assert full.status == "available" and full.report is not None
    assert ("agent-a", "agent-b") in _pattern_actor_sets(full.report)
    assert no_help.status == "available" and no_help.report is not None
    assert ("agent-a", "agent-b") not in _pattern_actor_sets(no_help.report)
    assert no_pos.status == "available" and no_pos.report is not None
    assert ("agent-a", "agent-b") not in _pattern_actor_sets(no_pos.report)


@pytest.mark.asyncio
async def test_authority_only_procedure_negative_twin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _preserve_seeded_offices(monkeypatch)

    class _AuthorityOnly(_MechanismArbiter):
        def __init__(self) -> None:
            super().__init__()
            role_ref = _role_sig_ref(OfficeFunction.COORDINATION, _CTX_ROLE)
            self._schedule[(12, "agent-b")] = _operation_talk(
                speaker="body-b",
                recipient="body-a",
                communication_id="comm-proc-auth-only",
                claim=OrganizationOperationClaim(
                    act=OrganizationOperationAct.INVOKE_PROCEDURE,
                    stance="disputed",
                    authority_ref=role_ref,
                ),
            )

    config = _mechanism_config()
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-auth-only"),
        factories=RunnerDependencyFactories(),
    )
    _seed_owner_scope(runner)
    runner.set_intervention_arbiter(_AuthorityOnly())
    async with runner:
        captured = await run_with_organization_politics_capture(runner, capture=True)
    assert captured.status == "available"
    assert captured.report is not None
    kinds = _issue_kinds(captured.report)
    assert "procedural_conflict" not in kinds


@pytest.mark.asyncio
async def test_institutions_combined_capture_off_on_parity_and_twins() -> None:
    config = _combined_config()
    run_id = RunId(_RUN + "-inet")

    off_runner = await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=RunnerDependencyFactories(),
    )
    async with off_runner:
        off = await run_with_organization_politics_capture(off_runner, capture=False)
        off_fp = _history_fingerprint(off_runner)
    assert off.status == "disabled"
    assert off.report is None

    on_runner = await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=RunnerDependencyFactories(),
    )
    async with on_runner:
        on = await run_with_organization_politics_capture(on_runner, capture=True)
        on_fp = _history_fingerprint(on_runner)
    assert on.status == "available"
    assert on.report is not None
    assert on.result.ticks_committed == off.result.ticks_committed == 96
    assert on.result.stop_reason == off.result.stop_reason
    assert on.result.objective_state_hash == off.result.objective_state_hash
    assert on.result.cognition_counters == off.result.cognition_counters
    assert on_fp == off_fp

    twin_runner = await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=RunnerDependencyFactories(),
    )
    async with twin_runner:
        twin = await run_with_organization_politics_capture(twin_runner, capture=True)
    assert twin.status == "available"
    assert twin.report is not None
    assert encode_organization_politics_report(twin.report) == (
        encode_organization_politics_report(on.report)
    )
    assert twin.result.objective_state_hash == on.result.objective_state_hash


@pytest.mark.asyncio
async def test_no_organization_baseline_preserves_execution() -> None:
    base = _mechanism_config(max_ticks=32)
    config = replace(
        base,
        v4_capability_flags=V4CapabilityFlags(organizations=False),
        agents=tuple(
            replace(
                agent,
                cognition=replace(
                    agent.cognition,
                    office_succession_mode=OfficeSuccessionMode.DISABLED,
                    imagination_mode=ImaginationMode.DISABLED,
                ),
            )
            for agent in base.agents
        ),
    )
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-no-org"),
        factories=RunnerDependencyFactories(),
    )
    async with runner:
        captured = await run_with_organization_politics_capture(runner, capture=True)
    assert captured.status == "unsupported"
    assert captured.reason_code == "organizations_required"
    assert captured.report is None
    assert captured.result.ticks_committed == 32


@pytest.mark.asyncio
async def test_induced_report_failure_preserves_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _preserve_seeded_offices(monkeypatch)
    config = _mechanism_config(max_ticks=32)
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId(_RUN + "-report-fail"),
        factories=RunnerDependencyFactories(),
    )
    _seed_owner_scope(runner)
    runner.set_intervention_arbiter(_MechanismArbiter())

    def _boom(*args, **kwargs):
        raise RuntimeError("encode_failed")

    monkeypatch.setattr(
        "analysis.organization_politics_report.build_organization_politics_report",
        _boom,
    )
    async with runner:
        captured = await run_with_organization_politics_capture(runner, capture=True)
        fp = _history_fingerprint(runner)
    assert captured.status == "report_error"
    assert captured.reason_code == "report_failed"
    assert captured.report is None
    assert captured.result.ticks_committed == 32
    assert fp  # committed history still present

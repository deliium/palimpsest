# mypy: ignore-errors
"""Organization-politics report codec and composition tests."""

from __future__ import annotations

import json

import pytest

from analysis.organization_politics_factions import (
    PoliticsAttributedHelp,
    PoliticsPairWitnessRow,
    PoliticsPatternRow,
    derive_politics_pattern_id,
)
from analysis.organization_politics_issues import (
    ORGANIZATION_POLITICS_WINDOW_TICKS,
    OrganizationPoliticsCalculatorInputs,
    OrganizationPoliticsClassification,
    PoliticsCoverageRow,
    PoliticsIssueRow,
    PoliticsPositionRow,
    adapt_politics_boundaries,
    derive_politics_issue_id,
)
from analysis.organization_politics_report import (
    MAX_ORGANIZATION_POLITICS_PATTERN_PEOPLE,
    MAX_ORGANIZATION_POLITICS_REPORT_BYTES,
    MAX_ORGANIZATION_POLITICS_REPORT_WINDOWS,
    ORGANIZATION_POLITICS_POLICY_VERSION,
    ORGANIZATION_POLITICS_REPORT_SCHEMA,
    OrganizationPoliticsReport,
    OrganizationPoliticsReportCodecError,
    OrganizationPoliticsReportWindow,
    build_organization_politics_report,
    decode_organization_politics_report,
    encode_organization_politics_report,
)
from simulation.organization_politics_evidence import (
    OrganizationPoliticsBoundary,
    OrganizationPoliticsReceiptBatch,
    PoliticsAgencyDeclarationReceipt,
    PoliticsBenefitReceipt,
    PoliticsDeathReceipt,
    PoliticsOperationDeclarationReceipt,
    PoliticsRegistrationRow,
    PoliticsScopeRow,
)

pytestmark = pytest.mark.unit

_RUN = "run-politics-report"
_ORG = "org-aaaaaaaaaaaaaaaa"
_WINDOW = 0


def _regs() -> tuple[PoliticsRegistrationRow, ...]:
    return tuple(
        PoliticsRegistrationRow(
            entity_id=f"body-{suffix}",
            agent_id=f"agent-{suffix}",
            living=True,
        )
        for suffix in ("a", "b", "c")
    )


def _scope() -> PoliticsScopeRow:
    return PoliticsScopeRow(
        owner_agent_id="agent-a",
        concept_id="concept-1",
        status="recognized",
        first_tick=0,
        last_tick=64,
        member_ids=("agent-a", "agent-b", "agent-c"),
        label_token_digest=None,
        role_office_ids=(),
        procedure_anchor_refs=(),
        physical_target_refs=(),
        structural_signature="sig-org-1",
    )


def _boundary(tick: int, *, receipts: tuple = ()) -> OrganizationPoliticsBoundary:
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
    return OrganizationPoliticsBoundary(
        run_id=_RUN,
        boundary_tick=tick,
        revision=tick,
        registrations=_regs(),
        scope_rows=(_scope(),),
        offices=(),
        batch=batch,
    )


def _agency(
    *,
    tick: int,
    event_id: str,
    actor: str,
    ordinal: int = 0,
) -> PoliticsAgencyDeclarationReceipt:
    return PoliticsAgencyDeclarationReceipt(
        run_id=_RUN,
        tick=tick,
        revision=tick + 1,
        batch_ordinal=ordinal,
        event_id=event_id,
        actor_id=actor,
        recipient_id="agent-b",
        declared_root=f"root-{event_id}",
        first_person=True,
        act="support",
        stance="support",
        proposal_ref="proposal-1",
        procedure_ref=None,
        domain="governance",
        effect=None,
        target_ref=None,
        proposal_revision=1,
        terms_ref="t" * 16,
        report_kind=None,
    )


def _help_receipt(
    *,
    tick: int,
    event_id: str,
    giver: str,
    recipient: str,
    ordinal: int = 0,
) -> PoliticsBenefitReceipt:
    return PoliticsBenefitReceipt(
        run_id=_RUN,
        tick=tick,
        revision=tick + 1,
        batch_ordinal=ordinal,
        event_id=event_id,
        actor_id=giver,
        recipient_id=recipient,
    )


def _operation(
    *,
    tick: int,
    event_id: str,
    actor: str,
    ordinal: int = 0,
) -> PoliticsOperationDeclarationReceipt:
    return PoliticsOperationDeclarationReceipt(
        run_id=_RUN,
        tick=tick,
        revision=tick + 1,
        batch_ordinal=ordinal,
        event_id=event_id,
        actor_id=actor,
        recipient_id="agent-b",
        declared_root=f"root-{event_id}",
        first_person=True,
        act="assign",
        stance="assigned",
        label_token_digest=None,
        target_ref=None,
        anchor_kind="unknown",
        anchor_ref=None,
        authority_ref=None,
        expires_tick=None,
    )


def _death(
    *,
    tick: int,
    event_id: str,
    deceased: str,
    ordinal: int = 0,
) -> PoliticsDeathReceipt:
    return PoliticsDeathReceipt(
        run_id=_RUN,
        tick=tick,
        revision=tick + 1,
        batch_ordinal=ordinal,
        event_id=event_id,
        actor_id=deceased,
    )


def _empty_inputs(*, windows: int = 1) -> OrganizationPoliticsCalculatorInputs:
    ticks = windows * ORGANIZATION_POLITICS_WINDOW_TICKS
    boundaries = tuple(_boundary(tick) for tick in range(0, ticks + 1))
    return adapt_politics_boundaries(
        run_id=_RUN,
        boundaries=boundaries,
        ticks_committed=ticks,
        uncovered_tail_ticks=0,
    )


def _issue(
    *,
    kind: str = "competing_proposals",
    comparison_key: tuple[str, ...] = ("governance", "anchor", "", "pair"),
    first_tick: int = 1,
    last_tick: int = 1,
    witnesses: tuple[tuple[str, str], ...] = (("e-agency-a", "agency"),),
    organization_id: str = _ORG,
) -> PoliticsIssueRow:
    issue_id = derive_politics_issue_id(
        run_id=_RUN,
        organization_id=organization_id,
        window_start=_WINDOW,
        kind=kind,
        comparison_key=comparison_key,
    )
    return PoliticsIssueRow(
        issue_id=issue_id,
        organization_id=organization_id,
        window_start=_WINDOW,
        kind=kind,  # type: ignore[arg-type]
        comparison_key=comparison_key,
        first_tick=first_tick,
        last_tick=last_tick,
        witness_refs=witnesses,
    )


def _pattern(
    *,
    actors: tuple[str, ...] = ("agent-a", "agent-b"),
    proposition_keys: tuple[str, ...] = ("proposal-1:1",),
    help_refs: tuple[str, str] = ("help-ab", "help-ba"),
    position_refs: tuple[str, ...] = ("pos-a", "pos-b"),
) -> PoliticsPatternRow:
    pairs = []
    for index, left in enumerate(actors):
        for right in actors[index + 1 :]:
            pairs.append(
                PoliticsPairWitnessRow(
                    actor_ids=(left, right),
                    help_refs=help_refs,
                    position_refs=position_refs,
                )
            )
    pattern_id = derive_politics_pattern_id(
        run_id=_RUN,
        organization_id=_ORG,
        window_start=_WINDOW,
        actor_ids=actors,
        proposition_keys=proposition_keys,
    )
    return PoliticsPatternRow(
        pattern_id=pattern_id,
        organization_id=_ORG,
        window_start=_WINDOW,
        actor_ids=actors,
        proposition_keys=proposition_keys,
        pair_witnesses=tuple(pairs),
    )


def _populated_inputs() -> OrganizationPoliticsCalculatorInputs:
    by_tick = {
        1: (
            _agency(tick=1, event_id="e-agency-a", actor="agent-a", ordinal=0),
            _agency(tick=1, event_id="pos-a", actor="agent-a", ordinal=1),
            _agency(tick=1, event_id="pos-b", actor="agent-b", ordinal=2),
        ),
        2: (
            _help_receipt(
                tick=2,
                event_id="help-ab",
                giver="agent-a",
                recipient="agent-b",
            ),
        ),
        3: (
            _help_receipt(
                tick=3,
                event_id="help-ba",
                giver="agent-b",
                recipient="agent-a",
            ),
        ),
        4: (
            _operation(tick=4, event_id="e-op-a", actor="agent-a"),
            _death(tick=4, event_id="e-death-d", deceased="agent-c", ordinal=1),
        ),
    }
    boundaries: list[OrganizationPoliticsBoundary] = []
    for tick in range(0, ORGANIZATION_POLITICS_WINDOW_TICKS + 1):
        if tick == 0:
            boundaries.append(_boundary(0))
        else:
            boundaries.append(_boundary(tick, receipts=by_tick.get(tick - 1, ())))
    return adapt_politics_boundaries(
        run_id=_RUN,
        boundaries=tuple(boundaries),
        ticks_committed=ORGANIZATION_POLITICS_WINDOW_TICKS,
        uncovered_tail_ticks=0,
    )


def test_known_empty_round_trip_and_byte_stability() -> None:
    inputs = _empty_inputs()
    left = build_organization_politics_report(
        inputs,
        classification=OrganizationPoliticsClassification(),
        help_rows=(),
        patterns=(),
    )
    right = build_organization_politics_report(
        inputs,
        classification=OrganizationPoliticsClassification(),
        help_rows=(),
        patterns=(),
    )
    assert left.schema_version == ORGANIZATION_POLITICS_REPORT_SCHEMA
    assert left.policy_version == ORGANIZATION_POLITICS_POLICY_VERSION
    assert left.evidence_basis == "committed_receipts"
    assert len(left.windows) == 1
    window = left.windows[0]
    assert window.start_tick == 0
    assert window.end_tick == 32
    assert window.issues == ()
    assert window.patterns == ()
    assert window.witnesses == ()
    assert len(window.coverage) == 6
    assert all(row["status"] == "complete" for row in window.coverage)
    assert all(row["eligible_count"] == 0 for row in window.coverage)
    encoded = encode_organization_politics_report(left)
    assert encode_organization_politics_report(right) == encoded
    decoded = decode_organization_politics_report(encoded)
    assert decoded == left
    assert encode_organization_politics_report(decoded) == encoded


def test_populated_round_trip_and_reordered_twins() -> None:
    inputs = _populated_inputs()
    issue = _issue(
        witnesses=(("e-agency-a", "agency"),),
        first_tick=1,
        last_tick=1,
    )
    pattern = _pattern()
    help_rows = (
        PoliticsAttributedHelp(
            organization_id=_ORG,
            window_start=0,
            giver_id="agent-a",
            recipient_id="agent-b",
            event_id="help-ab",
            tick=2,
        ),
        PoliticsAttributedHelp(
            organization_id=_ORG,
            window_start=0,
            giver_id="agent-b",
            recipient_id="agent-a",
            event_id="help-ba",
            tick=3,
        ),
    )
    positions = (
        PoliticsPositionRow(
            organization_id=_ORG,
            window_start=0,
            actor_id="agent-a",
            proposal_ref="proposal-1",
            proposal_revision=1,
            stance="support",
            event_id="pos-a",
            tick=1,
        ),
        PoliticsPositionRow(
            organization_id=_ORG,
            window_start=0,
            actor_id="agent-b",
            proposal_ref="proposal-1",
            proposal_revision=1,
            stance="support",
            event_id="pos-b",
            tick=1,
        ),
    )
    classification = OrganizationPoliticsClassification(
        issues=(issue,),
        positions=positions,
    )
    report_a = build_organization_politics_report(
        inputs,
        classification=classification,
        help_rows=help_rows,
        patterns=(pattern,),
        alliance_only_excluded=1,
        alignment_only_excluded=2,
    )
    report_b = build_organization_politics_report(
        inputs,
        classification=OrganizationPoliticsClassification(
            issues=(issue,),
            positions=tuple(reversed(positions)),
        ),
        help_rows=tuple(reversed(help_rows)),
        patterns=(pattern,),
        alliance_only_excluded=1,
        alignment_only_excluded=2,
    )
    encoded_a = encode_organization_politics_report(report_a)
    encoded_b = encode_organization_politics_report(report_b)
    assert encoded_a == encoded_b
    decoded = decode_organization_politics_report(encoded_a)
    assert decoded == report_a
    assert len(report_a.windows[0].issues) == 1
    assert len(report_a.windows[0].patterns) == 1
    assert {row["family"] for row in report_a.windows[0].witnesses} >= {
        "agency",
        "help",
    }
    faction = next(
        row
        for row in report_a.windows[0].coverage
        if row["lane"] == "faction_patterns"
    )
    reasons = {item["reason"]: item["count"] for item in faction["excluded_by_reason"]}
    assert reasons["alliance_only"] == 1
    assert reasons["alignment_only"] == 2


def test_noncanonical_bytes_rejected() -> None:
    report = build_organization_politics_report(
        _empty_inputs(),
        classification=OrganizationPoliticsClassification(),
        help_rows=(),
        patterns=(),
    )
    document = json.loads(encode_organization_politics_report(report))
    forged = json.dumps(document, indent=2, ensure_ascii=True).encode("utf-8")
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        decode_organization_politics_report(forged)
    assert exc.value.reason_code == "organization_politics_report_canonical"


def test_duplicate_object_key_rejected() -> None:
    payload = (
        b'{"schema_version":"organization-politics-report-v1",'
        b'"schema_version":"organization-politics-report-v1"}'
    )
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        decode_organization_politics_report(payload)
    assert exc.value.reason_code == "organization_politics_duplicate_key"


def test_wrong_schema_rejected() -> None:
    report = build_organization_politics_report(
        _empty_inputs(),
        classification=OrganizationPoliticsClassification(),
        help_rows=(),
        patterns=(),
    )
    document = json.loads(encode_organization_politics_report(report))
    document["schema_version"] = "organization-politics-report-v0"
    payload = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        decode_organization_politics_report(payload)
    assert exc.value.reason_code == "organization_politics_report_schema"


def test_dangling_and_unused_witness_rejected() -> None:
    report = build_organization_politics_report(
        _populated_inputs(),
        classification=OrganizationPoliticsClassification(
            issues=(_issue(),),
        ),
        help_rows=(),
        patterns=(),
    )
    document = json.loads(encode_organization_politics_report(report))
    document["windows"][0]["issues"][0]["witness_refs"] = [
        {"event_id": "missing-event", "family": "agency"}
    ]
    payload = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    with pytest.raises(OrganizationPoliticsReportCodecError):
        decode_organization_politics_report(payload)

    document = json.loads(encode_organization_politics_report(report))
    document["windows"][0]["witnesses"].append(
        {
            "event_id": "unused-event",
            "family": "agency",
            "tick": 1,
            "actor_id": "agent-a",
        }
    )
    document["windows"][0]["witnesses"].sort(
        key=lambda row: (row["event_id"], row["family"])
    )
    payload = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        decode_organization_politics_report(payload)
    assert exc.value.reason_code in {
        "organization_politics_unused_witness",
        "organization_politics_report_canonical",
        "organization_politics_dangling_ref",
    }


def test_impossible_family_and_actor_combinations_rejected() -> None:
    inputs = _populated_inputs()
    with pytest.raises(OrganizationPoliticsReportCodecError):
        build_organization_politics_report(
            inputs,
            classification=OrganizationPoliticsClassification(
                issues=(
                    _issue(
                        kind="competing_proposals",
                        witnesses=(("e-op-a", "operation"),),
                        first_tick=4,
                        last_tick=4,
                    ),
                )
            ),
            help_rows=(),
            patterns=(),
        )

    pattern = _pattern(actors=("agent-a", "agent-b", "agent-c"))
    # Incomplete pair coverage is rejected by PoliticsPatternRow already; forge
    # a report window with mismatched pairs via decode.
    report = build_organization_politics_report(
        inputs,
        classification=OrganizationPoliticsClassification(
            issues=(_issue(),),
            positions=(
                PoliticsPositionRow(
                    organization_id=_ORG,
                    window_start=0,
                    actor_id="agent-a",
                    proposal_ref="proposal-1",
                    proposal_revision=1,
                    stance="support",
                    event_id="pos-a",
                    tick=1,
                ),
                PoliticsPositionRow(
                    organization_id=_ORG,
                    window_start=0,
                    actor_id="agent-b",
                    proposal_ref="proposal-1",
                    proposal_revision=1,
                    stance="support",
                    event_id="pos-b",
                    tick=1,
                ),
            ),
        ),
        help_rows=(
            PoliticsAttributedHelp(
                organization_id=_ORG,
                window_start=0,
                giver_id="agent-a",
                recipient_id="agent-b",
                event_id="help-ab",
                tick=2,
            ),
            PoliticsAttributedHelp(
                organization_id=_ORG,
                window_start=0,
                giver_id="agent-b",
                recipient_id="agent-a",
                event_id="help-ba",
                tick=3,
            ),
        ),
        patterns=(_pattern(),),
    )
    document = json.loads(encode_organization_politics_report(report))
    document["windows"][0]["patterns"][0]["actor_ids"] = [
        "agent-a",
        "agent-b",
        "agent-c",
    ]
    payload = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    with pytest.raises(OrganizationPoliticsReportCodecError):
        decode_organization_politics_report(payload)
    del pattern


def test_out_of_window_and_witness_after_first_tick_rejected() -> None:
    inputs = _populated_inputs()
    with pytest.raises(OrganizationPoliticsReportCodecError):
        build_organization_politics_report(
            inputs,
            classification=OrganizationPoliticsClassification(
                issues=(
                    _issue(
                        first_tick=1,
                        last_tick=1,
                        witnesses=(("help-ab", "help"),),
                    ),
                )
            ),
            help_rows=(),
            patterns=(),
        )


def test_work_limit_failure_is_report_error() -> None:
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        build_organization_politics_report(
            _empty_inputs(),
            classification=OrganizationPoliticsClassification(
                report_error="analysis_work_limit"
            ),
            help_rows=(),
            patterns=(),
        )
    assert exc.value.reason_code == "analysis_work_limit"


def test_window_cap_and_pattern_size_limits() -> None:
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        build_organization_politics_report(
            _empty_inputs(windows=MAX_ORGANIZATION_POLITICS_REPORT_WINDOWS + 1),
            classification=OrganizationPoliticsClassification(),
            help_rows=(),
            patterns=(),
        )
    assert exc.value.reason_code == "report_window_cap"

    actors = tuple(
        f"agent-{index:03d}"
        for index in range(MAX_ORGANIZATION_POLITICS_PATTERN_PEOPLE + 1)
    )
    # Bypass PoliticsPatternRow pair validation to hit the report size gate.
    oversized = PoliticsPatternRow(
        pattern_id=derive_politics_pattern_id(
            run_id=_RUN,
            organization_id=_ORG,
            window_start=0,
            actor_ids=("agent-000", "agent-001"),
            proposition_keys=("proposal-1:1",),
        ),
        organization_id=_ORG,
        window_start=0,
        actor_ids=("agent-000", "agent-001"),
        proposition_keys=("proposal-1:1",),
        pair_witnesses=(
            PoliticsPairWitnessRow(
                actor_ids=("agent-000", "agent-001"),
                help_refs=("help-ab", "help-ba"),
                position_refs=("pos-a", "pos-b"),
            ),
        ),
    )
    object.__setattr__(oversized, "actor_ids", actors)
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        build_organization_politics_report(
            _populated_inputs(),
            classification=OrganizationPoliticsClassification(
                issues=(_issue(),),
            ),
            help_rows=(),
            patterns=(oversized,),
        )
    assert exc.value.reason_code == "organization_politics_pattern_size"


def test_report_budget_overflow_rejected() -> None:
    report = build_organization_politics_report(
        _empty_inputs(),
        classification=OrganizationPoliticsClassification(),
        help_rows=(),
        patterns=(),
    )
    encoded = encode_organization_politics_report(report)
    huge = encoded + (b" " * (MAX_ORGANIZATION_POLITICS_REPORT_BYTES + 1))
    with pytest.raises(OrganizationPoliticsReportCodecError) as exc:
        decode_organization_politics_report(huge)
    assert exc.value.reason_code == "report_budget"


def test_partial_coverage_from_gap_reasons() -> None:
    report = build_organization_politics_report(
        _empty_inputs(),
        classification=OrganizationPoliticsClassification(
            coverage=(
                PoliticsCoverageRow(
                    window_start=0,
                    kind="all",
                    reason="pruned_context",
                    count=1,
                ),
            )
        ),
        help_rows=(),
        patterns=(),
    )
    assert all(row["status"] == "partial" for row in report.windows[0].coverage)
    assert all(row["eligible_count"] >= 1 for row in report.windows[0].coverage)


def test_encode_rejects_malformed_report_object() -> None:
    bad = OrganizationPoliticsReport(
        schema_version="wrong",
        policy_version=ORGANIZATION_POLITICS_POLICY_VERSION,
        run_id=_RUN,
        evidence_basis="committed_receipts",
        ticks_committed=32,
        uncovered_tail_ticks=0,
        windows=(
            OrganizationPoliticsReportWindow(
                start_tick=0,
                end_tick=32,
                coverage=(),
                witnesses=(),
                issues=(),
                patterns=(),
            ),
        ),
    )
    with pytest.raises(OrganizationPoliticsReportCodecError):
        encode_organization_politics_report(bad)


@pytest.mark.asyncio
async def test_capture_wrapper_available_for_supported_empty() -> None:
    from dataclasses import replace as dc_replace

    from agents.models import AgentId
    from experiments.catalog import base_runner_config_from_scenario
    from experiments.organization_politics_capture import (
        run_with_organization_politics_capture,
    )
    from simulation.models import RunId
    from simulation.runner import SimulationRunner
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        AgentCognitionSpec,
        AgentRunnerSpec,
        MortalityMode,
        RunnerStopPolicy,
        V4CapabilityFlags,
        WorldScenarioSpec,
    )
    from tests.simulation_helpers import alive_body, make_location, make_weather
    from world.identifiers import WorldId, WorldRevision
    from world.models import default_physical_rules

    body = alive_body("body-1")
    agent_id = AgentId("agent-1")
    config = dc_replace(
        base_runner_config_from_scenario(
            seed=11,
            stochastic_identity="cmp-v4-organization-politics-report",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-organization-politics-report"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=(make_location(),),
                bodies=(body,),
                weather=(make_weather(),),
            ),
            agents=(
                AgentRunnerSpec(
                    agent_id=agent_id,
                    entity_id=body.entity_id,
                    cognition=AgentCognitionSpec(agent_id=agent_id),
                ),
            ),
            max_ticks=32,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=32,
            stop_on_all_agents_terminal=False,
        ),
        v4_capability_flags=V4CapabilityFlags(organizations=True),
    )
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId("run-politics-report-wrap"),
    )
    async with runner:
        captured = await run_with_organization_politics_capture(
            runner, capture=True
        )
    assert captured.status == "available"
    assert captured.reason_code is None
    assert captured.report is not None
    assert type(captured.report) is OrganizationPoliticsReport
    assert len(captured.report.windows) == 1
    encoded = encode_organization_politics_report(captured.report)
    assert decode_organization_politics_report(encoded) == captured.report


@pytest.mark.asyncio
async def test_capture_wrapper_disabled_and_unsupported() -> None:
    from dataclasses import replace as dc_replace

    from agents.models import AgentId
    from experiments.catalog import base_runner_config_from_scenario
    from experiments.organization_politics_capture import (
        run_with_organization_politics_capture,
    )
    from simulation.models import RunId
    from simulation.runner import SimulationRunner
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        AgentCognitionSpec,
        AgentRunnerSpec,
        MortalityMode,
        RunnerStopPolicy,
        V4CapabilityFlags,
        WorldScenarioSpec,
    )
    from tests.simulation_helpers import alive_body, make_location, make_weather
    from world.identifiers import WorldId, WorldRevision
    from world.models import default_physical_rules

    body = alive_body("body-1")
    agent_id = AgentId("agent-1")

    def _config(*, max_ticks: int, organizations: bool) -> object:
        return dc_replace(
            base_runner_config_from_scenario(
                seed=11,
                stochastic_identity="cmp-v4-organization-politics-wrap",
                scenario=WorldScenarioSpec(
                    world_id=WorldId("world-v4-organization-politics-wrap"),
                    revision=WorldRevision(0),
                    physical_rules=default_physical_rules(),
                    locations=(make_location(),),
                    bodies=(body,),
                    weather=(make_weather(),),
                ),
                agents=(
                    AgentRunnerSpec(
                        agent_id=agent_id,
                        entity_id=body.entity_id,
                        cognition=AgentCognitionSpec(agent_id=agent_id),
                    ),
                ),
                max_ticks=max_ticks,
            ),
            schema_version=RUNNER_SCHEMA_VERSION_V56,
            mortality_mode=MortalityMode.DISABLED,
            stop_policy=RunnerStopPolicy(
                max_ticks=max_ticks,
                stop_on_all_agents_terminal=False,
            ),
            v4_capability_flags=V4CapabilityFlags(organizations=organizations),
        )

    runner = await SimulationRunner.from_config(
        _config(max_ticks=32, organizations=True),
        run_id=RunId("run-politics-wrap-off"),
    )
    async with runner:
        disabled = await run_with_organization_politics_capture(
            runner, capture=False
        )
    assert disabled.status == "disabled"
    assert disabled.report is None

    runner = await SimulationRunner.from_config(
        _config(max_ticks=2, organizations=True),
        run_id=RunId("run-politics-wrap-short"),
    )
    async with runner:
        unsupported = await run_with_organization_politics_capture(
            runner, capture=True
        )
    assert unsupported.status == "unsupported"
    assert unsupported.report is None

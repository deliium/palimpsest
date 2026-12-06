# mypy: ignore-errors
"""Contract, canonical-codec, and build-identity tests for research audit."""

from __future__ import annotations

import json

import pytest

from experiments.research_audit import research_audit_unit_identity
from research_runner.research_audit_build import (
    RESEARCH_BUILD_DIGEST_ENV,
    RESEARCH_SOURCE_STATE_ENV,
    resolve_research_build_identity,
)
from simulation.research_audit import (
    RESEARCH_AUDIT_DISPOSITION_SCHEMA,
    RESEARCH_AUDIT_REPORT_SCHEMA,
    RESEARCH_AUDIT_START_SCHEMA,
    ResearchAuditAgentArchitecture,
    ResearchAuditDatasetAnalysis,
    ResearchAuditDigest,
    ResearchAuditDigestList,
    ResearchAuditDisposition,
    ResearchAuditError,
    ResearchAuditFieldState,
    ResearchAuditFinality,
    ResearchAuditInteger,
    ResearchAuditInterventionLineage,
    ResearchAuditModelPrompt,
    ResearchAuditOutcome,
    ResearchAuditReasonCode,
    ResearchAuditRecording,
    ResearchAuditReference,
    ResearchAuditReferenceKind,
    ResearchAuditReport,
    ResearchAuditRosterStatus,
    ResearchAuditSchemas,
    ResearchAuditSeeds,
    ResearchAuditSourceState,
    ResearchAuditStart,
    ResearchAuditText,
    ResearchAuditTextList,
    ResearchAuditUnitState,
    ResearchAuditWorkflowKind,
    ResearchAuditWorld,
    canonical_research_audit_json,
    decode_research_audit_disposition,
    decode_research_audit_report,
    decode_research_audit_start,
    derive_research_audit_unit_state,
    encode_research_audit_disposition,
    encode_research_audit_report,
    encode_research_audit_start,
    research_audit_disposition_digest,
    research_audit_record_digest,
    research_audit_report_digest,
    research_audit_start_digest,
    validate_research_audit_disposition_for_start,
    validate_research_audit_report_for_start,
)

pytestmark = pytest.mark.unit


def _digest(n: int) -> str:
    return f"{n:064x}"


def _na_text(
    reason: ResearchAuditReasonCode = ResearchAuditReasonCode.NO_CALLS,
) -> ResearchAuditText:
    return ResearchAuditText.not_applicable(reason)


def _unavailable_text(
    reason: ResearchAuditReasonCode = ResearchAuditReasonCode.ORIGIN_UNKNOWN,
) -> ResearchAuditText:
    return ResearchAuditText.unavailable(reason)


def _schemas(*, runner_schema: str = "runner-config-v4") -> ResearchAuditSchemas:
    return ResearchAuditSchemas(
        runner_schema=ResearchAuditText.present(runner_schema),
        result_schema=ResearchAuditText.present("runner-result-v2"),
        replay_schema=ResearchAuditText.present("replay-v22"),
        codec_version=ResearchAuditText.present("v20"),
        detached_schemas=ResearchAuditTextList.present(
            ("civilization-analytics-snapshot-v1", "organization-snapshot-v3")
        ),
        observer_protocol=ResearchAuditText.present("observer-protocol-v1"),
        observer_representations=ResearchAuditText.present(
            "observer-v4-representations-v1"
        ),
        capture_client_build=_unavailable_text(),
    )


def _world() -> ResearchAuditWorld:
    reference = ResearchAuditReference(
        reference_kind=ResearchAuditReferenceKind.RUNNER_CONFIG,
        reference_id="runner-config:" + _digest(2),
        schema_version="runner-config-v4",
        digest=_digest(2),
        byte_size=1024,
    )
    return ResearchAuditWorld(
        runner_config_schema=ResearchAuditText.present("runner-config-v4"),
        runner_config_digest=ResearchAuditDigest.present(_digest(2)),
        runner_config_reference=reference,
        world_config_digest=ResearchAuditDigest.present(_digest(3)),
        world_config_reference=ResearchAuditReference(
            reference_kind=ResearchAuditReferenceKind.RUNNER_CONFIG,
            reference_id="world-config:" + _digest(3),
            schema_version="world-config-v1",
            digest=_digest(3),
            byte_size=2048,
        ),
    )


def _seeds(*, root_seed: int = 23) -> ResearchAuditSeeds:
    return ResearchAuditSeeds(
        root_seed=ResearchAuditInteger.present(root_seed),
        study_seed=ResearchAuditInteger.present(root_seed),
        arm_seed=ResearchAuditInteger.present(root_seed + 1),
        replicate_seed=ResearchAuditInteger.not_applicable(
            ResearchAuditReasonCode.NO_CAPTURE
        ),
        effective_stochastic_identity=ResearchAuditText.present(
            "stochastic:" + _digest(4)
        ),
        effective_comparison_identity=ResearchAuditText.present(
            "comparison:" + _digest(5)
        ),
        stream_namespaces=ResearchAuditTextList.present(
            ("simulation.agents", "simulation.world", "disease-mechanics.v1")
        ),
        derivation_version=ResearchAuditText.present("simulation-derivation-v3"),
        prefix_identity=ResearchAuditText.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        branch_identity=ResearchAuditText.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        agent_initialization_origin=ResearchAuditText.present("species_default_v1"),
    )


def _architecture() -> ResearchAuditAgentArchitecture:
    return ResearchAuditAgentArchitecture(
        named_variant=ResearchAuditText.present("baseline-cognition"),
        founder_strategies=ResearchAuditTextList.present(
            ("deterministic-reference", "deterministic-reference")
        ),
        per_agent_modes=ResearchAuditTextList.present(
            ("reflection=disabled", "memory=reference")
        ),
        capability_config=ResearchAuditTextList.present(
            ("v2:short_term_emotional_state=true",)
        ),
        initialization_profile=ResearchAuditText.present("reference-v1"),
        scheduler_policy=ResearchAuditText.present("every-tick"),
        routing_policy=ResearchAuditText.not_applicable(
            ResearchAuditReasonCode.NO_CAPTURE
        ),
        implementation_ids=ResearchAuditTextList.present(
            ("agents.cognition.deterministic.v1",)
        ),
    )


def _model_prompt(*, model: str = "deterministic-fake") -> ResearchAuditModelPrompt:
    return ResearchAuditModelPrompt(
        adapter=ResearchAuditText.present("fake"),
        provider=ResearchAuditText.present("deterministic"),
        model=ResearchAuditText.present(model),
        task_routes=ResearchAuditTextList.present(("routine_social",)),
        effective_options_identity=ResearchAuditText.present("options:" + _digest(6)),
        prompt_ids=ResearchAuditTextList.present(("reconstructive_memory/v1",)),
        prompt_versions=ResearchAuditTextList.present(("1",)),
        prompt_digests=ResearchAuditDigestList.present((_digest(7),)),
        declared_coverage=ResearchAuditText.present("declared:fake"),
        observed_coverage=ResearchAuditText.present("observed:fake"),
    )


def _recording(
    *,
    mode: str = "deterministic_fake",
    reference: ResearchAuditReference | None = None,
) -> ResearchAuditRecording:
    references = () if reference is None else (reference,)
    return ResearchAuditRecording(
        mode=ResearchAuditText.present(mode),
        outcomes=ResearchAuditTextList.present((f"{mode}:1",)),
        declared_coverage=ResearchAuditText.present("declared:complete"),
        observed_coverage=ResearchAuditText.present("observed:complete"),
        references=references,
    )


def _interventions(
    *,
    parent_run: str | None = None,
    control_unit_id: str | None = None,
    fork_boundary: int | None = None,
) -> ResearchAuditInterventionLineage:
    return ResearchAuditInterventionLineage(
        parent_run=(
            ResearchAuditText.present(parent_run)
            if parent_run
            else _na_text(ResearchAuditReasonCode.NO_INTERVENTION)
        ),
        control_unit_id=(
            ResearchAuditText.present(control_unit_id)
            if control_unit_id
            else _na_text(ResearchAuditReasonCode.NO_INTERVENTION)
        ),
        treatment_unit_ids=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        fork_boundary=(
            ResearchAuditInteger.present(fork_boundary)
            if fork_boundary is not None
            else ResearchAuditInteger.not_applicable(
                ResearchAuditReasonCode.NO_INTERVENTION
            )
        ),
        fork_hash=ResearchAuditDigest.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        native_fingerprint=ResearchAuditDigest.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
    )


def _analysis() -> ResearchAuditDatasetAnalysis:
    return ResearchAuditDatasetAnalysis(
        native_source_ids=ResearchAuditTextList.present(("run-1",)),
        native_source_schema=ResearchAuditText.present("runner-result-v2"),
        native_source_digests=ResearchAuditDigestList.present((_digest(11),)),
        finalized_anchor=ResearchAuditInteger.present(64),
        window_start=ResearchAuditInteger.present(0),
        window_end=ResearchAuditInteger.present(64),
        coverage=ResearchAuditText.present("complete"),
        method_id=ResearchAuditText.present("statistical-experiments"),
        method_version=ResearchAuditText.present("1"),
        implementation_build=ResearchAuditText.present("palimpsest 0.1.0"),
        seed_pairing=ResearchAuditTextList.present(("seed:23",)),
        exclusions=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_CAPTURE
        ),
        report_reference=ResearchAuditReference(
            reference_kind=ResearchAuditReferenceKind.REPORT,
            reference_id="report:" + _digest(12),
            schema_version="research-audit-report-v1",
            digest=_digest(12),
            byte_size=512,
        ),
        report_digest=ResearchAuditDigest.present(_digest(12)),
    )


def _start(
    *,
    runner_schema: str = "runner-config-v4",
    run_id: str = "run-1",
    unit_id: str = "unit-1",
    roster_status: ResearchAuditRosterStatus = ResearchAuditRosterStatus.PLANNED,
    build=None,
    model: str = "deterministic-fake",
) -> ResearchAuditStart:
    return ResearchAuditStart(
        schema_version=RESEARCH_AUDIT_START_SCHEMA,
        run_id=run_id,
        workflow_kind=ResearchAuditWorkflowKind.EXPERIMENT,
        experiment_id="experiment-a",
        native_execution_id="execution-1",
        unit_id=unit_id,
        roster_status=roster_status,
        plan_id=ResearchAuditText.present("v4-66-research-reproducibility-ui"),
        fixture_id=ResearchAuditText.present("fixture-a"),
        fixture_version=ResearchAuditText.present("1"),
        build=build or _build(),
        schemas=_schemas(runner_schema=runner_schema),
        world=_world(),
        seeds=_seeds(),
        architecture=_architecture(),
        model_prompt=_model_prompt(model=model),
        recording=_recording(),
        interventions=_interventions(),
        science_input_digest=ResearchAuditDigest.present(_digest(9)),
    )


def _build(
    *,
    source_state: ResearchAuditSourceState = ResearchAuditSourceState.CLEAN,
    build_digest: ResearchAuditDigest | None = None,
) -> object:
    from simulation.research_audit import ResearchAuditBuild

    return ResearchAuditBuild(
        package_version=ResearchAuditText.present("0.1.0"),
        source_revision=ResearchAuditText.present("a" * 40),
        build_digest=build_digest or ResearchAuditDigest.present(_digest(8)),
        source_state=source_state,
        runtime_platform=ResearchAuditText.present("CPython-3.12.14-linux-x86_64"),
        dependency_identity=ResearchAuditText.present("python-3.12.14"),
    )


def _disposition(
    start: ResearchAuditStart,
    *,
    ordinal: int = 1,
    outcome: ResearchAuditOutcome = ResearchAuditOutcome.COMPLETED,
    finality: ResearchAuditFinality = ResearchAuditFinality.NATIVE_TERMINAL,
    start_digest: str | None = None,
) -> ResearchAuditDisposition:
    return ResearchAuditDisposition(
        schema_version=RESEARCH_AUDIT_DISPOSITION_SCHEMA,
        start_digest=start_digest or research_audit_start_digest(start),
        run_id=start.run_id,
        workflow_kind=start.workflow_kind,
        experiment_id=start.experiment_id,
        native_execution_id=start.native_execution_id,
        unit_id=start.unit_id,
        native_attempt_ordinal=ordinal,
        outcome=outcome,
        finality=finality,
        selected_schemas=_schemas(),
        coverage=ResearchAuditText.present("complete"),
        finalized_anchor=ResearchAuditInteger.present(64),
        model_prompt=_model_prompt(),
        recording=_recording(),
        native_artifacts=(
            ResearchAuditReference(
                reference_kind=ResearchAuditReferenceKind.NATIVE_ARTIFACT,
                reference_id="events:" + _digest(10),
                schema_version="replay-v22",
                digest=_digest(10),
                byte_size=4096,
            ),
        ),
        result_reference=ResearchAuditReference(
            reference_kind=ResearchAuditReferenceKind.RESULT,
            reference_id="result:" + _digest(11),
            schema_version="runner-result-v2",
            digest=_digest(11),
            byte_size=2048,
        ),
        reason_code=None,
    )


def _report(start: ResearchAuditStart) -> ResearchAuditReport:
    return ResearchAuditReport(
        schema_version=RESEARCH_AUDIT_REPORT_SCHEMA,
        start_digest=research_audit_start_digest(start),
        run_id=start.run_id,
        workflow_kind=start.workflow_kind,
        experiment_id=start.experiment_id,
        native_execution_id=start.native_execution_id,
        unit_id=start.unit_id,
        native_input_digest=_digest(13),
        native_terminal_digest=_digest(14),
        analysis=_analysis(),
    )


def test_start_round_trip_is_canonical_and_stable() -> None:
    start = _start()
    encoded = encode_research_audit_start(start)
    assert decode_research_audit_start(encoded) == start
    assert encode_research_audit_start(decode_research_audit_start(encoded)) == encoded
    assert research_audit_start_digest(start) == research_audit_record_digest(start)
    assert research_audit_start_digest(start) != research_audit_start_digest(
        _start(run_id="run-2")
    )
    assert start.run_id != research_audit_start_digest(start)


def test_canonical_json_ignores_map_order() -> None:
    left = canonical_research_audit_json({"b": {"d": 1, "c": 2}, "a": 3})
    right = canonical_research_audit_json({"a": 3, "b": {"c": 2, "d": 1}})
    assert left == right == '{"a":3,"b":{"c":2,"d":1}}'


def test_older_native_config_and_v68_envelope_are_accepted() -> None:
    old = _start(runner_schema="runner-config-v4")
    envelope = _start(runner_schema="runner-config-v68")
    assert decode_research_audit_start(encode_research_audit_start(old)) == old
    assert decode_research_audit_start(encode_research_audit_start(envelope)) == (
        envelope
    )
    assert research_audit_start_digest(old) != research_audit_start_digest(envelope)


def test_missing_and_inapplicable_states_are_distinct() -> None:
    missing = ResearchAuditText.not_applicable(ResearchAuditReasonCode.NO_CALLS)
    unavailable = ResearchAuditText.unavailable(ResearchAuditReasonCode.ORIGIN_UNKNOWN)
    present = ResearchAuditText.present("value")
    assert missing != unavailable != present
    assert missing.state is ResearchAuditFieldState.NOT_APPLICABLE
    assert unavailable.state is ResearchAuditFieldState.UNAVAILABLE
    assert present.state is ResearchAuditFieldState.PRESENT
    with pytest.raises(ResearchAuditError):
        ResearchAuditText(
            state=ResearchAuditFieldState.UNAVAILABLE,
            value="invented",
            reason_code=ResearchAuditReasonCode.ORIGIN_UNKNOWN,
        )
    with pytest.raises(ResearchAuditError):
        ResearchAuditText(
            state=ResearchAuditFieldState.PRESENT,
            value="value",
            reason_code=ResearchAuditReasonCode.LEGACY,
        )
    with pytest.raises(ResearchAuditError):
        ResearchAuditText(
            state=ResearchAuditFieldState.NOT_APPLICABLE,
            reason_code=None,
        )


def test_unsupported_keys_and_schemas_are_rejected() -> None:
    start = _start()
    encoded = encode_research_audit_start(start)
    payload = json.loads(encoded.decode("utf-8"))
    payload["record"]["unexpected"] = 1
    with pytest.raises(ResearchAuditError):
        decode_research_audit_start(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
    payload = json.loads(encoded.decode("utf-8"))
    payload["record"]["schema_version"] = "research-audit-start-v0"
    with pytest.raises(ResearchAuditError):
        decode_research_audit_start(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )


def test_build_identity_explicitly_reports_dirty_and_unknown() -> None:
    dirty = resolve_research_build_identity(
        environment={
            RESEARCH_BUILD_DIGEST_ENV: _digest(20),
            RESEARCH_SOURCE_STATE_ENV: "dirty",
        }
    )
    assert dirty.source_state is ResearchAuditSourceState.DIRTY
    assert dirty.build_digest.state is ResearchAuditFieldState.PRESENT
    unknown = resolve_research_build_identity(environment={})
    assert unknown.source_state is ResearchAuditSourceState.UNKNOWN
    assert unknown.build_digest.state is ResearchAuditFieldState.UNAVAILABLE
    assert unknown.build_digest.reason_code is ResearchAuditReasonCode.ORIGIN_UNKNOWN
    with pytest.raises(ValueError):
        resolve_research_build_identity(
            environment={RESEARCH_SOURCE_STATE_ENV: "maybe"}
        )
    with pytest.raises(ResearchAuditError):
        resolve_research_build_identity(
            environment={RESEARCH_BUILD_DIGEST_ENV: "not-a-digest"}
        )


def test_disposition_links_attempts_and_start() -> None:
    start = _start()
    disposition = _disposition(start)
    validate_research_audit_disposition_for_start(start, disposition)
    assert (
        decode_research_audit_disposition(
            encode_research_audit_disposition(disposition)
        )
        == disposition
    )
    assert research_audit_disposition_digest(disposition) == (
        research_audit_record_digest(disposition)
    )
    with pytest.raises(ResearchAuditError):
        validate_research_audit_disposition_for_start(
            start, _disposition(start, start_digest=_digest(99))
        )
    with pytest.raises(ResearchAuditError):
        validate_research_audit_disposition_for_start(
            start,
            ResearchAuditDisposition(
                schema_version=RESEARCH_AUDIT_DISPOSITION_SCHEMA,
                start_digest=research_audit_start_digest(start),
                run_id=start.run_id,
                workflow_kind=start.workflow_kind,
                experiment_id=start.experiment_id,
                native_execution_id=start.native_execution_id,
                unit_id="other-unit",
                native_attempt_ordinal=1,
                outcome=ResearchAuditOutcome.COMPLETED,
                finality=ResearchAuditFinality.NATIVE_TERMINAL,
                selected_schemas=_schemas(),
                coverage=ResearchAuditText.present("complete"),
                finalized_anchor=ResearchAuditInteger.present(64),
                model_prompt=_model_prompt(),
                recording=_recording(),
                native_artifacts=(),
            ),
        )
    with pytest.raises(ResearchAuditError):
        _disposition(start, ordinal=0)
    with pytest.raises(ResearchAuditError):
        _disposition(
            start,
            outcome=ResearchAuditOutcome.COMPLETED,
            finality=ResearchAuditFinality.RETRYABLE,
        )


def test_report_links_native_inputs_and_terminal() -> None:
    start = _start()
    report = _report(start)
    validate_research_audit_report_for_start(start, report)
    assert decode_research_audit_report(encode_research_audit_report(report)) == report
    assert research_audit_report_digest(report) == research_audit_record_digest(report)
    with pytest.raises(ResearchAuditError):
        validate_research_audit_report_for_start(
            start,
            ResearchAuditReport(
                schema_version=RESEARCH_AUDIT_REPORT_SCHEMA,
                start_digest=_digest(99),
                run_id=start.run_id,
                workflow_kind=start.workflow_kind,
                experiment_id=start.experiment_id,
                native_execution_id=start.native_execution_id,
                unit_id=start.unit_id,
                native_input_digest=_digest(13),
                native_terminal_digest=_digest(14),
                analysis=_analysis(),
            ),
        )


def test_unit_state_is_derived_from_roster_and_latest_attempt() -> None:
    planned = _start()
    assert derive_research_audit_unit_state(planned, ()) is (
        ResearchAuditUnitState.PLANNED
    )
    excluded = _start(roster_status=ResearchAuditRosterStatus.PROTOCOL_EXCLUDED)
    assert derive_research_audit_unit_state(excluded, ()) is (
        ResearchAuditUnitState.PROTOCOL_EXCLUDED
    )
    with pytest.raises(ResearchAuditError):
        derive_research_audit_unit_state(excluded, (_disposition(excluded),))

    first = _disposition(
        planned,
        ordinal=1,
        outcome=ResearchAuditOutcome.FAILED,
        finality=ResearchAuditFinality.RETRYABLE,
    )
    second = _disposition(planned, ordinal=2)
    assert derive_research_audit_unit_state(planned, (first, second)) is (
        ResearchAuditUnitState.COMPLETED
    )
    assert derive_research_audit_unit_state(planned, (first,)) is (
        ResearchAuditUnitState.FAILED
    )
    with pytest.raises(ResearchAuditError):
        derive_research_audit_unit_state(planned, (second,))
    with pytest.raises(ResearchAuditError):
        derive_research_audit_unit_state(
            planned, (_disposition(_start(unit_id="other"), ordinal=1),)
        )


def test_native_config_and_seed_are_reconstructible_without_defaults() -> None:
    start = _start()
    decoded = decode_research_audit_start(encode_research_audit_start(start))
    assert decoded.seeds.root_seed.value == 23
    assert decoded.world.runner_config_digest.value == _digest(2)
    assert decoded.world.runner_config_reference is not None
    assert decoded.schemas.runner_schema.value == "runner-config-v4"
    assert decoded.unit_key == (
        "experiment",
        "experiment-a",
        "execution-1",
        "unit-1",
    )
    assert (
        research_audit_unit_identity(
            workflow_kind="experiment",
            experiment_id="experiment-a",
            native_execution_id="execution-1",
            unit_id="unit-1",
        )
        == decoded.unit_key
    )


def test_recording_reference_must_be_llm_recording() -> None:
    with pytest.raises(ResearchAuditError):
        _recording(
            reference=ResearchAuditReference(
                reference_kind=ResearchAuditReferenceKind.RESULT,
                reference_id="result:" + _digest(1),
                schema_version="runner-result-v2",
                digest=_digest(1),
                byte_size=1,
            )
        )

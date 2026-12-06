# mypy: ignore-errors
"""Immutable research-audit filesystem store tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from persistence.research_audit_filesystem import (
    MAX_RESEARCH_AUDIT_RECEIPT_PAGE_BYTES,
    FilesystemResearchAuditStore,
    ResearchAuditStoreError,
    research_audit_unit_dirname,
)
from simulation.research_audit import (
    RESEARCH_AUDIT_DISPOSITION_SCHEMA,
    RESEARCH_AUDIT_REPORT_SCHEMA,
    RESEARCH_AUDIT_START_SCHEMA,
    ResearchAuditAgentArchitecture,
    ResearchAuditBuild,
    ResearchAuditDatasetAnalysis,
    ResearchAuditDigest,
    ResearchAuditDigestList,
    ResearchAuditDisposition,
    ResearchAuditFinality,
    ResearchAuditInteger,
    ResearchAuditInterventionLineage,
    ResearchAuditModelPrompt,
    ResearchAuditOutcome,
    ResearchAuditReasonCode,
    ResearchAuditRecording,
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
    derive_research_audit_unit_state,
    research_audit_start_digest,
    research_audit_summary_for,
)

pytestmark = pytest.mark.unit


def _digest(n: int) -> str:
    return f"{n:064x}"


def _na(reason: ResearchAuditReasonCode = ResearchAuditReasonCode.NO_CAPTURE):
    return ResearchAuditText.not_applicable(reason)


def _schemas() -> ResearchAuditSchemas:
    return ResearchAuditSchemas(
        runner_schema=ResearchAuditText.present("runner-config-v4"),
        result_schema=ResearchAuditText.present("runner-result-v2"),
        replay_schema=ResearchAuditText.present("replay-v22"),
        codec_version=ResearchAuditText.present("v20"),
        detached_schemas=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_CAPTURE
        ),
        observer_protocol=ResearchAuditText.present("observer-protocol-v1"),
        observer_representations=_na(),
        capture_client_build=_na(),
    )


def _world() -> ResearchAuditWorld:
    return ResearchAuditWorld(
        runner_config_schema=ResearchAuditText.present("runner-config-v4"),
        runner_config_digest=ResearchAuditDigest.present(_digest(2)),
    )


def _seeds(root_seed: int = 23) -> ResearchAuditSeeds:
    return ResearchAuditSeeds(
        root_seed=ResearchAuditInteger.present(root_seed),
        study_seed=ResearchAuditInteger.present(root_seed),
        arm_seed=ResearchAuditInteger.present(root_seed),
        replicate_seed=ResearchAuditInteger.present(root_seed),
        effective_stochastic_identity=ResearchAuditText.present("stochastic"),
        effective_comparison_identity=ResearchAuditText.present("comparison"),
        stream_namespaces=ResearchAuditTextList.present(("simulation.world",)),
        derivation_version=ResearchAuditText.present("derivation-v3"),
        prefix_identity=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        branch_identity=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        agent_initialization_origin=ResearchAuditText.present("reference-v1"),
    )


def _architecture() -> ResearchAuditAgentArchitecture:
    return ResearchAuditAgentArchitecture(
        named_variant=_na(),
        founder_strategies=ResearchAuditTextList.present(("deterministic",)),
        per_agent_modes=ResearchAuditTextList.present(("reflection=disabled",)),
        capability_config=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_CAPTURE
        ),
        initialization_profile=ResearchAuditText.present("reference-v1"),
        scheduler_policy=ResearchAuditText.present("every-tick"),
        routing_policy=_na(),
        implementation_ids=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_CAPTURE
        ),
    )


def _model_prompt() -> ResearchAuditModelPrompt:
    return ResearchAuditModelPrompt(
        adapter=ResearchAuditText.present("fake"),
        provider=ResearchAuditText.present("deterministic"),
        model=ResearchAuditText.present("deterministic-fake"),
        task_routes=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_CAPTURE
        ),
        effective_options_identity=ResearchAuditText.present("options"),
        prompt_ids=ResearchAuditTextList.present(("reconstructive_memory/v1",)),
        prompt_versions=ResearchAuditTextList.present(("1",)),
        prompt_digests=ResearchAuditDigestList.present((_digest(3),)),
        declared_coverage=ResearchAuditText.present("declared"),
        observed_coverage=ResearchAuditText.present("observed"),
    )


def _recording() -> ResearchAuditRecording:
    return ResearchAuditRecording(
        mode=ResearchAuditText.present("deterministic_fake"),
        outcomes=ResearchAuditTextList.present(("fake:1",)),
        declared_coverage=ResearchAuditText.present("declared"),
        observed_coverage=ResearchAuditText.present("observed"),
    )


def _interventions() -> ResearchAuditInterventionLineage:
    return ResearchAuditInterventionLineage(
        parent_run=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        control_unit_id=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        treatment_unit_ids=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        fork_boundary=ResearchAuditInteger.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        fork_hash=ResearchAuditDigest.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        native_fingerprint=ResearchAuditDigest.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
    )


def _build() -> ResearchAuditBuild:
    return ResearchAuditBuild(
        package_version=ResearchAuditText.present("0.1.0"),
        source_revision=ResearchAuditText.present("a" * 40),
        build_digest=ResearchAuditDigest.present(_digest(4)),
        source_state=ResearchAuditSourceState.CLEAN,
        runtime_platform=ResearchAuditText.present("cpython-3.12"),
        dependency_identity=ResearchAuditText.present("python-3.12"),
    )


def _start(
    *,
    run_id: str = "run-1",
    experiment_id: str = "experiment-a",
    native_execution_id: str = "execution-1",
    unit_id: str = "unit-1",
    roster_status: ResearchAuditRosterStatus = ResearchAuditRosterStatus.PLANNED,
    model: str = "deterministic-fake",
) -> ResearchAuditStart:
    return ResearchAuditStart(
        schema_version=RESEARCH_AUDIT_START_SCHEMA,
        run_id=run_id,
        workflow_kind=ResearchAuditWorkflowKind.EXPERIMENT,
        experiment_id=experiment_id,
        native_execution_id=native_execution_id,
        unit_id=unit_id,
        roster_status=roster_status,
        plan_id=ResearchAuditText.present("v4-66"),
        fixture_id=ResearchAuditText.present("fixture-a"),
        fixture_version=ResearchAuditText.present("1"),
        build=_build(),
        schemas=_schemas(),
        world=_world(),
        seeds=_seeds(),
        architecture=_architecture(),
        model_prompt=ResearchAuditModelPrompt(
            adapter=ResearchAuditText.present("fake"),
            provider=ResearchAuditText.present("deterministic"),
            model=ResearchAuditText.present(model),
            task_routes=ResearchAuditTextList.not_applicable(
                ResearchAuditReasonCode.NO_CAPTURE
            ),
            effective_options_identity=ResearchAuditText.present("options"),
            prompt_ids=ResearchAuditTextList.present(("prompt/v1",)),
            prompt_versions=ResearchAuditTextList.present(("1",)),
            prompt_digests=ResearchAuditDigestList.present((_digest(3),)),
            declared_coverage=ResearchAuditText.present("declared"),
            observed_coverage=ResearchAuditText.present("observed"),
        ),
        recording=_recording(),
        interventions=_interventions(),
        science_input_digest=ResearchAuditDigest.present(_digest(5)),
    )


def _disposition(
    start: ResearchAuditStart,
    *,
    ordinal: int = 1,
    outcome: ResearchAuditOutcome = ResearchAuditOutcome.COMPLETED,
    finality: ResearchAuditFinality = ResearchAuditFinality.NATIVE_TERMINAL,
) -> ResearchAuditDisposition:
    return ResearchAuditDisposition(
        schema_version=RESEARCH_AUDIT_DISPOSITION_SCHEMA,
        start_digest=research_audit_start_digest(start),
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
        native_artifacts=(),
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
        native_input_digest=_digest(6),
        native_terminal_digest=_digest(7),
        analysis=ResearchAuditDatasetAnalysis(
            native_source_ids=ResearchAuditTextList.present(("run-1",)),
            native_source_schema=ResearchAuditText.present("runner-result-v2"),
            native_source_digests=ResearchAuditDigestList.present((_digest(8),)),
            finalized_anchor=ResearchAuditInteger.present(64),
            window_start=ResearchAuditInteger.present(0),
            window_end=ResearchAuditInteger.present(64),
            coverage=ResearchAuditText.present("complete"),
            method_id=ResearchAuditText.present("method"),
            method_version=ResearchAuditText.present("1"),
            implementation_build=ResearchAuditText.present("palimpsest"),
            seed_pairing=ResearchAuditTextList.present(("seed:23",)),
            exclusions=ResearchAuditTextList.not_applicable(
                ResearchAuditReasonCode.NO_CAPTURE
            ),
        ),
    )


def test_start_only_is_discoverable_and_planned(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    digest = store.publish_start(start)
    assert digest == research_audit_start_digest(start)
    summary = store.read_for_run("run-1", start.unit_key)
    assert summary is not None
    assert summary.unit_state is ResearchAuditUnitState.PLANNED
    assert summary.attempt_count == 0
    assert store.read_start("run-1", start.unit_key) == start
    assert store.list_experiments() == ("experiment-a",)
    assert len(store.read_experiment("experiment-a")) == 1


def test_disposition_and_report_update_summary(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    store.publish_start(start)
    disposition = _disposition(start)
    store.publish_disposition(disposition)
    summary = store.read_for_run("run-1", start.unit_key)
    assert summary.unit_state is ResearchAuditUnitState.COMPLETED
    assert summary.latest_disposition_digest is not None
    assert summary.attempt_count == 1
    report = _report(start)
    store.publish_report(report)
    summary = store.read_for_run("run-1", start.unit_key)
    assert summary.latest_report_digest is not None


def test_duplicate_writes_are_idempotent_and_conflicts_rejected(
    tmp_path: Path,
) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    store.publish_start(start)
    store.publish_start(start)
    other = _start(model="different")
    with pytest.raises(ResearchAuditStoreError):
        store.publish_start(other)
    disposition = _disposition(start)
    store.publish_disposition(disposition)
    store.publish_disposition(disposition)
    conflicting = _disposition(
        start,
        outcome=ResearchAuditOutcome.FAILED,
        finality=ResearchAuditFinality.RETRYABLE,
    )
    with pytest.raises(ResearchAuditStoreError):
        store.publish_disposition(conflicting)


def test_disposition_before_start_is_rejected(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    with pytest.raises(ResearchAuditStoreError):
        store.publish_disposition(_disposition(start))


def test_failed_retry_and_protocol_excluded_units(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    store.publish_start(start)
    store.publish_disposition(
        _disposition(
            start,
            ordinal=1,
            outcome=ResearchAuditOutcome.FAILED,
            finality=ResearchAuditFinality.RETRYABLE,
        )
    )
    store.publish_disposition(_disposition(start, ordinal=2))
    summary = store.read_for_run("run-1", start.unit_key)
    assert summary.unit_state is ResearchAuditUnitState.COMPLETED
    assert summary.attempt_count == 2

    excluded = _start(
        unit_id="unit-2", roster_status=ResearchAuditRosterStatus.PROTOCOL_EXCLUDED
    )
    store.publish_start(excluded)
    summary = store.read_for_run("run-1", excluded.unit_key)
    assert summary.unit_state is ResearchAuditUnitState.PROTOCOL_EXCLUDED
    with pytest.raises(ResearchAuditStoreError):
        store.publish_disposition(_disposition(excluded))


def test_revision_pinned_reads_keep_older_view(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    store.publish_start(start)
    generation = store._read_generation()
    run_hash = hashlib.sha256(b"run-1").hexdigest()
    old_revision = generation["run_indexes"][run_hash]
    store.publish_disposition(_disposition(start))
    old = store.list_for_run("run-1", revision=old_revision)
    current = store.list_for_run("run-1")
    assert old[0].unit_state is ResearchAuditUnitState.PLANNED
    assert current[0].unit_state is ResearchAuditUnitState.COMPLETED


def test_two_publishers_merge_without_lost_update(tmp_path: Path) -> None:
    first = FilesystemResearchAuditStore(tmp_path)
    second = FilesystemResearchAuditStore(tmp_path)
    a = _start(unit_id="a")
    b = _start(unit_id="b")
    first.publish_start(a)
    second.publish_start(b)
    rows = first.list_for_run("run-1")
    assert [row.unit_id for row in rows] == ["a", "b"]


def test_same_run_id_is_qualified_by_execution(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    first = _start(native_execution_id="execution-a")
    second = _start(native_execution_id="execution-b", unit_id="unit-b")
    store.publish_start(first)
    store.publish_start(second)
    rows = store.list_for_run("run-1")
    assert {row.native_execution_id for row in rows} == {
        "execution-a",
        "execution-b",
    }
    assert store.read_for_run("run-1", first.unit_key) is not None
    assert store.read_for_run("run-1", second.unit_key) is not None


def test_receipt_page_is_bounded_and_requires_start(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    with pytest.raises(ResearchAuditStoreError):
        store.publish_receipt_page(
            run_id="run-1",
            unit_key=start.unit_key,
            page_index=0,
            payload=b"{}",
        )
    store.publish_start(start)
    digest = store.publish_receipt_page(
        run_id="run-1",
        unit_key=start.unit_key,
        page_index=0,
        payload=b'{"page":0}',
    )
    assert len(digest) == 64
    with pytest.raises(ResearchAuditStoreError):
        store.publish_receipt_page(
            run_id="run-1",
            unit_key=start.unit_key,
            page_index=1,
            payload=b"x" * (MAX_RESEARCH_AUDIT_RECEIPT_PAGE_BYTES + 1),
        )


def test_summary_derivation_matches_store_rows(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    disposition = _disposition(start)
    store.publish_start(start)
    store.publish_disposition(disposition)
    summary = store.read_for_run("run-1", start.unit_key)
    assert summary == research_audit_summary_for(start, (disposition,))
    assert derive_research_audit_unit_state(start, (disposition,)) is (
        ResearchAuditUnitState.COMPLETED
    )
    assert (
        research_audit_unit_dirname(start.unit_key)
        == hashlib.sha256("\x1f".join(start.unit_key).encode("utf-8")).hexdigest()
    )


def test_corrupt_index_and_wrong_identity_are_not_verified(tmp_path: Path) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    store.publish_start(start)
    generation = store._read_generation()
    run_hash = hashlib.sha256(b"run-1").hexdigest()
    revision = generation["run_indexes"][run_hash]
    path = store._index_path("runs", run_hash, revision)
    payload = json.loads(path.read_text())
    payload["rows"][0]["run_id"] = "other-run"
    path.write_text(json.dumps(payload, separators=(",", ":"), sort_keys=True))
    with pytest.raises(ResearchAuditStoreError):
        store.list_for_run("run-1", revision=revision)


def test_index_rebuild_recovers_verified_records_without_rerun(
    tmp_path: Path,
) -> None:
    store = FilesystemResearchAuditStore(tmp_path)
    start = _start()
    store.publish_start(start)
    store.publish_disposition(_disposition(start))
    (tmp_path / "research-audit-store-v1" / "generation.json").unlink()
    assert store.list_for_run("run-1") == ()
    revision = store.rebuild_index()
    assert len(revision) == 64
    rows = store.list_for_run("run-1")
    assert len(rows) == 1
    assert rows[0].unit_state is ResearchAuditUnitState.COMPLETED
    assert store.read_start("run-1", start.unit_key) == start

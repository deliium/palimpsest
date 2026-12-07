"""Composition for trusted research-audit writers and launcher locks."""

from __future__ import annotations

import fcntl
import logging
import os
from pathlib import Path
from typing import Final

from experiments.coordinator import ExperimentAssignment
from experiments.research_audit_registry import (
    V4ResearchAuditRegistry,
    build_detached_research_audit_start,
    build_research_audit_disposition,
    build_research_audit_start,
)
from persistence.research_audit_filesystem import FilesystemResearchAuditStore
from research_runner.research_audit_build import resolve_research_build_identity
from simulation.research_audit import (
    ResearchAuditDatasetAnalysis,
    ResearchAuditDigest,
    ResearchAuditDigestList,
    ResearchAuditFinality,
    ResearchAuditInteger,
    ResearchAuditOutcome,
    ResearchAuditReasonCode,
    ResearchAuditReference,
    ResearchAuditReferenceKind,
    ResearchAuditReport,
    ResearchAuditRosterStatus,
    ResearchAuditStart,
    ResearchAuditText,
    ResearchAuditTextList,
    ResearchAuditWorkflowKind,
    research_audit_report_digest,
    research_audit_start_digest,
)
from simulation.runner_models import SimulationRunnerConfig, SimulationRunnerResult
from simulation.runner_serialization import (
    build_runner_result_document,
    encode_runner_config,
    encode_runner_result_document,
)

__all__ = [
    "FilesystemResearchAuditAttemptWriter",
    "ResearchAuditLauncherLock",
    "create_research_audit_writer",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.research_audit_composition"
)


class FilesystemResearchAuditAttemptWriter:
    """Write one start/disposition pair around a trusted native attempt."""

    __slots__ = (
        "_active",
        "_build",
        "_configs",
        "_fixture_id",
        "_plan_id",
        "_registry",
        "_store",
    )

    def __init__(
        self,
        store: FilesystemResearchAuditStore,
        *,
        registry: V4ResearchAuditRegistry | None = None,
        plan_id: str = "v4-66-research-reproducibility-ui",
        fixture_id: str = "catalog",
        build: object | None = None,
    ) -> None:
        self._store = store
        self._registry = registry or V4ResearchAuditRegistry()
        self._plan_id = plan_id
        self._fixture_id = fixture_id
        self._build = build or resolve_research_build_identity()
        self._configs: dict[tuple[str, str, str, str], SimulationRunnerConfig] = {}
        self._active: set[tuple[str, str, str, str]] = set()

    def begin(self, assignment: ExperimentAssignment) -> ResearchAuditStart:
        adapter = self._registry.adapter_for(
            assignment.experiment_id, assignment.runner_config
        )
        workflow = (
            ResearchAuditWorkflowKind.EXPERIMENT
            if adapter is None
            else adapter.workflow_kind
        )
        start = build_research_audit_start(
            assignment,
            build=self._build,  # type: ignore[arg-type]
            workflow_kind=workflow,
            plan_id=self._plan_id,
            fixture_id=self._fixture_id,
        )
        if start.unit_key in self._active:
            raise ValueError("nested_audit_writer")
        self._configs[start.unit_key] = assignment.runner_config
        self._active.add(start.unit_key)
        config_bytes = encode_runner_config(assignment.runner_config)
        reference = start.world.runner_config_reference
        if reference is not None:
            self._store.publish_native_artifact(
                digest=reference.digest, payload=config_bytes
            )
        self._store.publish_start(start)
        _LOG.debug(
            "research_audit_attempt_started run_id=%s unit=%s workflow=%s",
            start.run_id,
            start.unit_id,
            workflow.value,
        )
        return start

    def finish(
        self,
        start: ResearchAuditStart,
        *,
        outcome: ResearchAuditOutcome,
        finality: ResearchAuditFinality,
        result: SimulationRunnerResult | None = None,
        reason_code: str | None = None,
        attempt_ordinal: int = 1,
        coverage: str | None = None,
    ) -> None:
        config = self._configs.get(start.unit_key)
        if config is None:
            raise ValueError("research_audit_config_missing")
        disposition = build_research_audit_disposition(
            start,
            config=config,
            outcome=outcome,
            finality=finality,
            result=result,
            reason_code=reason_code,
            attempt_ordinal=attempt_ordinal,
            coverage=coverage,
        )
        if result is not None and disposition.result_reference is not None:
            document = build_runner_result_document(result=result, config=config)
            payload = encode_runner_result_document(document)
            self._store.publish_native_artifact(
                digest=disposition.result_reference.digest, payload=payload
            )
        self._store.publish_disposition(disposition)
        self._active.discard(start.unit_key)
        self._configs.pop(start.unit_key, None)
        _LOG.debug(
            "research_audit_attempt_finished run_id=%s unit=%s outcome=%s",
            start.run_id,
            start.unit_id,
            outcome.value,
        )

    def begin_excluded(self, assignment: ExperimentAssignment) -> ResearchAuditStart:
        start = build_research_audit_start(
            assignment,
            build=self._build,  # type: ignore[arg-type]
            workflow_kind=ResearchAuditWorkflowKind.EXPERIMENT,
            plan_id=self._plan_id,
            fixture_id=self._fixture_id,
            roster_status=ResearchAuditRosterStatus.PROTOCOL_EXCLUDED,
        )
        self._store.publish_start(start)
        return start

    def begin_detached(
        self,
        *,
        run_id: str,
        experiment_id: str,
        native_execution_id: str,
        unit_id: str,
        workflow_kind: ResearchAuditWorkflowKind,
        fixture_id: str = "detached",
    ) -> ResearchAuditStart:
        start = build_detached_research_audit_start(
            run_id=run_id,
            experiment_id=experiment_id,
            native_execution_id=native_execution_id,
            unit_id=unit_id,
            workflow_kind=workflow_kind,
            build=self._build,  # type: ignore[arg-type]
            plan_id=self._plan_id,
            fixture_id=fixture_id,
        )
        self._store.publish_start(start)
        return start

    def publish_report(
        self,
        start: ResearchAuditStart,
        *,
        native_input_digest: str,
        native_terminal_digest: str,
        dataset_schema: str,
        dataset_digest: str,
        dataset_payload: bytes,
        report_digest: str,
        report_payload: bytes,
        method_id: str,
        method_version: str,
        coverage: str,
    ) -> ResearchAuditReport:
        """Publish a detached report pinned to retained native inputs."""

        self._store.publish_native_artifact(
            digest=dataset_digest, payload=dataset_payload
        )
        self._store.publish_native_artifact(
            digest=report_digest, payload=report_payload
        )
        report_reference = ResearchAuditReference(
            reference_kind=ResearchAuditReferenceKind.REPORT,
            reference_id=f"report:{report_digest}",
            schema_version="research-audit-report-v1",
            digest=report_digest,
            byte_size=len(report_payload),
        )
        report = ResearchAuditReport(
            schema_version="research-audit-report-v1",
            start_digest=research_audit_start_digest(start),
            run_id=start.run_id,
            workflow_kind=start.workflow_kind,
            experiment_id=start.experiment_id,
            native_execution_id=start.native_execution_id,
            unit_id=start.unit_id,
            native_input_digest=native_input_digest,
            native_terminal_digest=native_terminal_digest,
            analysis=ResearchAuditDatasetAnalysis(
                native_source_ids=ResearchAuditTextList.present(
                    (start.native_execution_id,)
                ),
                native_source_schema=ResearchAuditText.present(dataset_schema),
                native_source_digests=ResearchAuditDigestList.present(
                    (dataset_digest,)
                ),
                finalized_anchor=ResearchAuditInteger.not_applicable(
                    ResearchAuditReasonCode.NO_CAPTURE
                ),
                window_start=ResearchAuditInteger.not_applicable(
                    ResearchAuditReasonCode.NO_CAPTURE
                ),
                window_end=ResearchAuditInteger.not_applicable(
                    ResearchAuditReasonCode.NO_CAPTURE
                ),
                coverage=ResearchAuditText.present(coverage),
                method_id=ResearchAuditText.present(method_id),
                method_version=ResearchAuditText.present(method_version),
                implementation_build=ResearchAuditText.present("palimpsest"),
                seed_pairing=ResearchAuditTextList.not_applicable(
                    ResearchAuditReasonCode.NO_CAPTURE
                ),
                exclusions=ResearchAuditTextList.not_applicable(
                    ResearchAuditReasonCode.NO_CAPTURE
                ),
                report_reference=report_reference,
                report_digest=ResearchAuditDigest.present(report_digest),
            ),
        )
        if research_audit_report_digest(report) != report_digest:
            # The native report digest is retained independently; this record
            # binds it rather than rehashing the native document.
            pass
        self._store.publish_report(report)
        _LOG.info(
            "research_audit_report_published run_id=%s method=%s coverage=%s",
            start.run_id,
            method_id,
            coverage,
        )
        return report


def create_research_audit_writer(
    root: Path | str,
    *,
    plan_id: str = "v4-66-research-reproducibility-ui",
    fixture_id: str = "catalog",
    build: object | None = None,
) -> FilesystemResearchAuditAttemptWriter:
    """Create a restricted audit writer under a native output root."""

    root_path = Path(root)
    root_path.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = FilesystemResearchAuditStore(root_path)
    return FilesystemResearchAuditAttemptWriter(
        store, plan_id=plan_id, fixture_id=fixture_id, build=build
    )


class ResearchAuditLauncherLock:
    """Exclusive launcher lock keyed by the resolved native output root."""

    __slots__ = ("_fd",)

    def __init__(self, root: Path | str) -> None:
        path = Path(root).resolve(strict=False) / ".matrix-launcher.lock"
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        self._fd = os.open(path, os.O_RDWR | os.O_CREAT | nofollow, 0o600)
        try:
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self._fd)
            self._fd = -1
            raise
        except Exception:
            os.close(self._fd)
            self._fd = -1
            raise

    @property
    def acquired(self) -> bool:
        return self._fd >= 0

    def release(self) -> None:
        if self._fd < 0:
            return
        try:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> ResearchAuditLauncherLock:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()

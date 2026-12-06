"""Read-only research-audit inspection and verification CLI."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Final

from persistence.research_audit_filesystem import (
    FilesystemResearchAuditStore,
    ResearchAuditStoreError,
)
from simulation.research_audit import (
    ResearchAuditFinality,
    ResearchAuditOutcome,
    ResearchAuditSummary,
    ResearchAuditWorkflowKind,
    research_audit_start_digest,
)

__all__ = ["add_research_audit_parser"]

_LOG: Final[logging.Logger] = logging.getLogger("research_runner.research_audit_cli")


def _identity(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--workflow-kind", default=None)
    parser.add_argument("--experiment-id", default=None)
    parser.add_argument("--execution-id", default=None)
    parser.add_argument("--report-digest", default=None)


def _select(
    store: FilesystemResearchAuditStore, args: argparse.Namespace
) -> tuple[ResearchAuditSummary, ...]:
    if args.run_id is not None:
        return store.list_for_run(args.run_id)
    if not (args.workflow_kind and args.experiment_id and args.execution_id):
        raise ValueError("identity_required")
    workflow = ResearchAuditWorkflowKind(args.workflow_kind)
    for experiment_id in store.list_experiments():
        for row in store.read_experiment(experiment_id):
            if (
                row.workflow_kind is workflow
                and row.experiment_id == args.experiment_id
                and row.native_execution_id == args.execution_id
            ):
                return (row,)
    return ()


def _summary_document(row: ResearchAuditSummary) -> dict[str, object]:
    return {
        "run_id": row.run_id,
        "workflow_kind": row.workflow_kind.value,
        "experiment_id": row.experiment_id,
        "native_execution_id": row.native_execution_id,
        "unit_id": row.unit_id,
        "unit_state": row.unit_state.value,
        "roster_status": row.roster_status.value,
        "attempt_count": row.attempt_count,
        "outcome": None if row.outcome is None else row.outcome.value,
        "finality": None if row.finality is None else row.finality.value,
        "coverage": row.coverage,
        "start_digest": row.start_digest,
        "latest_report_digest": row.latest_report_digest,
    }


def verify_summary(
    store: FilesystemResearchAuditStore, row: ResearchAuditSummary
) -> dict[str, object]:
    """Verify record integrity and report replay eligibility independently."""

    integrity = "verified"
    exact = "ineligible"
    notes: list[str] = []
    try:
        start = store.read_start(row.run_id, row.unit_key)
        dispositions = store.read_dispositions(row.run_id, row.unit_key)
        report = store.read_report(row.run_id, row.unit_key)
    except ResearchAuditStoreError as exc:
        return {
            "identity": _summary_document(row),
            "integrity": "invalid",
            "endpoint_verification": "unavailable",
            "objective_replay": "unavailable",
            "exact_reproduction": "ineligible",
            "reason_code": exc.reason_code,
            "notes": [],
        }
    if start is None:
        integrity = "incomplete"
        notes.append("start_missing")
    else:
        if research_audit_start_digest(start) != row.start_digest:
            integrity = "invalid"
            notes.append("start_digest_mismatch")
        ordinals = [item.native_attempt_ordinal for item in dispositions]
        if ordinals != list(range(1, len(ordinals) + 1)):
            integrity = "invalid"
            notes.append("attempt_ordinal_gap")
        for disposition in dispositions:
            if disposition.start_digest != row.start_digest:
                integrity = "invalid"
                notes.append("disposition_start_mismatch")
            if disposition.unit_key != row.unit_key:
                integrity = "invalid"
                notes.append("disposition_unit_mismatch")
        if report is not None and report.start_digest != row.start_digest:
            integrity = "invalid"
            notes.append("report_start_mismatch")
        for reference in (start.world.runner_config_reference,):
            if reference is not None:
                try:
                    store.read_native_artifact(reference.digest)
                except ResearchAuditStoreError:
                    integrity = "invalid"
                    notes.append("native_config_missing")
        for disposition in dispositions:
            for reference in disposition.native_artifacts:
                try:
                    store.read_native_artifact(reference.digest)
                except ResearchAuditStoreError:
                    integrity = "invalid"
                    notes.append("native_artifact_missing")
        if report is not None:
            try:
                store.read_native_artifact(report.analysis.report_reference.digest)  # type: ignore[union-attr]
            except (ResearchAuditStoreError, AttributeError):
                integrity = "invalid"
                notes.append("report_artifact_missing")
        completed = (
            bool(dispositions)
            and all(
                item.outcome is ResearchAuditOutcome.COMPLETED
                and item.finality is ResearchAuditFinality.NATIVE_TERMINAL
                for item in dispositions
            )
            and row.outcome is not None
        )
        policy = start.recording.mode.value
        build_attested = start.build.build_digest.value is not None
        if integrity == "verified" and completed and build_attested:
            exact = (
                "eligible"
                if policy in {"deterministic_fake", "replay"}
                else "ineligible"
            )
        elif integrity == "verified" and not completed:
            exact = "unproven"
    endpoint = "unavailable"
    objective = "unavailable"
    if report is not None:
        endpoint = "verified" if integrity == "verified" else "invalid"
    return {
        "identity": _summary_document(row),
        "integrity": integrity,
        "endpoint_verification": endpoint,
        "objective_replay": objective,
        "exact_reproduction": exact,
        "notes": notes,
    }


def _cmd_inspect(args: argparse.Namespace) -> int:
    store = FilesystemResearchAuditStore(Path(args.root))
    try:
        rows = _select(store, args)
    except (ValueError, ResearchAuditStoreError) as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}, sort_keys=True))
        return 2
    print(
        json.dumps(
            {"status": "ok", "summaries": [_summary_document(row) for row in rows]},
            sort_keys=True,
        )
    )
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    store = FilesystemResearchAuditStore(Path(args.root))
    try:
        rows = _select(store, args)
    except (ValueError, ResearchAuditStoreError) as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}, sort_keys=True))
        return 2
    if not rows:
        print(
            json.dumps(
                {"status": "missing", "reason": "identity_not_found"}, sort_keys=True
            )
        )
        return 2
    selected = rows
    if args.report_digest is not None:
        selected = tuple(
            row for row in rows if row.latest_report_digest == args.report_digest
        )
        if not selected:
            print(
                json.dumps(
                    {"status": "missing", "reason": "report_digest_not_found"},
                    sort_keys=True,
                )
            )
            return 2
    results = [verify_summary(store, row) for row in selected]
    invalid = any(result["integrity"] == "invalid" for result in results)
    incomplete = any(result["integrity"] != "verified" for result in results)
    print(json.dumps({"status": "ok", "results": results}, sort_keys=True))
    if invalid:
        return 1
    if incomplete:
        return 2
    return 0


def add_research_audit_parser(subparsers: object) -> None:
    parser = subparsers.add_parser(  # type: ignore[attr-defined]
        "research-audit", help="Inspect or verify retained research audits"
    )
    inner = parser.add_subparsers(dest="research_audit_command", required=True)
    inspect = inner.add_parser("inspect", help="Print redacted audit summaries")
    inspect.add_argument("root")
    _identity(inspect)
    inspect.set_defaults(func=_cmd_inspect)
    verify = inner.add_parser("verify", help="Verify retained audit identity")
    verify.add_argument("root")
    _identity(verify)
    verify.set_defaults(func=_cmd_verify)

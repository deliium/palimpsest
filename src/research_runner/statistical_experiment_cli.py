"""``palimpsest-matrix statistical`` discovery, run, resume, status, report."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path
from typing import Final

from experiments.statistical_design import (
    StatisticalDesignError,
    decode_statistical_study_spec,
)
from experiments.statistical_ledger import LedgerState, StatisticalLedgerSnapshot
from experiments.statistical_presets import statistical_presets_document
from research_runner.statistical_experiment_composition import (
    StudyExecutionError,
    StudyInterrupted,
    publish_study_report,
    read_ledger,
    resume_study,
    run_study,
)
from research_runner.statistical_experiment_store import (
    StudyBusyError,
    StudyIntegrityError,
    StudyStateError,
)

__all__ = ["add_statistical_experiment_parser"]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.statistical_experiment_cli"
)

_OPERATIONAL_STATE_CODES: Final[frozenset[str]] = frozenset(
    {
        "publication_failed",
        "scratch_create_failed",
        "directory_sync_failed",
        "lock_unavailable",
    }
)


def _print_json(document: object) -> None:
    sys.stdout.write(
        json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    )


def _safe_error(code: str) -> None:
    _LOG.error("statistical_cli_error reason_code=%s", code)
    sys.stderr.write(f"error: {code}\n")


def _provisional(snapshot: StatisticalLedgerSnapshot) -> bool:
    return any(
        entry.state in {LedgerState.PENDING, LedgerState.INTERRUPTED}
        for entry in snapshot.entries
    )


def _summary(snapshot: StatisticalLedgerSnapshot, *, command: str) -> dict[str, object]:
    counts = Counter(entry.state.value for entry in snapshot.entries)
    reasons = Counter(
        entry.exclusion_code
        for entry in snapshot.entries
        if entry.exclusion_code is not None
    )
    return {
        "status": "ok",
        "command": command,
        "study_digest": snapshot.study_digest,
        "ledger_digest": snapshot.ledger_digest,
        "provisional": _provisional(snapshot),
        "dispositions": {
            state.value: counts.get(state.value, 0) for state in LedgerState
        },
        "reasons": dict(sorted(reasons.items())),
        "rows": len(snapshot.entries),
    }


def _cmd_presets(args: argparse.Namespace) -> int:
    _print_json({"status": "ok", "presets": statistical_presets_document()})
    return 0


def _code_revision(args: argparse.Namespace) -> str | None:
    return getattr(args, "code_revision", None)


def _audit_writer(root: Path) -> object:
    from research_runner.research_audit_composition import (
        create_research_audit_writer,
    )

    return create_research_audit_writer(root / "audit", fixture_id="statistical-study")


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        payload = Path(args.spec).read_bytes()
    except OSError:
        _safe_error("spec_unreadable")
        return 1
    try:
        spec = decode_statistical_study_spec(payload)
        snapshot = run_study(
            spec,
            Path(args.root),
            code_revision=_code_revision(args),
            audit_writer=_audit_writer(Path(args.root)),
        )
    except StatisticalDesignError as exc:
        _safe_error(exc.code)
        return 2
    except StudyBusyError:
        _safe_error("study_busy")
        return 2
    except StudyIntegrityError:
        _safe_error("integrity_failure")
        return 2
    except StudyStateError as exc:
        _safe_error(exc.code)
        return 1 if exc.code in _OPERATIONAL_STATE_CODES else 2
    except StudyInterrupted:
        _safe_error("interrupted")
        return 130
    except StudyExecutionError:
        _safe_error("execution_error")
        return 1
    except KeyboardInterrupt:
        _safe_error("interrupted")
        return 130
    except OSError:
        _safe_error("io_error")
        return 1
    except (TypeError, ValueError):
        _safe_error("invalid_input")
        return 2
    except Exception:
        _safe_error("unexpected_error")
        return 1
    _print_json(_summary(snapshot, command="run"))
    return 0


def _cmd_resume(args: argparse.Namespace) -> int:
    try:
        snapshot = resume_study(
            Path(args.root),
            code_revision=_code_revision(args),
            audit_writer=_audit_writer(Path(args.root)),
        )
    except StudyBusyError:
        _safe_error("study_busy")
        return 2
    except StudyIntegrityError:
        _safe_error("integrity_failure")
        return 2
    except StudyStateError as exc:
        _safe_error(exc.code)
        return 1 if exc.code in _OPERATIONAL_STATE_CODES else 2
    except StudyInterrupted:
        _safe_error("interrupted")
        return 130
    except StudyExecutionError:
        _safe_error("execution_error")
        return 1
    except KeyboardInterrupt:
        _safe_error("interrupted")
        return 130
    except OSError:
        _safe_error("io_error")
        return 1
    except (TypeError, ValueError):
        _safe_error("invalid_input")
        return 2
    except Exception:
        _safe_error("unexpected_error")
        return 1
    _print_json(_summary(snapshot, command="resume"))
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    try:
        snapshot = read_ledger(Path(args.root))
    except StudyBusyError:
        _safe_error("study_busy")
        return 2
    except StudyIntegrityError:
        _safe_error("integrity_failure")
        return 2
    except StudyStateError as exc:
        _safe_error(exc.code)
        return 1 if exc.code in _OPERATIONAL_STATE_CODES else 2
    except OSError:
        _safe_error("io_error")
        return 1
    except (TypeError, ValueError):
        _safe_error("invalid_input")
        return 2
    except Exception:
        _safe_error("unexpected_error")
        return 1
    _print_json(_summary(snapshot, command="status"))
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    try:
        path, report = publish_study_report(
            Path(args.root),
            code_revision=_code_revision(args),
            audit_writer=_audit_writer(Path(args.root)),
        )
    except StudyBusyError:
        _safe_error("study_busy")
        return 2
    except StudyIntegrityError:
        _safe_error("integrity_failure")
        return 2
    except StudyStateError as exc:
        _safe_error(exc.code)
        return 1 if exc.code in _OPERATIONAL_STATE_CODES else 2
    except OSError:
        _safe_error("io_error")
        return 1
    except (TypeError, ValueError):
        _safe_error("invalid_input")
        return 2
    except Exception:
        _safe_error("unexpected_error")
        return 1
    _print_json(
        {
            "status": "ok",
            "command": "report",
            "report_path": str(path),
            "study_digest": report.study_digest,
            "ledger_digest": report.ledger_digest,
            "report_digest": report.report_digest(),
            "provisional": report.provisional,
            "status_label": "provisional" if report.provisional else "final",
        }
    )
    return 0


def add_statistical_experiment_parser(
    subparsers: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    """Register the sibling statistical command family."""

    statistical = subparsers.add_parser(
        "statistical",
        help="Run matched ensemble studies over reusable V4 presets",
    )
    nested = statistical.add_subparsers(dest="statistical_command", required=True)

    presets = nested.add_parser(
        "presets", help="Print canonical reusable preset descriptors"
    )
    presets.set_defaults(func=_cmd_presets)

    run = nested.add_parser("run", help="Freeze and run a new matched study")
    run.add_argument("--spec", required=True, help="statistical-study-spec-v1 JSON")
    run.add_argument("--root", required=True, help="Local research directory")
    run.add_argument(
        "--code-revision",
        default=argparse.SUPPRESS,
        help="Declared clean revision (7-64 lowercase hex)",
    )
    run.set_defaults(func=_cmd_run)

    resume = nested.add_parser(
        "resume", help="Re-freeze provenance and continue pending work"
    )
    resume.add_argument("--root", required=True, help="Local research directory")
    resume.add_argument(
        "--code-revision",
        default=argparse.SUPPRESS,
        help="Declared clean revision (7-64 lowercase hex)",
    )
    resume.set_defaults(func=_cmd_resume)

    status = nested.add_parser(
        "status", help="Verify the ledger and print disposition counts"
    )
    status.add_argument("--root", required=True, help="Local research directory")
    status.set_defaults(func=_cmd_status)

    report = nested.add_parser(
        "report", help="Verify retained evidence and publish the report"
    )
    report.add_argument("--root", required=True, help="Local research directory")
    report.add_argument(
        "--code-revision",
        default=argparse.SUPPRESS,
        help="Declared clean revision (7-64 lowercase hex)",
    )
    report.set_defaults(func=_cmd_report)

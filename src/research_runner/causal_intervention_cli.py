"""``palimpsest-matrix causal-interventions`` production CLI family."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Final

from experiments.causal_intervention_design_helpers import CausalDesignError
from research_runner.causal_intervention_composition import (
    compare_causal_study,
    freeze_causal_payload,
    inspect_causal_study,
    presets_document,
    resume_causal_study,
    run_causal_study,
    verify_causal_study,
)
from research_runner.causal_intervention_store import (
    CausalStoreIntegrityError,
    CausalStoreStateError,
)

__all__ = ["add_causal_intervention_parser"]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.causal_intervention_cli"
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


def _error(code: str) -> None:
    _LOG.error("causal_cli_error reason_code=%s", code)
    sys.stderr.write(f"error: {code}\n")


def _cmd_list(args: argparse.Namespace) -> int:
    _print_json({"status": "ok", "presets": presets_document()})
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        payload = Path(args.spec).read_bytes()
    except OSError:
        _error("spec_unreadable")
        return 1
    try:
        prepared = freeze_causal_payload(
            payload, code_revision=getattr(args, "code_revision", None)
        )
        digest, report = run_causal_study(prepared, artifact_root=args.artifact_root)
    except CausalDesignError as exc:
        _error(exc.code)
        return 2
    except CausalStoreIntegrityError:
        _error("integrity_failure")
        return 2
    except CausalStoreStateError as exc:
        _error(exc.code)
        return 2
    except Exception:
        _error("execution_error")
        return 1
    _print_json(
        {
            "status": "ok",
            "command": "run",
            "ensemble_digest": prepared.manifest.ensemble_digest,
            "report_digest": digest,
            "provisional": report["provisional"],
            "status_counts": report["status_counts"],
        }
    )
    return 0


def _cmd_resume(args: argparse.Namespace) -> int:
    try:
        digest, report = resume_causal_study(
            artifact_root=args.artifact_root, ensemble_id=args.ensemble_id
        )
    except CausalStoreIntegrityError:
        _error("integrity_failure")
        return 2
    except CausalStoreStateError as exc:
        _error(exc.code)
        return 2
    except Exception:
        _error("execution_error")
        return 1
    _print_json(
        {
            "status": "ok",
            "command": "resume",
            "report_digest": digest,
            "status_counts": report["status_counts"],
        }
    )
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    try:
        document = inspect_causal_study(
            artifact_root=args.artifact_root, ensemble_id=args.ensemble_id
        )
    except CausalStoreIntegrityError:
        _error("integrity_failure")
        return 2
    except CausalStoreStateError as exc:
        _error(exc.code)
        return 2
    _print_json({"status": "ok", "command": "inspect", **document})
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    try:
        document = verify_causal_study(
            artifact_root=args.artifact_root, ensemble_id=args.ensemble_id
        )
    except CausalStoreIntegrityError:
        _error("integrity_failure")
        return 1
    except CausalStoreStateError as exc:
        _error(exc.code)
        return 2
    _print_json({"status": "ok", "command": "verify", **document})
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    try:
        from research_runner.research_audit_composition import (
            create_research_audit_writer,
        )

        digest, report = compare_causal_study(
            artifact_root=args.artifact_root,
            ensemble_id=args.ensemble_id,
            audit_writer=create_research_audit_writer(
                Path(args.artifact_root) / "audit", fixture_id="causal-study"
            ),
        )
    except CausalStoreIntegrityError:
        _error("integrity_failure")
        return 1
    except CausalStoreStateError as exc:
        _error(exc.code)
        return 2
    _print_json(
        {
            "status": "ok",
            "command": "compare",
            "report_digest": digest,
            "provisional": report["provisional"],
            "contrasts": report["contrasts"],
        }
    )
    return 0


def add_causal_intervention_parser(subparsers: object) -> None:
    parser = subparsers.add_parser(  # type: ignore[attr-defined]
        "causal-interventions",
        help="run matched V4-65 causal intervention ensembles",
    )
    inner = parser.add_subparsers(dest="causal_command", required=True)

    listing = inner.add_parser("list", help="list registered presets")
    listing.set_defaults(func=_cmd_list)

    run = inner.add_parser("run", help="freeze and execute a study")
    run.add_argument("--spec", required=True)
    run.add_argument("--artifact-root", required=True)
    run.add_argument("--code-revision", default=None)
    run.set_defaults(func=_cmd_run)

    for name, handler in (
        ("resume", _cmd_resume),
        ("inspect", _cmd_inspect),
        ("verify", _cmd_verify),
        ("compare", _cmd_compare),
    ):
        command = inner.add_parser(name)
        command.add_argument("--artifact-root", required=True)
        command.add_argument("--ensemble-id", required=True)
        command.set_defaults(func=handler)

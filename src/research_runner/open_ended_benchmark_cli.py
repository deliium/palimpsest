"""CLI helpers for the V4-67 open-ended civilizations benchmark."""

from __future__ import annotations

import argparse
import logging
import re
import sys
from typing import Final

from experiments.generational_artifacts import (
    GenerationalArtifactError,
    source_identity_preflight,
)
from experiments.open_ended_benchmark_models import (
    OPEN_ENDED_MECHANISM_SEED,
    OPEN_ENDED_RESEARCH_SEEDS,
    OpenEndedBenchmarkError,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import cases, registry
from research_runner import open_ended_benchmark_composition as composition
from research_runner.open_ended_benchmark_store import OpenEndedStoreError

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.open_ended_benchmark_cli"
)
_SHA256: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")


class OpenEndedCliError(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def add_open_ended_benchmark_parser(
    sub: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    parser = sub.add_parser(
        "open-ended-benchmark",
        help="List, run, resume, inspect, verify or compare V4-67 artifacts",
    )
    bench = parser.add_subparsers(dest="open_ended_command", required=True)

    list_p = bench.add_parser("list", help="List case, check, lane and profile IDs")
    list_p.set_defaults(benchmark_func=_cmd_list, func=execute_cli)

    run_p = bench.add_parser("run", help="Execute a frozen profile selection")
    run_p.add_argument("--root", required=True)
    run_p.add_argument("--profile", choices=("mechanism", "research"), required=True)
    run_p.add_argument("--source-revision", required=True)
    run_p.add_argument("--source-clean", action="store_true")
    run_p.add_argument("--source-artifact-digest", default=None)
    run_p.add_argument("--case", action="append", default=None)
    run_p.add_argument("--seed", action="append", type=int, default=None)
    run_p.set_defaults(benchmark_func=_cmd_run, func=execute_cli)

    resume_p = bench.add_parser("resume", help="Resume missing/interrupted cells")
    resume_p.add_argument("--root", required=True)
    resume_p.set_defaults(benchmark_func=_cmd_resume, func=execute_cli)

    inspect_p = bench.add_parser("inspect", help="Show retained cell counts")
    inspect_p.add_argument("--root", required=True)
    inspect_p.set_defaults(benchmark_func=_cmd_inspect, func=execute_cli)

    verify_p = bench.add_parser("verify", help="Verify retained artifacts")
    verify_p.add_argument("--root", required=True)
    verify_p.add_argument("--require-complete", action="store_true")
    verify_p.set_defaults(benchmark_func=_cmd_verify, func=execute_cli)

    compare_p = bench.add_parser(
        "compare", help="Publish a repeated-seed incidence report"
    )
    compare_p.add_argument("--root", required=True)
    compare_p.set_defaults(benchmark_func=_cmd_compare, func=execute_cli)


def _source_identity(args: argparse.Namespace) -> dict[str, object]:
    digest = args.source_artifact_digest
    clean = bool(args.source_clean)
    if clean and digest is not None:
        raise OpenEndedCliError("source_assertion_ambiguous")
    if not args.source_revision:
        raise OpenEndedCliError("missing_source_revision")
    if not clean and digest is None:
        raise OpenEndedCliError("clean_source_assertion_required")
    if digest is not None and not _SHA256.match(digest):
        raise OpenEndedCliError("invalid_source_artifact_digest")
    try:
        return source_identity_preflight(
            code_revision=args.source_revision,
            source_clean=clean,
            source_artifact_digest=digest,
        )
    except GenerationalArtifactError as exc:
        raise OpenEndedCliError(exc.code) from exc


def _cmd_list(args: argparse.Namespace) -> int:
    del args
    items = registry()
    for case in cases():
        for variant in case.variants:
            print(
                "\t".join(
                    (
                        case.case_id,
                        case.domain.value,
                        variant.variant_id,
                        variant.lane.value,
                        variant.execution_policy.value,
                        ",".join(variant.required_checks),
                    )
                )
            )
    print(f"suite={items.suite_id} version={items.suite_version}")
    print(f"mechanism_seed={OPEN_ENDED_MECHANISM_SEED}")
    print(f"research_seeds={','.join(str(seed) for seed in OPEN_ENDED_RESEARCH_SEEDS)}")
    return 0


def _select_profile(args: argparse.Namespace) -> OpenEndedProfile:
    try:
        return OpenEndedProfile(args.profile)
    except ValueError as exc:
        raise OpenEndedCliError("invalid_profile") from exc


def _cmd_run(args: argparse.Namespace) -> int:
    profile = _select_profile(args)
    if args.case:
        known = {case.case_id for case in cases()}
        unknown = sorted(set(args.case) - known)
        if unknown:
            raise OpenEndedCliError("unknown_case")
        if len(set(args.case)) != len(args.case):
            raise OpenEndedCliError("duplicate_case")
    if args.seed:
        if profile is OpenEndedProfile.MECHANISM:
            if tuple(args.seed) != (OPEN_ENDED_MECHANISM_SEED,):
                raise OpenEndedCliError("invalid_seed_selection")
        elif any(seed not in OPEN_ENDED_RESEARCH_SEEDS for seed in args.seed):
            raise OpenEndedCliError("invalid_seed_selection")
        if len(set(args.seed)) != len(args.seed):
            raise OpenEndedCliError("duplicate_seed")
    source_identity = _source_identity(args)
    summary = composition.run_profile(
        root=args.root,
        profile=profile,
        source_revision=str(source_identity["code_revision"]),
        source_clean=bool(source_identity["source_clean"]),
        source_artifact_digest=(
            None
            if source_identity["source_artifact_digest"] is None
            else str(source_identity["source_artifact_digest"])
        ),
        case_ids=tuple(args.case) if args.case else None,
        seeds=tuple(args.seed) if args.seed else None,
    )
    print(f"assignments={summary['assignments']} cells={summary['cells']}")
    return 0


def _cmd_resume(args: argparse.Namespace) -> int:
    summary = composition.resume_profile(root=args.root)
    print(f"assignments={summary['assignments']} cells={summary['cells']}")
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    summary = composition.inspect_profile(root=args.root)
    print(
        f"assignments={summary['assignments']} cells={summary['cells']} "
        f"execution_status={summary['execution_status']} "
        f"evidence={summary['evidence']}"
    )
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    result = composition.verify_profile(
        root=args.root, require_complete=bool(args.require_complete)
    )
    missing = result.get("missing")
    incomplete = result.get("incomplete")
    missing_count = len(missing) if isinstance(missing, (list, tuple)) else 0
    incomplete_count = len(incomplete) if isinstance(incomplete, (list, tuple)) else 0
    print(
        f"complete={result['complete']} cells={result['cells']} "
        f"missing={missing_count} incomplete={incomplete_count}"
    )
    return 0 if result["complete"] or not args.require_complete else 1


def _cmd_compare(args: argparse.Namespace) -> int:
    result = composition.compare_profile(root=args.root)
    print(
        f"contrast_id={result['contrast_id']} values={result['values']} "
        f"exclusions={result['exclusions']} hash={result['artifact_hash']}"
    )
    return 0


def execute_cli(args: argparse.Namespace) -> int:
    try:
        return int(args.benchmark_func(args))
    except OpenEndedCliError as exc:
        _LOG.error("open_ended_cli_preflight_failed reason_code=%s", exc.code)
        print(f"invalid_preflight={exc.code}", file=sys.stderr)
        return 2
    except (
        OpenEndedBenchmarkError,
        OpenEndedStoreError,
        composition.OpenEndedCompositionError,
    ) as exc:
        code = getattr(exc, "code", "benchmark_failed")
        _LOG.error("open_ended_cli_failed reason_code=%s", code)
        print(f"failed_gate={code}", file=sys.stderr)
        return 1


__all__ = [
    "OpenEndedCliError",
    "add_open_ended_benchmark_parser",
    "execute_cli",
]

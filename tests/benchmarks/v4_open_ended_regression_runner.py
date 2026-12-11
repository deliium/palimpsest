"""Execute closed V4-67 legacy regression lanes and seal metadata receipts.

Usage:
    python -m tests.benchmarks.v4_open_ended_regression_runner --list
    python -m tests.benchmarks.v4_open_ended_regression_runner \
        --lane full-default --lane v1 --output /path/to/receipts

The runner never logs credentials and never writes native artifacts into Git.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from tests.benchmarks.v4_open_ended_regression import (
    LANE_IDS,
    REGRESSION_LANES,
    RegressionLane,
    build_receipt,
    evaluate_receipt,
    receipt_document,
)

_ROOT = Path(__file__).resolve().parents[2]
_SOURCE_ROOTS = (
    "src",
    "tests",
    "clients",
    "alembic",
    "pyproject.toml",
    "alembic.ini",
    "Dockerfile",
    "compose.yaml",
    "compose.dev.yaml",
    "compose.civilization.yaml",
    "uv.lock",
)
_CREDENTIAL_RE = re.compile(r"(token|password|secret|credential|key)", re.IGNORECASE)


def _git(*args: str) -> str:
    return subprocess.check_output(("git", *args), cwd=_ROOT).decode().strip()


def source_identity(
    *, database_configured: bool, image: str | None
) -> dict[str, object]:
    files: dict[str, str] = {}
    listed = _git(
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        "--",
        *_SOURCE_ROOTS,
    )
    for relative in sorted(set(listed.split("\x00")) - {""}):
        path = _ROOT / relative
        if path.is_file() and not path.is_symlink():
            files[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    digest = hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    image_digest = None
    if image:
        try:
            image_digest = subprocess.check_output(
                ("docker", "image", "inspect", image, "--format", "{{.Id}}"),
                cwd=_ROOT,
                stderr=subprocess.DEVNULL,
            ).decode().strip()
        except (OSError, subprocess.CalledProcessError):
            image_digest = None
    return {
        "code_revision": _git("rev-parse", "HEAD"),
        "source_clean": not bool(_git("status", "--porcelain")),
        "source_digest": digest,
        "source_file_count": len(files),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "database_configured": database_configured,
        "container_image": image,
        "container_image_digest": image_digest,
    }


def _blocked_reason(lane: RegressionLane, database_url: str | None) -> str | None:
    if lane.requires_database and not database_url:
        return "database_unconfigured"
    if lane.requires_godot and not _which("godot"):
        return "godot_toolchain_unavailable"
    if lane.requires_node and not _which("pnpm"):
        return "node_toolchain_unavailable"
    if lane.requires_compose and not _which("docker"):
        return "container_runtime_unavailable"
    if lane.requires_playwright:
        from importlib.util import find_spec

        if find_spec("playwright") is None:
            return "playwright_unavailable"
    return None


def _which(name: str) -> str | None:
    from shutil import which

    return which(name)


def _safe_args(args: tuple[str, ...]) -> list[str]:
    return [
        "<redacted>" if _CREDENTIAL_RE.search(value) else value for value in args
    ]


def _run(
    arguments: tuple[str, ...],
    *,
    environment: dict[str, str],
    stdout_path: Path,
    stderr_path: Path,
    timeout_seconds: float,
) -> tuple[int, float]:
    started = time.monotonic()
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        try:
            completed = subprocess.run(
                arguments,
                cwd=_ROOT,
                env=environment,
                stdout=out,
                stderr=err,
                timeout=timeout_seconds,
                check=False,
            )
            return completed.returncode, time.monotonic() - started
        except subprocess.TimeoutExpired:
            return 124, time.monotonic() - started


def _lane_command(lane: RegressionLane) -> tuple[str, ...]:
    if lane.mode != "pytest":
        return lane.command
    return (sys.executable, "-m", "pytest", *lane.command[1:])


def _collect_preflight(
    lane: RegressionLane, output: Path, environment: dict[str, str]
) -> tuple[int, int]:
    (output / "pytest-tmp").mkdir(parents=True, exist_ok=True)
    base = _lane_command(lane)
    command = (
        *base,
        "--collect-only",
        "-q",
        f"--basetemp={output / 'pytest-tmp'}",
    )
    code, _ = _run(
        command,
        environment=environment,
        stdout_path=output / "collect.stdout",
        stderr_path=output / "collect.stderr",
        timeout_seconds=1800,
    )
    text = (output / "collect.stdout").read_text(errors="replace")
    counts = re.findall(r"(\d+) tests? collected", text)
    if not counts:
        counts = re.findall(r"collected (\d+) items?", text)
    if counts:
        return code, int(counts[-1])
    per_file = [int(value) for value in re.findall(r":\s*(\d+)\s*$", text, re.M)]
    return code, sum(per_file)


def _junit_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _plugin_receipt(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text())
    if type(value) is not dict or value.get("schema") != "open-ended-pytest-receipt-v2":
        raise ValueError("invalid_pytest_receipt")
    return value


def _artifact_digests(directory: Path, names: tuple[str, ...]) -> dict[str, str]:
    digests: dict[str, str] = {}
    for name in names:
        matches = sorted(path for path in directory.rglob(name) if path.is_file())
        if not matches:
            continue
        digests[name] = hashlib.sha256(
            b"".join(path.read_bytes() for path in matches)
        ).hexdigest()
    return digests


def _environment(database_url: str | None, image: str | None) -> dict[str, object]:
    return {
        "python": sys.version.split()[0],
        "database": "configured" if database_url else "unavailable",
        "container_image": image or "none",
        "cwd": str(_ROOT),
    }


def run_lane(
    lane: RegressionLane,
    *,
    root: Path,
    expected_source: dict[str, object],
    database_url: str | None,
    image: str | None,
) -> dict[str, Any]:
    directory = root / lane.lane_id
    directory.mkdir(parents=True, exist_ok=False)
    reason = _blocked_reason(lane, database_url)
    if reason is not None:
        document: dict[str, Any] = {
            "schema": "open-ended-regression-receipt-v2",
            "lane_id": lane.lane_id,
            "version": lane.version,
            "mode": lane.mode,
            "status": "blocked",
            "reason_code": reason,
            "source_identity": expected_source,
            "args": _safe_args(lane.command),
            "environment": _environment(database_url, image),
        }
        (directory / "receipt.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n"
        )
        return document
    environment = dict(os.environ)
    environment.pop("PALIMPSEST_DATABASE_URL", None)
    # Host smoke/diagnostic toggles must not leak into closed regression lanes.
    environment.pop("PALIMPSEST_OPEN_ENDED_BENCHMARK_SMOKE", None)
    environment.pop("PALIMPSEST_SCALE_BENCH_EXTENDED", None)
    environment.pop("PALIMPSEST_V463_DENSE_WORKLOAD", None)
    if database_url is not None:
        environment["PALIMPSEST_TEST_DATABASE_URL"] = database_url
    environment["PALIMPSEST_V4_RECEIPT"] = str(directory / "pytest-receipt.json")
    if image:
        environment["PALIMPSEST_API_IMAGE"] = image
    if lane.requires_compose:
        environment["PALIMPSEST_V3_ACCEPTANCE_REQUIRED"] = "1"
    if lane.lane_id == "v3-benchmark":
        environment["PALIMPSEST_V3_BENCHMARK_ROOT"] = str(
            directory / "benchmark-root"
        )
        environment["PALIMPSEST_V3_SOURCE_REVISION"] = str(
            expected_source["code_revision"]
        )
        environment["PALIMPSEST_V3_SOURCE_ARTIFACT_DIGEST"] = str(
            expected_source["source_digest"]
        )
        environment["PALIMPSEST_V3_BENCHMARK_TIMEOUT_SECONDS"] = "3600"
    if lane.lane_id == "v3-scale":
        environment["PALIMPSEST_SCALE_BENCH_OUTPUT"] = str(directory / "scale")
        environment["PALIMPSEST_SCALE_BENCH_TIMEOUT_SECONDS"] = "14400"
        environment["PALIMPSEST_SCALE_BENCH_MAX_RSS_MB"] = "4096"
    environment["PYTHONHASHSEED"] = "0"
    if lane.mode == "pytest":
        preflight_code, preflight_collected = _collect_preflight(
            lane, directory, environment
        )
        if preflight_code != 0 or preflight_collected <= 0:
            document = {
                "schema": "open-ended-regression-receipt-v2",
                "lane_id": lane.lane_id,
                "version": lane.version,
                "mode": lane.mode,
                "status": "failed",
                "reason_code": "collect_preflight_failed",
                "preflight_collected": preflight_collected,
                "source_identity": expected_source,
                "args": _safe_args(lane.command),
                "environment": _environment(database_url, image),
            }
            (directory / "receipt.json").write_text(
                json.dumps(document, indent=2, sort_keys=True) + "\n"
            )
            return document
        junit = directory / "junit.xml"
        (directory / "pytest-tmp").mkdir(parents=True, exist_ok=True)
        command = (
            *_lane_command(lane),
            f"--basetemp={directory / 'pytest-tmp'}",
            f"--junitxml={junit}",
            "-p",
            "tests.benchmarks.v4_open_ended_pytest_receipt",
        )
        code, duration = _run(
            command,
            environment=environment,
            stdout_path=directory / "stdout.log",
            stderr_path=directory / "stderr.log",
            timeout_seconds=4 * 60 * 60,
        )
        receipt_path = directory / "pytest-receipt.json"
        if not receipt_path.is_file():
            document = {
                "schema": "open-ended-regression-receipt-v2",
                "lane_id": lane.lane_id,
                "version": lane.version,
                "mode": lane.mode,
                "status": "failed",
                "reason_code": "receipt_missing",
                "source_identity": expected_source,
                "args": _safe_args(lane.command),
                "environment": _environment(database_url, image),
            }
            (directory / "receipt.json").write_text(
                json.dumps(document, indent=2, sort_keys=True) + "\n"
            )
            return document
        value = _plugin_receipt(receipt_path)
        receipt = build_receipt(
            lane=lane,
            source_identity=expected_source,
            exit_code=code,
            collected=int(value["collected"]),
            selected=int(value["selected"]),
            passed=int(value["passed"]),
            failed=int(value["failed"]),
            skipped=int(value["skipped"]),
            xfailed=int(value["xfailed"]),
            node_ids=tuple(value["node_ids"]),
            junit_digest=_junit_digest(junit) if junit.is_file() else "0" * 64,
            duration_seconds=duration,
            allowed_diagnostics=lane.allowed_diagnostics,
            skipped_nodes=tuple(value["skipped_nodes"]),
            environment=_environment(database_url, image),
        )
        if preflight_collected != receipt.collected:
            status = "failed"
            reason_code: str | None = "collect_execution_mismatch"
        else:
            status = evaluate_receipt(
                receipt, lane, expected_source=expected_source
            )
            reason_code = None if status in ("passed", "diagnostic") else "lane_failed"
        document = {
            **receipt_document(receipt, lane, status),
            "reason_code": reason_code,
            "preflight_collected": preflight_collected,
        }
    else:
        command = tuple(
            str(directory) if value == "{output}" else value
            for value in lane.command
        )
        code, duration = _run(
            command,
            environment=environment,
            stdout_path=directory / "stdout.log",
            stderr_path=directory / "stderr.log",
            timeout_seconds=4 * 60 * 60,
        )
        artifacts = _artifact_digests(directory, lane.required_artifacts)
        receipt = build_receipt(
            lane=lane,
            source_identity=expected_source,
            exit_code=code,
            collected=0,
            selected=0,
            passed=0,
            failed=0 if code == 0 else 1,
            skipped=0,
            xfailed=0,
            node_ids=(),
            junit_digest=hashlib.sha256(b"").hexdigest(),
            duration_seconds=duration,
            environment=_environment(database_url, image),
            artifact_digests=artifacts,
        )
        status = evaluate_receipt(receipt, lane, expected_source=expected_source)
        document = receipt_document(receipt, lane, status)
        document["reason_code"] = None if status == "passed" else "command_failed"
    (directory / "receipt.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n"
    )
    return document


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lane", action="append", default=[])
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--output", type=Path, required=False)
    parser.add_argument(
        "--database-url", default=os.environ.get("PALIMPSEST_TEST_DATABASE_URL")
    )
    parser.add_argument("--image", default=os.environ.get("PALIMPSEST_API_IMAGE"))
    arguments = parser.parse_args(argv)
    if arguments.list:
        print("\n".join(LANE_IDS))
        return 0
    selected = (
        REGRESSION_LANES
        if arguments.all
        else tuple(
            lane for lane in REGRESSION_LANES if lane.lane_id in set(arguments.lane)
        )
    )
    if not selected:
        parser.error("select --all or at least one --lane")
    if arguments.output is None:
        parser.error("--output is required")
    root = arguments.output.resolve()
    if root.is_relative_to(_ROOT):
        parser.error("--output must be outside the repository")
    root.mkdir(parents=True, exist_ok=False)
    expected_source = source_identity(
        database_configured=bool(arguments.database_url), image=arguments.image
    )
    (root / "source.json").write_text(
        json.dumps(expected_source, indent=2, sort_keys=True) + "\n"
    )
    summary: list[dict[str, Any]] = []
    for lane in selected:
        document = run_lane(
            lane,
            root=root,
            expected_source=expected_source,
            database_url=arguments.database_url,
            image=arguments.image,
        )
        summary.append(
            {
                "lane_id": document["lane_id"],
                "status": document["status"],
                "reason_code": document.get("reason_code"),
            }
        )
        reason = document.get("reason_code") or ""
        print(f"{document['lane_id']}: {document['status']} {reason}")
    (root / "summary.json").write_text(
        json.dumps(
            {
                "schema": "open-ended-regression-summary-v1",
                "source_identity": expected_source,
                "lanes": summary,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    required_pass = all(
        item["status"] in ("passed", "diagnostic") for item in summary
    )
    return 0 if required_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())

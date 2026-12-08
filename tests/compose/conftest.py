"""Shared published-image fixtures for V2 and generational browser acceptance."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Generator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from infrastructure.settings import redact_secrets
from tests.compose.acceptance import require_prerequisite
from tests.compose.source_identity import parse_source_identity_labels

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "compose.yaml"
SEED_SCRIPT = ROOT / "tests" / "compose" / "seed_generational_evidence.py"
CIVILIZATION_SEED = ROOT / "tests" / "compose" / "seed_civilization_evidence.py"
CIVILIZATION_PRODUCER = ROOT / "tests" / "compose" / "start_civilization.py"
CIVILIZATION_OVERRIDE = ROOT / "compose.civilization.yaml"
BENCHMARK_PRODUCER = ROOT / "tests" / "compose" / "start_v3_benchmark.py"
OPEN_ENDED_PRODUCER = ROOT / "tests" / "compose" / "start_open_ended_benchmark.py"
BENCHMARK_MATRIX_FIXTURE = (
    ROOT / "tests" / "fixtures" / "matrices" / "v2-benchmark-suite.json"
)


def docker_cli() -> str:
    docker = shutil.which("docker")
    if docker is None:
        require_prerequisite("docker CLI is not available")
    return docker


def playwright_api() -> Any:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        require_prerequisite("playwright is not installed")
    return sync_playwright


def _database_image() -> str:
    for line in COMPOSE_FILE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("image: pgvector/"):
            return stripped.split("image:", 1)[1].strip()
    raise AssertionError("database image pin missing")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _run(args: list[str], *, env: dict[str, str], check: bool = True) -> None:
    completed = subprocess.run(
        args, cwd=str(ROOT), env=env, check=False, capture_output=True, text=True
    )
    if check and completed.returncode != 0:
        pytest.fail(redact_secrets(completed.stdout + completed.stderr))


@dataclass(frozen=True, slots=True)
class GenerationalStack:
    project: str
    base_url: str
    image: str
    env: dict[str, str]
    lineage_root: Path
    control_token: str
    inspection_token: str
    debug_token: str
    lineage_enabled: bool
    civilization_root: Path | None = None
    benchmark_root: Path | None = None
    matrix_root: Path | None = None
    diplomacy_conflict_root: Path | None = None
    borders_root: Path | None = None
    diplomacy_root: Path | None = None
    organized_conflict_root: Path | None = None
    economy_root: Path | None = None
    hypotheses_root: Path | None = None
    models_root: Path | None = None
    diffusion_root: Path | None = None
    theories_root: Path | None = None
    institutions_root: Path | None = None
    culture_knowledge_root: Path | None = None
    comparison_root: Path | None = None
    research_audit_root: Path | None = None
    research_report_root: Path | None = None
    compose_files: tuple[Path, ...] = (COMPOSE_FILE,)


def _generational_stack(
    tmp_path: Path,
    *,
    lineage_enabled: bool,
    civilization_enabled: bool = False,
    benchmark_enabled: bool = False,
) -> Generator[GenerationalStack, None, None]:
    image = os.environ.get("PALIMPSEST_API_IMAGE", "").strip()
    if not image:
        require_prerequisite("PALIMPSEST_API_IMAGE is not set")
    docker = docker_cli()
    playwright_api()
    project = f"palimpsest-gen-{secrets.token_hex(4)}"
    port = str(_free_port())
    lineage_root = tmp_path / "lineage"
    lineage_root.mkdir()
    lineage_root.chmod(0o777)
    civilization_root = tmp_path / "civilization"
    civilization_root.mkdir()
    civilization_root.chmod(0o777)
    benchmark_root = tmp_path / "benchmark"
    benchmark_root.mkdir()
    benchmark_root.chmod(0o777)
    matrix_root = tmp_path / "matrices"
    matrix_root.mkdir()
    matrix_root.chmod(0o777)
    diplomacy_conflict_root = tmp_path / "diplomacy_conflict"
    diplomacy_conflict_root.mkdir()
    diplomacy_conflict_root.chmod(0o777)
    borders_root = tmp_path / "borders"
    borders_root.mkdir()
    borders_root.chmod(0o777)
    diplomacy_root = tmp_path / "diplomacy"
    diplomacy_root.mkdir()
    diplomacy_root.chmod(0o777)
    organized_conflict_root = tmp_path / "organized_conflict"
    organized_conflict_root.mkdir()
    organized_conflict_root.chmod(0o777)
    economy_root = tmp_path / "economy"
    economy_root.mkdir()
    economy_root.chmod(0o777)
    hypotheses_root = tmp_path / "hypotheses"
    hypotheses_root.mkdir()
    hypotheses_root.chmod(0o777)
    models_root = tmp_path / "models"
    models_root.mkdir()
    models_root.chmod(0o777)
    diffusion_root = tmp_path / "diffusion"
    diffusion_root.mkdir()
    diffusion_root.chmod(0o777)
    theories_root = tmp_path / "theories"
    theories_root.mkdir()
    theories_root.chmod(0o777)
    institutions_root = tmp_path / "institutions"
    institutions_root.mkdir()
    institutions_root.chmod(0o777)
    culture_knowledge_root = tmp_path / "culture-knowledge"
    culture_knowledge_root.mkdir()
    culture_knowledge_root.chmod(0o777)
    comparison_root = tmp_path / "comparison"
    comparison_root.mkdir()
    comparison_root.chmod(0o777)
    research_audit_root = tmp_path / "research-audit"
    research_audit_root.mkdir()
    research_audit_root.chmod(0o777)
    research_report_root = tmp_path / "research-report"
    research_report_root.mkdir()
    research_report_root.chmod(0o777)
    control = secrets.token_urlsafe(32)
    inspection = secrets.token_urlsafe(32)
    debug = secrets.token_urlsafe(32)
    env = os.environ.copy()
    env.update(
        {
            "PALIMPSEST_API_IMAGE": image,
            "PALIMPSEST_API_PUBLISH_PORT": port,
            "PALIMPSEST_ACCEPT_CONTROL": control,
            "PALIMPSEST_ACCEPT_INSPECTION": inspection,
            "PALIMPSEST_ACCEPT_DEBUG": debug,
            "PALIMPSEST_ACCEPT_AGENT_VISIBLE": secrets.token_urlsafe(32),
            "PALIMPSEST_CIVILIZATION_HOST_ROOT": str(civilization_root),
            "PALIMPSEST_CIVILIZATION_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_V458_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_OBSERVER_ECONOMY_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_SCIENTIFIC_HYPOTHESES_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_SCIENTIFIC_MODELS_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_SCIENCE_DIFFUSION_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_COMPETING_THEORIES_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_OBSERVER_INSTITUTIONS_CURSOR_KEY": secrets.token_urlsafe(32),
            "PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_CURSOR_KEY": (
                secrets.token_urlsafe(32)
            ),
            "PALIMPSEST_OBSERVER_COMPARISON_CURSOR_KEY": (secrets.token_urlsafe(32)),
            "PALIMPSEST_RESEARCH_CURSOR_KEY": secrets.token_urlsafe(32),
        }
    )
    env["PALIMPSEST_API_INSPECTION_CREDENTIAL"] = inspection
    env["PALIMPSEST_API_DEBUG_ENABLED"] = "true"
    env["PALIMPSEST_API_DEBUG_CREDENTIAL"] = debug
    override = tmp_path / "compose.override.yaml"
    dsn = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"
    lines = [
        "services:",
        "  db:",
        "    environment:",
        '      POSTGRES_DB: "palimpsest_test"',
        "    healthcheck:",
        '      test: ["CMD-SHELL", "pg_isready -U palimpsest -d palimpsest_test"]',
        "  migrate:",
        "    environment:",
        f'      PALIMPSEST_DATABASE_URL: "{dsn}"',
        "  api:",
        "    environment:",
        f'      PALIMPSEST_DATABASE_URL: "{dsn}"',
        '      PALIMPSEST_API_AUTH_REQUIRED: "true"',
        '      PALIMPSEST_API_CONTROL_CREDENTIAL: "${PALIMPSEST_ACCEPT_CONTROL}"',
        '      PALIMPSEST_API_INSPECTION_CREDENTIAL: "${PALIMPSEST_ACCEPT_INSPECTION}"',
        "      PALIMPSEST_API_AGENT_VISIBLE_CREDENTIAL: "
        '"${PALIMPSEST_ACCEPT_AGENT_VISIBLE}"',
        '      PALIMPSEST_API_DEBUG_ENABLED: "true"',
        '      PALIMPSEST_API_DEBUG_CREDENTIAL: "${PALIMPSEST_ACCEPT_DEBUG}"',
        '      PALIMPSEST_OBSERVER_MAX_CONCURRENT_READS: "8"',
        '      PALIMPSEST_BORDERS_ROOT: "/borders"',
        '      PALIMPSEST_BORDERS_CURSOR_KEY: "${PALIMPSEST_V458_CURSOR_KEY}"',
        '      PALIMPSEST_DIPLOMACY_ROOT: "/diplomacy"',
        '      PALIMPSEST_DIPLOMACY_CURSOR_KEY: "${PALIMPSEST_V458_CURSOR_KEY}"',
        '      PALIMPSEST_ORGANIZED_CONFLICT_ROOT: "/organized-conflict"',
        "      PALIMPSEST_ORGANIZED_CONFLICT_CURSOR_KEY: "
        '"${PALIMPSEST_V458_CURSOR_KEY}"',
        '      PALIMPSEST_OBSERVER_DIPLOMACY_CONFLICT_ROOT: "/observer-diplomacy"',
        "      PALIMPSEST_OBSERVER_DIPLOMACY_CONFLICT_CURSOR_KEY: "
        '"${PALIMPSEST_V458_CURSOR_KEY}"',
        '      PALIMPSEST_OBSERVER_ECONOMY_ROOT: "/economy"',
        "      PALIMPSEST_OBSERVER_ECONOMY_CURSOR_KEY: "
        '"${PALIMPSEST_OBSERVER_ECONOMY_CURSOR_KEY}"',
        '      PALIMPSEST_SCIENTIFIC_HYPOTHESES_ROOT: "/hypotheses"',
        "      PALIMPSEST_SCIENTIFIC_HYPOTHESES_CURSOR_KEY: "
        '"${PALIMPSEST_SCIENTIFIC_HYPOTHESES_CURSOR_KEY}"',
        '      PALIMPSEST_SCIENTIFIC_MODELS_ROOT: "/models"',
        "      PALIMPSEST_SCIENTIFIC_MODELS_CURSOR_KEY: "
        '"${PALIMPSEST_SCIENTIFIC_MODELS_CURSOR_KEY}"',
        '      PALIMPSEST_SCIENCE_DIFFUSION_ROOT: "/diffusion"',
        "      PALIMPSEST_SCIENCE_DIFFUSION_CURSOR_KEY: "
        '"${PALIMPSEST_SCIENCE_DIFFUSION_CURSOR_KEY}"',
        '      PALIMPSEST_COMPETING_THEORIES_ROOT: "/theories"',
        "      PALIMPSEST_COMPETING_THEORIES_CURSOR_KEY: "
        '"${PALIMPSEST_COMPETING_THEORIES_CURSOR_KEY}"',
        '      PALIMPSEST_OBSERVER_INSTITUTIONS_ROOT: "/institutions"',
        "      PALIMPSEST_OBSERVER_INSTITUTIONS_CURSOR_KEY: "
        '"${PALIMPSEST_OBSERVER_INSTITUTIONS_CURSOR_KEY}"',
        '      PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_ROOT: "/culture-knowledge"',
        "      PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_CURSOR_KEY: "
        '"${PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_CURSOR_KEY}"',
        '      PALIMPSEST_OBSERVER_COMPARISON_ROOT: "/comparison"',
        "      PALIMPSEST_OBSERVER_COMPARISON_CURSOR_KEY: "
        '"${PALIMPSEST_OBSERVER_COMPARISON_CURSOR_KEY}"',
        '      PALIMPSEST_RESEARCH_AUDIT_ROOT: "/research-audit"',
        '      PALIMPSEST_RESEARCH_REPORT_ROOT: "/research-report"',
        '      PALIMPSEST_RESEARCH_CURSOR_KEY: "${PALIMPSEST_RESEARCH_CURSOR_KEY}"',
    ]
    volume_lines: list[str] = []
    if lineage_enabled:
        lines.extend(
            [
                '      PALIMPSEST_LINEAGE_ROOT: "/srv/palimpsest/lineage"',
            ]
        )
        volume_lines.extend(
            [
                "      - type: bind",
                f"        source: {lineage_root}",
                "        target: /srv/palimpsest/lineage",
                f"        read_only: {str(not benchmark_enabled).lower()}",
            ]
        )
    if benchmark_enabled:
        lines.extend(
            [
                '      PALIMPSEST_CIVILIZATION_ROOT: "/civilization"',
                "      PALIMPSEST_CIVILIZATION_CURSOR_KEY: "
                '"${PALIMPSEST_CIVILIZATION_CURSOR_KEY}"',
                '      PALIMPSEST_LOG_LEVEL: "DEBUG"',
                '      PALIMPSEST_RESEARCH_MATRIX_ROOT: "/matrices"',
            ]
        )
        volume_lines.extend(
            [
                "      - type: bind",
                f"        source: {matrix_root}",
                "        target: /matrices",
                "        read_only: true",
                "      - type: bind",
                f"        source: {civilization_root}",
                "        target: /civilization",
                "        read_only: false",
                "      - type: bind",
                f"        source: {benchmark_root}",
                "        target: /benchmark",
                "        read_only: false",
            ]
        )
    volume_lines.extend(
        [
            "      - type: bind",
            f"        source: {borders_root}",
            "        target: /borders",
            "        read_only: false",
            "      - type: bind",
            f"        source: {diplomacy_root}",
            "        target: /diplomacy",
            "        read_only: false",
            "      - type: bind",
            f"        source: {organized_conflict_root}",
            "        target: /organized-conflict",
            "        read_only: false",
            "      - type: bind",
            f"        source: {economy_root}",
            "        target: /economy",
            "        read_only: false",
            "      - type: bind",
            f"        source: {hypotheses_root}",
            "        target: /hypotheses",
            "        read_only: true",
            "      - type: bind",
            f"        source: {models_root}",
            "        target: /models",
            "        read_only: true",
            "      - type: bind",
            f"        source: {diffusion_root}",
            "        target: /diffusion",
            "        read_only: true",
            "      - type: bind",
            f"        source: {theories_root}",
            "        target: /theories",
            "        read_only: true",
            "      - type: bind",
            f"        source: {diplomacy_conflict_root}",
            "        target: /observer-diplomacy",
            "        read_only: false",
            "      - type: bind",
            f"        source: {institutions_root}",
            "        target: /institutions",
            "        read_only: false",
            "      - type: bind",
            f"        source: {culture_knowledge_root}",
            "        target: /culture-knowledge",
            "        read_only: false",
            "      - type: bind",
            f"        source: {comparison_root}",
            "        target: /comparison",
            "        read_only: false",
            "      - type: bind",
            f"        source: {research_audit_root}",
            "        target: /research-audit",
            "        read_only: false",
            "      - type: bind",
            f"        source: {research_report_root}",
            "        target: /research-report",
            "        read_only: false",
        ]
    )
    if volume_lines:
        lines.append("    volumes:")
        lines.extend(volume_lines)
    override.write_text("\n".join(lines) + "\n", encoding="utf-8")
    compose_files = [COMPOSE_FILE, override]
    if civilization_enabled:
        compose_files.insert(1, CIVILIZATION_OVERRIDE)
    compose = [
        docker,
        "compose",
        "-p",
        project,
        *(
            argument
            for compose_file in compose_files
            for argument in ("-f", str(compose_file))
        ),
    ]
    try:
        _run([docker, "pull", _database_image()], env=env)
        _run(
            [
                *compose,
                "up",
                "-d",
                "--wait",
                "--wait-timeout",
                "180",
                "--pull",
                "never",
            ],
            env=env,
        )
        yield GenerationalStack(
            project=project,
            base_url=f"http://127.0.0.1:{port}",
            image=image,
            env=env,
            lineage_root=lineage_root,
            control_token=control,
            inspection_token=inspection,
            debug_token=debug,
            lineage_enabled=lineage_enabled,
            civilization_root=civilization_root
            if (civilization_enabled or benchmark_enabled)
            else None,
            benchmark_root=benchmark_root if benchmark_enabled else None,
            matrix_root=matrix_root if benchmark_enabled else None,
            diplomacy_conflict_root=diplomacy_conflict_root,
            borders_root=borders_root,
            diplomacy_root=diplomacy_root,
            organized_conflict_root=organized_conflict_root,
            economy_root=economy_root,
            hypotheses_root=hypotheses_root,
            models_root=models_root,
            diffusion_root=diffusion_root,
            theories_root=theories_root,
            institutions_root=institutions_root,
            culture_knowledge_root=culture_knowledge_root,
            comparison_root=comparison_root,
            research_audit_root=research_audit_root,
            research_report_root=research_report_root,
            compose_files=tuple(compose_files),
        )
    except Exception:
        logs = subprocess.run(
            [*compose, "logs", "--no-color"],
            cwd=str(ROOT),
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        pytest.fail(redact_secrets(logs.stdout + logs.stderr))
    finally:
        _run(
            [*compose, "down", "--volumes", "--remove-orphans"],
            env=env,
            check=False,
        )
        for host_root, target in (
            (lineage_root, "/lineage"),
            (civilization_root, "/civilization"),
        ):
            if not host_root.exists():
                continue
            subprocess.run(
                [
                    docker,
                    "run",
                    "--rm",
                    "--user",
                    "root",
                    "-v",
                    f"{host_root}:{target}",
                    "--entrypoint",
                    "sh",
                    image,
                    "-c",
                    f"rm -rf {target}/* {target}/.[!.]* {target}/..?* "
                    "2>/dev/null || true",
                ],
                cwd=str(ROOT),
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )


@pytest.fixture
def published_generational_stack(
    tmp_path: Path,
) -> Iterator[GenerationalStack]:
    yield from _generational_stack(tmp_path, lineage_enabled=True)


@pytest.fixture
def published_research_modes_stack(
    tmp_path: Path,
) -> Iterator[GenerationalStack]:
    """Published image with all four retained science roots mounted."""
    yield from _generational_stack(tmp_path, lineage_enabled=True)


@pytest.fixture
def published_generational_capture_off(
    tmp_path: Path,
) -> Iterator[GenerationalStack]:
    yield from _generational_stack(tmp_path, lineage_enabled=False)


@pytest.fixture
def published_culture_knowledge_stack(
    tmp_path: Path,
) -> Iterator[GenerationalStack]:
    """Published image with the culture-and-knowledge sidecar mounted."""
    yield from _generational_stack(tmp_path, lineage_enabled=True)


@pytest.fixture
def published_civilization_stack(
    tmp_path: Path,
) -> Iterator[GenerationalStack]:
    yield from _generational_stack(
        tmp_path, lineage_enabled=False, civilization_enabled=True
    )


@pytest.fixture
def published_benchmark_stack(
    tmp_path: Path,
) -> Iterator[GenerationalStack]:
    yield from _generational_stack(
        tmp_path,
        lineage_enabled=True,
        civilization_enabled=False,
        benchmark_enabled=True,
    )


@pytest.fixture(scope="session")
def benchmark_stack() -> Iterator[tuple[GenerationalStack, dict[str, Any]]]:
    """One authenticated image stack serving a real produced benchmark history.

    Release acceptance modules share this stack so the expensive production run
    happens once per session and the same shipped image serves every check.
    """
    root = Path(tempfile.mkdtemp(prefix="v3-benchmark-"))
    generator = _generational_stack(root, lineage_enabled=True, benchmark_enabled=True)
    try:
        stack = next(generator)
    except StopIteration:  # pragma: no cover - defensive
        pytest.fail("benchmark stack did not start")
    try:
        yield stack, produce_v3_benchmark(stack)
    finally:
        generator.close()


@pytest.fixture
def published_civilization_capture_off(
    tmp_path: Path,
) -> Iterator[GenerationalStack]:
    yield from _generational_stack(
        tmp_path, lineage_enabled=False, civilization_enabled=False
    )


@pytest.fixture(scope="session")
def open_ended_benchmark_stack() -> Iterator[tuple[GenerationalStack, dict[str, Any]]]:
    """One shipped image stack serving the V4-67 open-ended browser fixtures."""
    root = Path(tempfile.mkdtemp(prefix="v467-open-ended-"))
    generator = _generational_stack(root, lineage_enabled=True, benchmark_enabled=True)
    try:
        stack = next(generator)
    except StopIteration:  # pragma: no cover - defensive
        pytest.fail("open-ended stack did not start")
    try:
        yield stack, produce_open_ended_benchmark(stack)
    finally:
        generator.close()


def stack_api_logs(stack: GenerationalStack) -> str:
    docker = docker_cli()
    compose = [
        docker,
        "compose",
        "-p",
        stack.project,
        *(
            argument
            for compose_file in stack.compose_files
            for argument in ("-f", str(compose_file))
        ),
        "logs",
        "--no-color",
        "api",
    ]
    completed = subprocess.run(
        compose,
        cwd=str(ROOT),
        env=stack.env,
        check=False,
        capture_output=True,
        text=True,
    )
    return redact_secrets(completed.stdout + completed.stderr)


def seed_lineage(stack: GenerationalStack) -> str:
    docker = docker_cli()
    dsn = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"
    args = [
        docker,
        "run",
        "--rm",
        "--network",
        f"{stack.project}_default",
        "-e",
        f"PALIMPSEST_DATABASE_URL={dsn}",
        "-e",
        "PALIMPSEST_ENVIRONMENT=production",
        "-v",
        f"{stack.lineage_root}:/lineage",
        "-v",
        f"{stack.economy_root}:/economy",
        "-v",
        f"{SEED_SCRIPT}:/acceptance/seed.py:ro",
        "--entrypoint",
        "/app/.venv/bin/python",
        stack.image,
        "/acceptance/seed.py",
        "--base-url",
        "http://api:8080",
        "--lineage-root",
        "/lineage",
        "--inspection-token",
        stack.inspection_token,
        "--economy-root",
        "/economy",
    ]
    completed = subprocess.run(
        args, cwd=str(ROOT), env=stack.env, check=False, capture_output=True, text=True
    )
    if completed.returncode != 0:
        pytest.fail(
            redact_secrets(
                completed.stdout
                + completed.stderr
                + "\n--- API ---\n"
                + stack_api_logs(stack)
            )
        )
    for line in reversed(completed.stdout.splitlines()):
        if line.strip().startswith("{"):
            return line.strip()
    pytest.fail(redact_secrets(completed.stdout + completed.stderr))


def seed_civilization(
    stack: GenerationalStack,
    *,
    constructed: bool = False,
    allow_missing_positive: bool = True,
) -> str:
    docker = docker_cli()
    if stack.civilization_root is None:
        raise AssertionError("civilization root is not mounted")
    dsn = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"
    script = CIVILIZATION_SEED if constructed else CIVILIZATION_PRODUCER
    command = [
        "/acceptance/producer.py",
        "--civilization-root",
        "/civilization",
    ]
    if constructed:
        command.extend(["--seed", "v3-41-browser-constructed"])
    else:
        command.extend(
            [
                "--base-url",
                "http://api:8080",
                f"--inspection-token={stack.inspection_token}",
                f"--debug-token={stack.debug_token}",
            ]
        )
        if allow_missing_positive:
            command.append("--allow-missing-positive")
    args = [
        docker,
        "run",
        "--rm",
        "--network",
        f"{stack.project}_default",
        "-e",
        f"PALIMPSEST_DATABASE_URL={dsn}",
        "-e",
        "PALIMPSEST_ENVIRONMENT=production",
        "-v",
        f"{stack.civilization_root}:/civilization",
        "-v",
        f"{script}:/acceptance/producer.py:ro",
        "--entrypoint",
        "/app/.venv/bin/python",
        stack.image,
        *command,
    ]
    completed = subprocess.run(
        args, cwd=str(ROOT), env=stack.env, check=False, capture_output=True, text=True
    )
    if completed.returncode != 0:
        pytest.fail(
            redact_secrets(
                completed.stdout
                + completed.stderr
                + "\n--- API ---\n"
                + stack_api_logs(stack)
            )
        )
    for line in reversed(completed.stdout.splitlines()):
        if line.strip().startswith("{"):
            return line.strip()
    pytest.fail(redact_secrets(completed.stdout + completed.stderr))


def research_credentials_script(stack: GenerationalStack) -> str:
    """Session-scoped SPA credentials for authenticated browser acceptance."""
    payload = json.dumps(
        {
            "simulation_control": "",
            "objective_inspection": stack.inspection_token,
            "agent_visible": "",
            "subjective_debug": stack.debug_token,
        }
    )
    return (
        "sessionStorage.setItem('palimpsest.research_ui.credentials.v1', "
        f"{json.dumps(payload)});"
    )


def image_source_identity(stack: GenerationalStack) -> tuple[str, list[str]]:
    """Read verified build attestations from the release image labels."""
    docker = docker_cli()
    completed = subprocess.run(
        [
            docker,
            "image",
            "inspect",
            stack.image,
            "--format",
            "{{json .Config.Labels}}",
        ],
        cwd=str(ROOT),
        env=stack.env,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError("image_labels_unavailable")
    labels = json.loads(completed.stdout or "{}")
    if not isinstance(labels, dict):
        raise RuntimeError("image_labels_unavailable")
    return parse_source_identity_labels(labels)


def produce_open_ended_benchmark(stack: GenerationalStack) -> dict[str, object]:
    """Run the V4-67 open-ended fixture producer inside the shipped image."""
    if stack.benchmark_root is None:
        raise AssertionError("benchmark root is not mounted")
    revision, source_args = image_source_identity(stack)
    docker = docker_cli()
    dsn = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"
    args = [
        docker,
        "run",
        "--rm",
        "--network",
        f"{stack.project}_default",
        "-e",
        f"PALIMPSEST_DATABASE_URL={dsn}",
        "-e",
        "PALIMPSEST_ENVIRONMENT=production",
        "-v",
        f"{stack.benchmark_root}:/benchmark",
        "-v",
        f"{OPEN_ENDED_PRODUCER}:/acceptance/producer.py:ro",
        "--entrypoint",
        "/app/.venv/bin/python",
        stack.image,
        "/acceptance/producer.py",
        "--base-url",
        "http://api:8080",
        f"--inspection-token={stack.inspection_token}",
        f"--control-token={stack.control_token}",
        "--benchmark-root",
        "/benchmark",
        "--source-revision",
        revision,
        *source_args,
    ]
    completed = subprocess.run(
        args, cwd=str(ROOT), env=stack.env, check=False, capture_output=True, text=True
    )
    if completed.returncode != 0:
        pytest.fail(
            redact_secrets(
                completed.stdout
                + completed.stderr
                + "\n--- API ---\n"
                + stack_api_logs(stack)
            )
        )
    for line in reversed(completed.stdout.splitlines()):
        if line.strip().startswith("{"):
            payload: object = json.loads(line.strip())
            if not isinstance(payload, dict):
                pytest.fail("open_ended_manifest_invalid")
            return payload
    pytest.fail(redact_secrets(completed.stdout + completed.stderr))


def produce_v3_benchmark(stack: GenerationalStack) -> dict[str, object]:
    """Run the release benchmark producer inside the shipped image."""
    if (
        stack.benchmark_root is None
        or stack.civilization_root is None
        or stack.matrix_root is None
    ):
        raise AssertionError("benchmark roots are not mounted")
    revision, source_args = image_source_identity(stack)
    del revision
    docker = docker_cli()
    dsn = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"
    args = [
        docker,
        "run",
        "--rm",
        "--network",
        f"{stack.project}_default",
        "-e",
        f"PALIMPSEST_DATABASE_URL={dsn}",
        "-e",
        "PALIMPSEST_ENVIRONMENT=production",
        "-v",
        f"{stack.benchmark_root}:/benchmark",
        "-v",
        f"{stack.civilization_root}:/civilization",
        "-v",
        f"{stack.lineage_root}:/srv/palimpsest/lineage",
        "-v",
        f"{stack.matrix_root}:/matrices",
        "-v",
        f"{BENCHMARK_MATRIX_FIXTURE}:/acceptance/matrix.json:ro",
        "-v",
        f"{BENCHMARK_PRODUCER}:/acceptance/producer.py:ro",
        "--entrypoint",
        "/app/.venv/bin/python",
        stack.image,
        "/acceptance/producer.py",
        "--base-url",
        "http://api:8080",
        f"--inspection-token={stack.inspection_token}",
        f"--control-token={stack.control_token}",
        "--benchmark-root",
        "/benchmark",
        "--civilization-root",
        "/civilization",
        "--lineage-root",
        "/srv/palimpsest/lineage",
        "--matrix-root",
        "/matrices",
        "--matrix-fixture",
        "/acceptance/matrix.json",
        *source_args,
    ]
    completed = subprocess.run(
        args,
        cwd=str(ROOT),
        env=stack.env,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        pytest.fail(
            redact_secrets(
                completed.stdout
                + completed.stderr
                + "\n--- API ---\n"
                + stack_api_logs(stack)
            )
        )
    for line in reversed(completed.stdout.splitlines()):
        if line.strip().startswith("{"):
            payload: object = json.loads(line.strip())
            if not isinstance(payload, dict):
                pytest.fail("benchmark_manifest_invalid")
            return payload
    pytest.fail(redact_secrets(completed.stdout + completed.stderr))

"""Opt-in live/replay observation parity probe receipt (subprocess-isolated)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from infrastructure.settings import Settings

pytestmark = [
    pytest.mark.integration,
    pytest.mark.scale,
    pytest.mark.filterwarnings("ignore::Warning"),
]

_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    os.environ.get("PALIMPSEST_V4_PERSISTENCE_BENCH", "").strip().lower()
    not in {"1", "true", "yes", "on"},
    reason="set PALIMPSEST_V4_PERSISTENCE_BENCH=1 for the opt-in probe",
)
def test_live_replay_observation_parity_probe(
    migrated_test_database: Settings,
    tmp_path: Path,
) -> None:
    dsn = migrated_test_database.database_dsn()
    output = tmp_path / "observation-parity.json"
    env = dict(os.environ)
    env["PALIMPSEST_TEST_DATABASE_URL"] = dsn
    env["PALIMPSEST_V4_PERSISTENCE_PROBE_OUTPUT"] = str(output)
    completed = subprocess.run(
        [sys.executable, "-m", "tests.benchmarks.v4_observation_parity_probe"],
        cwd=_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["schema"] == "v4-54-observation-parity-probe-v1"
    assert document["status"] in {"verified", "divergence", "tested_incomplete"}
    assert document["fixture"] == "population-32x64-ckpt32"

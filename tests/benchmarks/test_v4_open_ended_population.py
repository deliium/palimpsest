"""Lower-tier fidelity diagnostic for the V4-67 population matrix.

This is a real native execution diagnostic, not the release 256-founder durable
gate. The release gate requires the supervised worker protocol, durable
PostgreSQL boundaries, RSS/time budgets and 200+ live owners at every boundary
1-256. This file intentionally labels its tier as diagnostic.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import pytest

from simulation.models import RunId
from simulation.runner import SimulationRunner
from tests.benchmarks.v4_open_ended_fidelity import build_fidelity_arms

pytestmark = [pytest.mark.integration, pytest.mark.scale]

_ENV = "PALIMPSEST_OPEN_ENDED_SCALE"
_ROOT_ENV = "PALIMPSEST_OPEN_ENDED_SCALE_ROOT"


@pytest.mark.skipif(not os.environ.get(_ENV), reason="opt-in lower-tier diagnostic")
async def test_lower_tier_fidelity_diagnostic(tmp_path: Path) -> None:
    arms = build_fidelity_arms(founders=32, ticks=16)
    rows: list[dict[str, object]] = []
    for arm in arms:
        started = time.monotonic()
        async with await SimulationRunner.from_config(
            arm.config, run_id=RunId(f"run-fid-{arm.arm_id}")
        ) as runner:
            result = await runner.run()
        elapsed = time.monotonic() - started
        rows.append(
            {
                "arm_id": arm.arm_id,
                "family": arm.family,
                "wire_schema_version": arm.config.wire_schema_version,
                "ticks_committed": result.ticks_committed,
                "objective_state_hash": result.objective_state_hash,
                "agent_count": len(arm.config.agents),
                "elapsed_seconds": elapsed,
                "seconds_per_agent_tick": elapsed
                / max(1, result.ticks_committed * len(arm.config.agents)),
            }
        )
        assert result.ticks_committed == 16
        assert len(arm.config.agents) == 32
    assert {row["arm_id"] for row in rows} == {arm.arm_id for arm in arms}
    root = Path(os.environ.get(_ROOT_ENV, str(tmp_path)))
    await asyncio.to_thread(root.mkdir, parents=True, exist_ok=True)
    payload = (
        json.dumps(
            {
                "schema": "open-ended-fidelity-diagnostic-v1",
                "tier": "lower",
                "founders": 32,
                "ticks": 16,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    await asyncio.to_thread(
        (root / "lower-tier-diagnostic.json").write_text,
        payload,
        encoding="utf-8",
    )

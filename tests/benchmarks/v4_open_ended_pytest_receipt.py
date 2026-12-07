"""Opt-in pytest receipt plugin for V4-67 legacy regression lanes.

Enable with ``-p tests.benchmarks.v4_open_ended_pytest_receipt`` and set
``PALIMPSEST_V4_RECEIPT`` to the output path.  The receipt is metadata-only.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

_STATE: dict[str, object] = {}


def pytest_configure(config: pytest.Config) -> None:
    del config
    _STATE.clear()
    _STATE.update(
        {
            "started": time.monotonic(),
            "collected": [],
            "passed": [],
            "failed": [],
            "skipped": [],
            "xfailed": [],
        }
    )


def pytest_collection_finish(session: pytest.Session) -> None:
    _STATE["collected"] = [item.nodeid for item in session.items]


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    node = report.nodeid
    if report.when == "call":
        if report.passed:
            _STATE["passed"].append(node)  # type: ignore[union-attr]
        elif report.failed:
            _STATE["failed"].append(node)  # type: ignore[union-attr]
        elif report.skipped:
            _STATE["skipped"].append(node)  # type: ignore[union-attr]
    if report.when == "setup" and report.skipped:
        _STATE["skipped"].append(node)  # type: ignore[union-attr]
    if hasattr(report, "wasxfail"):
        _STATE["xfailed"].append(node)  # type: ignore[union-attr]


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    target = os.environ.get("PALIMPSEST_V4_RECEIPT")
    if not target:
        return
    receipt = {
        "schema": "open-ended-regression-receipt-v1",
        "args": list(session.config.invocation_params.args),
        "exit_code": int(exitstatus),
        "duration_seconds": time.monotonic() - float(_STATE["started"]),
        "collected": len(_STATE["collected"]),  # type: ignore[arg-type]
        "selected": len(_STATE["collected"]),  # type: ignore[arg-type]
        "passed": len(_STATE["passed"]),  # type: ignore[arg-type]
        "failed": len(_STATE["failed"]),  # type: ignore[arg-type]
        "skipped": len(_STATE["skipped"]),  # type: ignore[arg-type]
        "xfailed": len(_STATE["xfailed"]),  # type: ignore[arg-type]
        "node_ids": sorted(_STATE["collected"]),  # type: ignore[arg-type]
        "allowed_diagnostics": [],
    }
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

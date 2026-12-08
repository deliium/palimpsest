"""Opt-in pytest receipt plugin for V4-67 legacy regression lanes.

Enable with ``-p tests.benchmarks.v4_open_ended_pytest_receipt`` and set
``PALIMPSEST_V4_RECEIPT`` to the output path. The receipt is metadata-only and
records exact node IDs per outcome so a skipped test cannot masquerade as a
pass.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Literal, TypedDict

import pytest


class _ReceiptState(TypedDict):
    started: float
    collected: list[str]
    passed: list[str]
    failed: list[str]
    skipped: list[str]
    xfailed: list[str]


_BucketName = Literal["collected", "passed", "failed", "skipped", "xfailed"]

_STATE: _ReceiptState = {
    "started": 0.0,
    "collected": [],
    "passed": [],
    "failed": [],
    "skipped": [],
    "xfailed": [],
}


def _bucket(name: _BucketName) -> list[str]:
    return _STATE[name]


def pytest_configure(config: pytest.Config) -> None:
    del config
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
    xfailed = hasattr(report, "wasxfail")
    if xfailed:
        if node not in _bucket("xfailed"):
            _bucket("xfailed").append(node)
        return
    if report.when == "call":
        if report.passed:
            if node not in _bucket("passed"):
                _bucket("passed").append(node)
        elif report.failed:
            if node not in _bucket("failed"):
                _bucket("failed").append(node)
        elif report.skipped:
            if node not in _bucket("skipped"):
                _bucket("skipped").append(node)
    elif report.when == "setup" and report.skipped:
        if node not in _bucket("skipped"):
            _bucket("skipped").append(node)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    target = os.environ.get("PALIMPSEST_V4_RECEIPT")
    if not target:
        return
    receipt = {
        "schema": "open-ended-pytest-receipt-v2",
        "args": list(session.config.invocation_params.args),
        "exit_code": int(exitstatus),
        "duration_seconds": time.monotonic() - _STATE["started"],
        "collected": len(_bucket("collected")),
        "selected": len(_bucket("collected")),
        "passed": len(_bucket("passed")),
        "failed": len(_bucket("failed")),
        "skipped": len(_bucket("skipped")),
        "xfailed": len(_bucket("xfailed")),
        "node_ids": sorted(_bucket("collected")),
        "passed_nodes": sorted(_bucket("passed")),
        "failed_nodes": sorted(_bucket("failed")),
        "skipped_nodes": sorted(_bucket("skipped")),
        "xfailed_nodes": sorted(_bucket("xfailed")),
        "allowed_diagnostics": [],
    }
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

"""Durable terminal proof and production publication for V4-61 institutions.

The module is opt-in: it needs ``PALIMPSEST_TEST_DATABASE_URL`` naming a
disposable database. It proves that a real played runner result, its matching
journal commit at ``B-1`` and an optional organization-lineage capture reach the
institution-explorer sidecar through the production entrypoint.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from persistence.observer_institutions_filesystem import create_institution_reader
from research_runner.observer_institutions_composition import (
    InstitutionProducerOptions,
    publish_observer_institutions,
)
from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_institutions import InstitutionLineageData

pytestmark = pytest.mark.integration


def _options(root: Path) -> InstitutionProducerOptions:
    return InstitutionProducerOptions(root=root / "store")


async def test_played_runner_reaches_institutions_sidecar(
    observer_institutions_played_run: Any, tmp_path: Path
) -> None:
    run = observer_institutions_played_run
    result = run.result
    receipt = result.finalized_tick_receipts[-1]
    boundary = run.boundary

    assert result.ticks_committed == boundary
    assert receipt.resulting_tick == boundary
    assert result.objective_state_hash == receipt.objective_state_hash

    commit = await run.journal.get_tick_commit(
        run.run_id, Tick(boundary - 1)
    )
    assert commit is not None
    assert commit.run_id == run.run_id
    assert commit.tick == Tick(boundary - 1)
    assert commit.resulting_tick == Tick(boundary)
    assert commit.base_revision.value == receipt.base_revision
    assert commit.resulting_revision.value == receipt.resulting_revision
    assert commit.event_count == receipt.event_count
    assert commit.commit_hash.value

    outcome = await publish_observer_institutions(
        run.result,
        run.journal,
        _options(tmp_path),
        organization_lineage=run.capture,
    )
    assert outcome["status"] == "published", outcome
    assert outcome["run_id"] == run.run_id.value
    assert outcome["boundary"] == boundary
    assert isinstance(outcome["rows"], int) and outcome["rows"] > 0

    reader = create_institution_reader(tmp_path / "store")
    publication = reader.read(run.run_id.value, boundary)
    assert publication is not None
    assert publication.run_id == run.run_id.value
    assert publication.boundary == boundary
    assert publication.client_revision == outcome["revision"]
    assert publication.predecessor_publication_hash == commit.commit_hash.value
    assert any(row.kind == "candidate" for row in publication.rows)
    assert {source.source for source in publication.sources} >= {"organization"}

    lineage = [
        row.data
        for row in publication.rows
        if row.kind == "lineage"
        and type(row.data) is InstitutionLineageData
    ]
    retained_successors = [
        item
        for item in lineage
        if item.provenance == "declaration"
        and item.transition_kind == "create_successor"
    ]
    assert retained_successors, "played capture successor did not reach the sidecar"
    assert all(
        item.predecessor_ids and item.successor_ids
        for item in retained_successors
    )
    assert run.capture.result is result
    assert any(
        transition.kind == "create_successor"
        and transition.provenance == "declaration"
        for transition in run.capture.snapshot.transitions
    )


async def test_missing_receipt_is_unavailable(
    observer_institutions_played_run: Any, tmp_path: Path
) -> None:
    run = observer_institutions_played_run
    broken = replace(run.result, finalized_tick_receipts=())
    outcome = await publish_observer_institutions(
        broken,
        run.journal,
        _options(tmp_path),
        organization_lineage=run.capture,
    )
    assert outcome == {
        "status": "unavailable",
        "reason": "observer_institutions_terminal_proof",
    }
    assert create_institution_reader(tmp_path / "store").list_boundaries(
        run.run_id.value
    ) == ()


async def test_result_from_another_run_is_unavailable(
    observer_institutions_played_run: Any, tmp_path: Path
) -> None:
    run = observer_institutions_played_run
    other = replace(run.result, run_id=RunId("run-other-institutions"))
    outcome = await publish_observer_institutions(
        other,
        run.journal,
        _options(tmp_path),
        organization_lineage=run.capture,
    )
    assert outcome == {
        "status": "unavailable",
        "reason": "observer_institutions_terminal_proof",
    }
    assert create_institution_reader(tmp_path / "store").list_boundaries(
        other.run_id.value
    ) == ()


class _LaggingJournal:
    """Expose the journal as if the expected boundary had not committed yet."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    async def get_tick_commit(self, run_id: RunId, tick: Tick) -> Any:
        return await self._inner.get_tick_commit(
            run_id, Tick(max(0, tick.value - 1))
        )

    async def list_events(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.list_events(*args, **kwargs)

    async def append_tick(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.append_tick(*args, **kwargs)

    async def list_tick_commits(self, *args: Any, **kwargs: Any) -> Any:
        return await self._inner.list_tick_commits(*args, **kwargs)


async def test_wrong_journal_boundary_is_unavailable(
    observer_institutions_played_run: Any, tmp_path: Path
) -> None:
    run = observer_institutions_played_run
    outcome = await publish_observer_institutions(
        run.result,
        _LaggingJournal(run.journal),
        _options(tmp_path),
        organization_lineage=run.capture,
    )
    assert outcome == {
        "status": "unavailable",
        "reason": "observer_institutions_terminal_proof",
    }
    assert create_institution_reader(tmp_path / "store").list_boundaries(
        run.run_id.value
    ) == ()


async def test_capture_for_another_result_is_unavailable(
    observer_institutions_played_run: Any, tmp_path: Path
) -> None:
    run = observer_institutions_played_run
    clone = replace(run.result)
    assert clone is not run.result
    outcome = await publish_observer_institutions(
        clone,
        run.journal,
        _options(tmp_path),
        organization_lineage=run.capture,
    )
    assert outcome == {
        "status": "unavailable",
        "reason": "observer_institutions_lineage_proof",
    }
    assert create_institution_reader(tmp_path / "store").list_boundaries(
        run.run_id.value
    ) == ()


async def test_disabled_producer_writes_nothing(
    observer_institutions_played_run: Any, tmp_path: Path
) -> None:
    run = observer_institutions_played_run
    outcome = await publish_observer_institutions(
        run.result,
        run.journal,
        InstitutionProducerOptions(root=None),
        organization_lineage=run.capture,
    )
    assert outcome == {
        "status": "disabled",
        "reason": "observer_institutions_disabled",
    }
    assert not (tmp_path / "store").exists()

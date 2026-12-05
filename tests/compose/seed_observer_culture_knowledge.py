"""Publish a verified empty culture page set for an existing Compose run."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from persistence.observer_culture_knowledge_filesystem import (
    create_culture_knowledge_reader,
    create_culture_knowledge_writer,
)
from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_culture_knowledge import (
    CULTURE_KNOWLEDGE_SAMPLE_INTERVAL,
    CultureBoundaryAnchor,
    CultureBoundaryRow,
    CultureKnowledgeCoverage,
    CultureKnowledgeEvidenceClass,
    CultureKnowledgeFamily,
    CultureKnowledgeManifest,
    CultureKnowledgeProjection,
    CultureKnowledgeReason,
    CultureKnowledgeView,
    CultureTerminalProof,
    culture_boundary_id,
    culture_scope_revision,
)


def _samples(terminal: int) -> list[int]:
    values = list(range(32, terminal + 1, CULTURE_KNOWLEDGE_SAMPLE_INTERVAL))
    if not values or values[-1] != terminal:
        values.append(terminal)
    return values


async def _publish(root: Path, database_url: str, run_id: str) -> dict[str, object]:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from persistence import (
        create_run_repository,
        create_snapshot_repository,
        create_tick_journal_repository,
    )
    from simulation.replay import ReplayService

    engine = create_async_engine(database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        run = RunId(run_id)
        journal = create_tick_journal_repository(session_factory)
        replay = ReplayService(
            create_run_repository(session_factory),
            journal,
            create_snapshot_repository(session_factory),
        )
        head = await replay.head(run)
        terminal = head.next_tick.value
        if terminal < 1:
            raise RuntimeError("run_head_missing")
        commit = await journal.get_tick_commit(run, Tick(terminal - 1))
        if commit is None:
            raise RuntimeError("terminal_commit_missing")
        anchor = CultureBoundaryAnchor(
            boundary=terminal,
            predecessor_commit_hash=commit.commit_hash.value,
            state_revision=commit.resulting_revision.value,
        )
        projections = []
        for family in CultureKnowledgeFamily:
            family_boundaries = []
            for boundary in _samples(terminal):
                complete = boundary == terminal
                family_boundaries.append(
                    CultureBoundaryRow(
                        id=culture_boundary_id(
                            run_id=run_id,
                            view=CultureKnowledgeView.RESEARCHER,
                            owner_id=None,
                            family=family,
                            boundary=boundary,
                        ),
                        evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
                        boundary=boundary,
                        window_start=None,
                        coverage=(
                            CultureKnowledgeCoverage.COMPLETE
                            if complete
                            else CultureKnowledgeCoverage.UNAVAILABLE
                        ),
                        reason=None if complete else CultureKnowledgeReason.CAPTURE_GAP,
                    )
                )
            projections.append(
                CultureKnowledgeProjection(
                    family=family,
                    view=CultureKnowledgeView.RESEARCHER,
                    owner_id=None,
                    anchors=(anchor,),
                    boundaries=tuple(family_boundaries),
                    traits=(),
                    distribution=(),
                    lineage=(),
                )
            )
        manifest = CultureKnowledgeManifest(
            run_id=run_id,
            terminal=CultureTerminalProof(
                boundary=terminal,
                predecessor_commit_hash=commit.commit_hash.value,
                state_revision=commit.resulting_revision.value,
                event_count=commit.event_count,
            ),
            projections=tuple(projections),
        )
        create_culture_knowledge_writer(root).publish(manifest)
        reader = create_culture_knowledge_reader(root)
        scopes = reader.list_scopes(run_id)
        if not scopes:
            raise RuntimeError("publication_unreadable")
        return {
            "run_id": run_id,
            "boundary": terminal,
            "revision": culture_scope_revision(run_id, projections[0]),
            "family": projections[0].family.value,
            "owners": [],
        }
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    print(
        json.dumps(
            asyncio.run(_publish(Path(args.root), args.database_url, args.run_id)),
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Trusted completed-run publication with verified V4 evidence anchors.

These entry points are programmatic only. They verify a terminal run-control
record, the pinned journal head and the contiguous commit chain before
projecting an immutable publication and writing its anchor. No caller-supplied
event, ledger or analysis override is accepted.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from experiments.scientific_models_completed_run import (
    build_completed_run_scientific_models_analysis,
)
from experiments.scientific_models_publication import (
    build_scientific_models_snapshot,
    publish_scientific_models_snapshot,
)
from experiments.supply_chain_publication import (
    build_supply_chain_harvest_result,
    publish_supply_chain_snapshot,
)
from experiments.trade_networks_publication import (
    build_trade_networks_harvest_result,
    publish_trade_networks_snapshot,
)
from simulation.clock import Tick
from simulation.journal import verify_commit_chain
from simulation.models import RunId
from simulation.observer_evidence_anchor import (
    ObserverEvidenceAnchor,
    write_observer_evidence_anchor,
)
from simulation.persistence import RunControlRepository, TickCommit
from simulation.replay import ReplayService
from simulation.run_control import RunLifecycleState

__all__ = [
    "CompletedRunAnchorError",
    "CompletedRunProof",
    "ObserverAnchorReceipt",
    "publish_completed_run_competing_theories",
    "publish_completed_run_science_diffusion",
    "publish_completed_run_scientific_hypotheses",
    "publish_completed_run_scientific_models",
    "publish_completed_run_supply_chain",
    "publish_completed_run_trade_networks",
    "verify_completed_run",
]

_PAGE: Final[int] = 500


class CompletedRunAnchorError(ValueError):
    """Closed publication failure with a stable code."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class _Publisher(Protocol):
    def publish(self, snapshot: object) -> object: ...


@dataclass(frozen=True, slots=True)
class CompletedRunProof:
    run_id: RunId
    boundary_tick: int
    final_commit_hash: str


@dataclass(frozen=True, slots=True)
class ObserverAnchorReceipt:
    run_id: str
    publication_id: str
    digest: str
    boundary_tick: int
    anchor_written: bool
    reason: str


async def verify_completed_run(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
) -> CompletedRunProof:
    """Verify one terminal run without restoring or mutating it."""

    run_id = getattr(result, "run_id", None)
    boundary = getattr(result, "ticks_committed", None)
    if type(run_id) is not RunId:
        raise CompletedRunAnchorError("observer_anchor_run_invalid")
    if type(boundary) is not int or isinstance(boundary, bool) or boundary <= 0:
        raise CompletedRunAnchorError("observer_anchor_boundary_invalid")
    record = await run_control.get(run_id)
    if record is None:
        raise CompletedRunAnchorError("observer_anchor_run_missing")
    if record.lifecycle_state is not RunLifecycleState.COMPLETED:
        raise CompletedRunAnchorError("observer_anchor_run_not_completed")
    if record.lease is not None:
        raise CompletedRunAnchorError("observer_anchor_run_leased")
    if record.ticks_committed != boundary:
        raise CompletedRunAnchorError("observer_anchor_boundary_mismatch")
    head = await replay.head(run_id)
    if head.next_tick.value != boundary or head.last_commit_hash is None:
        raise CompletedRunAnchorError("observer_anchor_head_mismatch")
    commits: list[TickCommit] = []
    start = 0
    while start < boundary:
        page = await replay.read_commit_page(
            run_id,
            from_tick=Tick(start),
            to_tick=Tick(boundary - 1),
            limit=_PAGE,
        )
        commits.extend(page.commits)
        if page.next_from_tick is None:
            break
        start = page.next_from_tick.value
    if len(commits) != boundary:
        raise CompletedRunAnchorError("observer_anchor_commit_gap")
    try:
        verify_commit_chain(commits)
    except Exception:
        raise CompletedRunAnchorError("observer_anchor_commit_invalid") from None
    final = commits[-1]
    if final.commit_hash != head.last_commit_hash:
        raise CompletedRunAnchorError("observer_anchor_head_mismatch")
    return CompletedRunProof(
        run_id=run_id,
        boundary_tick=boundary,
        final_commit_hash=final.commit_hash.value,
    )


async def _committed_events(
    replay: ReplayService, proof: CompletedRunProof
) -> tuple[object, ...]:
    events: list[object] = []
    start = 0
    offset = 0
    while start < proof.boundary_tick:
        page = await replay.read_event_page(
            proof.run_id,
            from_tick=Tick(start),
            to_tick=Tick(proof.boundary_tick - 1),
            limit=_PAGE,
            offset=offset,
        )
        if not page.events:
            break
        events.extend(page.events)
        if page.next_offset is not None:
            offset = page.next_offset
            continue
        start = int(page.events[-1].tick) + 1
        offset = 0
    return tuple(events)


def _write_anchor(
    anchor_root: Path | None,
    *,
    proof: CompletedRunProof,
    publication_id: str,
    digest: str,
) -> bool:
    if anchor_root is None:
        return False
    anchor = ObserverEvidenceAnchor(
        run_id=proof.run_id.value,
        publication_id=publication_id,
        publication_digest=digest,
        boundary_tick=proof.boundary_tick,
        predecessor_commit_hash=proof.final_commit_hash,
    )
    write_observer_evidence_anchor(anchor_root, anchor)
    return True


async def publish_completed_run_trade_networks(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
    publisher: _Publisher,
    anchor_root: Path | None,
) -> ObserverAnchorReceipt:
    proof = await verify_completed_run(
        result, run_control=run_control, replay=replay
    )
    events = await _committed_events(replay, proof)
    harvest = build_trade_networks_harvest_result(
        result,
        committed_events=events,
        run_id=proof.run_id.value,
    )
    receipt = publish_trade_networks_snapshot(harvest, publisher)
    if not receipt.stored:
        raise CompletedRunAnchorError(
            "observer_anchor_publication_missing"
        )
    _write_anchor(
        anchor_root,
        proof=proof,
        publication_id=receipt.publication_id,
        digest=receipt.digest,
    )
    return ObserverAnchorReceipt(
        run_id=proof.run_id.value,
        publication_id=receipt.publication_id,
        digest=receipt.digest,
        boundary_tick=proof.boundary_tick,
        anchor_written=anchor_root is not None,
        reason="published",
    )


async def publish_completed_run_supply_chain(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
    publisher: _Publisher,
    anchor_root: Path | None,
) -> ObserverAnchorReceipt:
    proof = await verify_completed_run(
        result, run_control=run_control, replay=replay
    )
    events = await _committed_events(replay, proof)
    harvest = build_supply_chain_harvest_result(
        result,
        committed_events=events,
        run_id=proof.run_id.value,
    )
    receipt = publish_supply_chain_snapshot(harvest, publisher)
    if not receipt.stored:
        raise CompletedRunAnchorError(
            "observer_anchor_publication_missing"
        )
    _write_anchor(
        anchor_root,
        proof=proof,
        publication_id=receipt.publication_id,
        digest=receipt.digest,
    )
    return ObserverAnchorReceipt(
        run_id=proof.run_id.value,
        publication_id=receipt.publication_id,
        digest=receipt.digest,
        boundary_tick=proof.boundary_tick,
        anchor_written=anchor_root is not None,
        reason="published",
    )


async def publish_completed_run_scientific_models(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
    publisher: _Publisher,
    anchor_root: Path | None,
    expected_owner_count: int | None = None,
) -> ObserverAnchorReceipt:
    proof = await verify_completed_run(
        result, run_control=run_control, replay=replay
    )
    analysis = build_completed_run_scientific_models_analysis(
        result,
        run_token=proof.run_id.value,
        expected_owner_count=expected_owner_count,
    )
    publication_id = f"spub-{proof.boundary_tick:010d}"
    snapshot = build_scientific_models_snapshot(
        analysis,
        run_token=proof.run_id.value,
        publication_id=publication_id,
        finalized_through_tick=proof.boundary_tick,
    )
    outcome = publish_scientific_models_snapshot(
        snapshot, publisher=publisher, scientific_status="complete"
    )
    if outcome.status != "published" or outcome.publication_id is None:
        raise CompletedRunAnchorError(
            "observer_anchor_publication_missing"
        )
    from simulation.scientific_models_codec import (
        encode_scientific_models_snapshot,
    )

    encoded = encode_scientific_models_snapshot(snapshot)
    material = json.dumps(
        encoded,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    digest = hashlib.sha256(material).hexdigest()
    _write_anchor(
        anchor_root,
        proof=proof,
        publication_id=outcome.publication_id,
        digest=digest,
    )
    return ObserverAnchorReceipt(
        run_id=proof.run_id.value,
        publication_id=outcome.publication_id,
        digest=digest,
        boundary_tick=proof.boundary_tick,
        anchor_written=anchor_root is not None,
        reason="published",
    )


def _write_research_anchor(
    anchor_root: Path | None,
    *,
    proof: CompletedRunProof,
    family: object,
    publication_id: str,
    digest: str,
) -> bool:
    if anchor_root is None:
        return False
    from simulation.observer_evidence_anchor import (
        write_observer_research_anchor,
    )

    write_observer_research_anchor(
        anchor_root,
        family,
        ObserverEvidenceAnchor(
            run_id=proof.run_id.value,
            publication_id=publication_id,
            publication_digest=digest,
            boundary_tick=proof.boundary_tick,
            predecessor_commit_hash=proof.final_commit_hash,
        ),
    )
    return True


async def publish_completed_run_scientific_hypotheses(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
    publisher: _Publisher,
    anchor_root: Path | None,
) -> ObserverAnchorReceipt:
    """Compose and publish the canonical hypothesis snapshot at one boundary."""

    from experiments.scientific_hypotheses_completed_run import (
        build_completed_run_scientific_hypotheses_analysis,
    )
    from experiments.scientific_hypotheses_publication import (
        publish_scientific_hypotheses_snapshot,
    )
    from simulation.observer_research_modes import ObserverResearchFamily

    proof = await verify_completed_run(
        result, run_control=run_control, replay=replay
    )
    events = await _committed_events(replay, proof)
    analysis = build_completed_run_scientific_hypotheses_analysis(
        result,
        committed_events=events,  # type: ignore[arg-type]
        run_id=proof.run_id.value,
    )
    receipt = publish_scientific_hypotheses_snapshot(
        analysis=analysis,
        run_id=proof.run_id.value,
        publisher=publisher,
    )
    if not receipt.stored:
        raise CompletedRunAnchorError("observer_anchor_publication_missing")
    digest = str(receipt.digest).removeprefix("sha256:")
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise CompletedRunAnchorError("observer_anchor_digest_invalid")
    anchor_written = _write_research_anchor(
        anchor_root,
        proof=proof,
        family=ObserverResearchFamily.SCIENCE_HYPOTHESES,
        publication_id=receipt.publication_id,
        digest=digest,
    )
    return ObserverAnchorReceipt(
        run_id=proof.run_id.value,
        publication_id=receipt.publication_id,
        digest=digest,
        boundary_tick=proof.boundary_tick,
        anchor_written=anchor_written,
        reason="published",
    )


async def publish_completed_run_competing_theories(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
    publisher: _Publisher,
    anchor_root: Path | None,
) -> ObserverAnchorReceipt:
    """Compose and publish the canonical competing-theory snapshot."""

    from analysis.competing_theories_analysis import (
        harvest_competing_theories_analysis,
    )
    from experiments.competing_theories_completed_run import (
        build_completed_run_competing_theories_facts,
    )
    from experiments.competing_theories_publication import (
        compose_competing_theories_snapshot,
    )
    from simulation.competing_theories_codec import competing_theories_digest
    from simulation.observer_research_modes import ObserverResearchFamily

    proof = await verify_completed_run(
        result, run_control=run_control, replay=replay
    )
    ledgers = tuple(getattr(result, "competing_theory_ledgers", ()))
    facts = build_completed_run_competing_theories_facts(
        proof.run_id.value, ledgers
    )
    if facts is None:
        raise CompletedRunAnchorError("observer_anchor_source_missing")
    try:
        analysis = harvest_competing_theories_analysis(facts)
    except ValueError as exc:
        raise CompletedRunAnchorError("observer_anchor_source_invalid") from exc
    publication_id = f"cth-{proof.boundary_tick:010d}"
    snapshot = compose_competing_theories_snapshot(
        analysis,
        run_id=proof.run_id.value,
        publication_id=publication_id,
    )
    receipt = publisher.publish(snapshot)
    status = str(getattr(receipt, "status", "published"))
    if status != "published":
        raise CompletedRunAnchorError("observer_anchor_publication_missing")
    digest = competing_theories_digest(snapshot)
    anchor_written = _write_research_anchor(
        anchor_root,
        proof=proof,
        family=ObserverResearchFamily.SCIENCE_THEORIES,
        publication_id=publication_id,
        digest=digest,
    )
    return ObserverAnchorReceipt(
        run_id=proof.run_id.value,
        publication_id=publication_id,
        digest=digest,
        boundary_tick=proof.boundary_tick,
        anchor_written=anchor_written,
        reason="published",
    )


async def publish_completed_run_science_diffusion(
    result: object,
    *,
    run_control: RunControlRepository,
    replay: ReplayService,
    publisher: _Publisher,
    anchor_root: Path | None,
    config_fingerprint: str,
    capture_status: str,
    coverage: object,
    versions: object,
    assessment: object,
) -> ObserverAnchorReceipt:
    """Publish an explicitly captured diffusion assessment at one boundary."""

    from experiments.science_diffusion_publication import (
        compose_science_diffusion_snapshot,
    )
    from simulation.observer_research_modes import ObserverResearchFamily
    from simulation.science_diffusion_codec import science_diffusion_digest

    proof = await verify_completed_run(
        result, run_control=run_control, replay=replay
    )
    try:
        snapshot = compose_science_diffusion_snapshot(
            run_id=proof.run_id.value,
            config_fingerprint=config_fingerprint,
            capture_status=capture_status,
            boundary_tick=proof.boundary_tick,
            coverage=coverage,  # type: ignore[arg-type]
            versions=versions,  # type: ignore[arg-type]
            assessment=assessment,  # type: ignore[arg-type]
        )
    except ValueError as exc:
        raise CompletedRunAnchorError("observer_anchor_source_invalid") from exc
    receipt = publisher.publish(snapshot)
    if not bool(getattr(receipt, "stored", False)):
        raise CompletedRunAnchorError("observer_anchor_publication_missing")
    digest = science_diffusion_digest(snapshot)
    anchor_written = _write_research_anchor(
        anchor_root,
        proof=proof,
        family=ObserverResearchFamily.SCIENCE_DIFFUSION,
        publication_id=snapshot.publication_id,
        digest=digest,
    )
    return ObserverAnchorReceipt(
        run_id=proof.run_id.value,
        publication_id=snapshot.publication_id,
        digest=digest,
        boundary_tick=proof.boundary_tick,
        anchor_written=anchor_written,
        reason="published",
    )

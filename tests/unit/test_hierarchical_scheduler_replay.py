"""Durable scheduler decision journal tests (V4-52)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import pytest

from agents.models import AgentId
from simulation.branch_service import rematerialize_tick_append
from simulation.clock import Tick
from simulation.hierarchical_scheduler import (
    SchedulerDispatchClass,
    SchedulerOwnerDecision,
    SchedulerReason,
    SchedulerTickDecision,
    encode_scheduler_tick_decision,
    scheduler_tick_decision_sha256,
)
from simulation.history_archive import COMMIT_SEGMENT_BYTES
from simulation.journal import (
    PersistenceSerializationError,
    StreamedTickCommitVerifier,
    compute_commit_hash,
    decode_persistence,
    encode_persistence,
    hash_tick_payload,
)
from simulation.models import RunId
from simulation.persistence import (
    EVENT_SCHEMA_VERSION,
    PERSISTENCE_CODEC_VERSION,
    PROJECTOR_VERSION,
    DurableHead,
    TickAppendRequest,
    TickCommit,
)
from simulation.replay import ReplayService
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import RunnerPersistenceSpec, SimulationRunnerConfig
from simulation.runner_serialization import scheduler_schedule_fingerprint
from tests.typecheck.persistence_contracts import _MemoryRunRepository
from tests.unit.test_event_driven_cognition_runner import wait_planner as wait_planner
from tests.unit.test_hierarchical_scheduler_runner import v67_config
from tests.unit.test_persistent_simulation_service import _FakeJournal
from world.identifiers import WorldRevision


def _decision(tick: int = 0) -> SchedulerTickDecision:
    return SchedulerTickDecision(
        tick=tick,
        schedule_sha256="a" * 64,
        analytics_due=False,
        owners=(
            SchedulerOwnerDecision(
                owner_id=AgentId("agent-1"),
                reasons=(SchedulerReason.ROUTINE_DUE,),
                dispatch=SchedulerDispatchClass.ORDINARY,
                reflection_allowed=False,
            ),
        ),
    )


def _commit(decision: SchedulerTickDecision | None) -> TickCommit:
    payload = hash_tick_payload(())
    commit_hash = compute_commit_hash(
        predecessor_commit_hash=None,
        run_id=RunId("run-journal"),
        tick=Tick(0),
        base_revision=WorldRevision(0),
        resulting_revision=WorldRevision(1),
        event_hashes=(),
        payload_hash=payload,
        scheduler_decision=decision,
    )
    return TickCommit(
        run_id=RunId("run-journal"),
        tick=Tick(0),
        resulting_tick=Tick(1),
        base_revision=WorldRevision(0),
        resulting_revision=WorldRevision(1),
        predecessor_commit_hash=None,
        commit_hash=commit_hash,
        idempotency_key="journal-0",
        event_count=0,
        payload_hash=payload,
        scheduler_decision=decision,
    )


def test_legacy_commit_encoding_and_hash_preimage_stay_unchanged() -> None:
    commit = _commit(None)
    legacy_hash = compute_commit_hash(
        predecessor_commit_hash=None,
        run_id=RunId("run-journal"),
        tick=Tick(0),
        base_revision=WorldRevision(0),
        resulting_revision=WorldRevision(1),
        event_hashes=(),
        payload_hash=hash_tick_payload(()),
    )
    assert commit.commit_hash == legacy_hash
    document = json.loads(encode_persistence(commit))
    assert document["type"] == "tick_commit"
    assert "scheduler_decision" not in document["data"]
    assert decode_persistence(encode_persistence(commit), TickCommit) == commit

    with_decision = _commit(_decision())
    assert with_decision.commit_hash != legacy_hash
    assert decode_persistence(
        encode_persistence(with_decision), TickCommit
    ) == with_decision


def test_scheduler_tag_round_trips_and_binds_decision_digest() -> None:
    decision = _decision()
    commit = _commit(decision)
    payload = encode_persistence(commit)
    document = json.loads(payload)
    assert document["type"] == "tick_commit_scheduler_v1"
    assert document["data"]["scheduler_decision"] == json.loads(
        encode_scheduler_tick_decision(decision)
    )
    assert document["data"]["scheduler_decision"]["schema_version"] == (
        "scheduler-tick-decision-v1"
    )
    assert decode_persistence(payload, TickCommit) == commit
    assert scheduler_tick_decision_sha256(decision) != scheduler_tick_decision_sha256(
        replace(decision, analytics_due=True)
    )


def test_scheduler_tag_rejects_extra_keys_and_mutated_receipts() -> None:
    commit = _commit(_decision())
    document = json.loads(encode_persistence(commit))
    extra = json.loads(json.dumps(document))
    extra["data"]["extra"] = True
    with pytest.raises(PersistenceSerializationError):
        decode_persistence(json.dumps(extra).encode("utf-8"), TickCommit)

    missing = json.loads(json.dumps(document))
    del missing["data"]["scheduler_decision"]
    with pytest.raises(PersistenceSerializationError):
        decode_persistence(json.dumps(missing).encode("utf-8"), TickCommit)

    mutated = json.loads(json.dumps(document))
    mutated["data"]["scheduler_decision"]["owners"][0]["reasons"] = ["threat"]
    decoded = decode_persistence(json.dumps(mutated).encode("utf-8"), TickCommit)
    assert isinstance(decoded, TickCommit)
    assert decoded.scheduler_decision is not None
    assert decoded.scheduler_decision != commit.scheduler_decision
    # A mutated receipt can never authenticate against the stored commit hash.
    with pytest.raises(PersistenceSerializationError, match="commit_hash_mismatch"):
        StreamedTickCommitVerifier(decoded).finish()


def test_stored_receipt_digest_participates_in_commit_hash() -> None:
    decision = _decision()
    commit = _commit(decision)
    verifier = StreamedTickCommitVerifier(commit)
    verifier.finish()
    assert verifier.event_count == 0

    without = compute_commit_hash(
        predecessor_commit_hash=None,
        run_id=commit.run_id,
        tick=commit.tick,
        base_revision=commit.base_revision,
        resulting_revision=commit.resulting_revision,
        event_hashes=(),
        payload_hash=commit.payload_hash,
    )
    assert commit.commit_hash != without


class _LostCommitReply(_FakeJournal):
    async def append_tick(self, request: TickAppendRequest) -> TickCommit:
        await super().append_tick(request)
        raise OSError("commit reply lost")


@pytest.mark.asyncio
async def test_durable_v67_commit_binds_receipt_atomically(
    wait_planner: None,
) -> None:
    config = replace(
        v67_config(owners=2, ticks=4, idle=64),
        persistence=RunnerPersistenceSpec(durable=True),
    )
    journal = _FakeJournal()
    async with await SimulationRunner.from_config(
        config,
        run_id=RunId("run-v67-durable"),
        factories=RunnerDependencyFactories(
            run_repository=_MemoryRunRepository(),
            journal=journal,
        ),
    ) as runner:
        receipt = await runner.run_tick()
        commit = await journal.get_tick_commit(RunId("run-v67-durable"), Tick(0))
    assert receipt.scheduler_decision is not None
    assert commit is not None
    assert commit.scheduler_decision == receipt.scheduler_decision
    assert commit.commit_hash is not None


@pytest.mark.asyncio
async def test_missing_or_divergent_receipt_never_advances_live_engine(
    wait_planner: None,
) -> None:
    config = replace(
        v67_config(owners=1, ticks=3, idle=64),
        persistence=RunnerPersistenceSpec(durable=True),
    )
    journal = _FakeJournal()
    async with await SimulationRunner.from_config(
        config,
        run_id=RunId("run-v67-missing"),
        factories=RunnerDependencyFactories(
            run_repository=_MemoryRunRepository(),
            journal=journal,
        ),
    ) as runner:
        service = runner._durable
        assert service is not None
        runner._engine.observe()
        with pytest.raises(ValueError, match="scheduler_decision_required"):
            await service.resolve_tick(())
        assert runner.engine.tick.value == 0
        assert runner.ticks_committed == 0
        assert await journal.get_tick_commit(RunId("run-v67-missing"), Tick(0)) is None


@pytest.mark.asyncio
async def test_lost_commit_reply_fences_without_finalized_decision(
    wait_planner: None,
) -> None:
    config = replace(
        v67_config(owners=1, ticks=3, idle=64),
        persistence=RunnerPersistenceSpec(durable=True),
    )
    journal = _LostCommitReply()
    async with await SimulationRunner.from_config(
        config,
        run_id=RunId("run-v67-lost"),
        factories=RunnerDependencyFactories(
            run_repository=_MemoryRunRepository(),
            journal=journal,
        ),
    ) as runner:
        receipt = await runner.run_tick()
        assert receipt.scheduler_decision is None
        assert runner.ticks_committed == 0
        stored = await journal.get_tick_commit(RunId("run-v67-lost"), Tick(0))
        assert stored is not None and stored.scheduler_decision is not None
        recovered = await runner.recover_pending_finalizations()
        assert recovered.scheduler_decision is None


@pytest.mark.asyncio
async def test_cancelled_caller_keeps_shielded_durable_commit(
    wait_planner: None,
) -> None:
    class DelayedJournal(_FakeJournal):
        def __init__(self) -> None:
            super().__init__()
            self.entered = asyncio.Event()
            self.release = asyncio.Event()

        async def append_tick(self, request: TickAppendRequest) -> TickCommit:
            self.entered.set()
            await self.release.wait()
            return await super().append_tick(request)

    journal = DelayedJournal()
    config = replace(
        v67_config(owners=1, ticks=3, idle=64),
        persistence=RunnerPersistenceSpec(durable=True),
    )
    async with await SimulationRunner.from_config(
        config,
        run_id=RunId("run-v67-cancel"),
        factories=RunnerDependencyFactories(
            run_repository=_MemoryRunRepository(),
            journal=journal,
        ),
    ) as runner:
        task = asyncio.create_task(runner.run_tick())
        await journal.entered.wait()
        task.cancel()
        assert (await runner.run_tick()).scheduler_decision is None
        journal.release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        stored = await journal.get_tick_commit(RunId("run-v67-cancel"), Tick(0))
        assert stored is not None and stored.scheduler_decision is not None
        recovered = await runner.recover_pending_finalizations()
        assert recovered.scheduler_decision == stored.scheduler_decision


def test_append_request_requires_matching_tick() -> None:
    decision = _decision(tick=1)
    with pytest.raises(ValueError, match="tick must match"):
        TickAppendRequest(
            run_id=RunId("run-journal"),
            tick=Tick(0),
            expected_base_revision=WorldRevision(0),
            expected_predecessor_commit_hash=None,
            idempotency_key="journal-0",
            scheduler_decision=decision,
        )


def test_commit_hash_function_rejects_cross_tick_receipt() -> None:
    with pytest.raises(Exception, match="tick_mismatch"):
        compute_commit_hash(
            predecessor_commit_hash=None,
            run_id=RunId("run-journal"),
            tick=Tick(0),
            base_revision=WorldRevision(0),
            resulting_revision=WorldRevision(1),
            event_hashes=(),
            payload_hash=hash_tick_payload(()),
            scheduler_decision=_decision(tick=1),
        )


def _v67_commits(
    config: SimulationRunnerConfig,
    count: int,
    *,
    missing_decision_tick: int | None = None,
    wrong_schedule_tick: int | None = None,
) -> tuple[TickCommit, ...]:
    spec = config.hierarchical_scheduler
    assert spec is not None
    digest = scheduler_schedule_fingerprint(config)
    run_id = RunId("run-replay-v67")
    predecessor = None
    commits: list[TickCommit] = []
    for tick in range(count):
        decision = None
        if tick != missing_decision_tick:
            decision = SchedulerTickDecision(
                tick=tick,
                schedule_sha256=(
                    "f" * 64 if tick == wrong_schedule_tick else digest
                ),
                analytics_due=spec.analytics_due(tick),
                owners=(),
            )
        payload = hash_tick_payload(())
        commit_hash = compute_commit_hash(
            predecessor_commit_hash=predecessor,
            run_id=run_id,
            tick=Tick(tick),
            base_revision=WorldRevision(0),
            resulting_revision=WorldRevision(0),
            event_hashes=(),
            payload_hash=payload,
            scheduler_decision=decision,
        )
        commits.append(
            TickCommit(
                run_id=run_id,
                tick=Tick(tick),
                resulting_tick=Tick(tick + 1),
                base_revision=WorldRevision(0),
                resulting_revision=WorldRevision(0),
                predecessor_commit_hash=predecessor,
                commit_hash=commit_hash,
                idempotency_key=f"replay-{tick}",
                event_count=0,
                payload_hash=payload,
                scheduler_decision=decision,
            )
        )
        predecessor = commit_hash
    return tuple(commits)


class _SchedulerJournal(_FakeJournal):
    async def list_tick_commits_keyset(
        self,
        run_id: RunId,
        *,
        after_tick: Tick,
        through_tick: Tick,
        limit: int,
    ) -> tuple[TickCommit, ...]:
        rows = sorted(
            (
                commit
                for (value, _tick), commit in self.commits.items()
                if value == run_id.value
                and commit.tick.value > after_tick.value
                and commit.tick.value <= through_tick.value
            ),
            key=lambda commit: commit.tick.value,
        )
        return tuple(rows[:limit])


def _populate(
    journal: _SchedulerJournal, commits: tuple[TickCommit, ...]
) -> None:
    for commit in commits:
        journal.commits[(commit.run_id.value, commit.tick.value)] = commit


def _head(commits: tuple[TickCommit, ...]) -> DurableHead:
    return DurableHead(
        run_id=commits[0].run_id,
        next_tick=Tick(len(commits)),
        revision=commits[-1].resulting_revision,
        last_commit_hash=commits[-1].commit_hash,
        latest_event_tick=None,
        latest_event_sequence=None,
        event_schema_version=EVENT_SCHEMA_VERSION,
        projector_version=PROJECTOR_VERSION,
        persistence_codec_version=PERSISTENCE_CODEC_VERSION,
    )


@pytest.mark.asyncio
async def test_replay_scheduler_decisions_verified_ranges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = v67_config(owners=1, ticks=4, idle=64)
    commits = _v67_commits(config, 4)
    journal = _SchedulerJournal()
    _populate(journal, commits)
    head = _head(commits)

    async def fake_head(*_args: object, **_kwargs: object) -> DurableHead:
        return head

    monkeypatch.setattr("simulation.replay.resolve_durable_head", fake_head)
    service = ReplayService(_MemoryRunRepository(), journal, object())  # type: ignore[arg-type]

    full = [
        (commit_hash, decision.tick)
        async for commit_hash, decision in service.scheduler_decisions(
            commits[0].run_id,
            start_tick=0,
            end_tick_exclusive=4,
            config=config,
        )
    ]
    assert [tick for _hash, tick in full] == [0, 1, 2, 3]
    assert [commit_hash for commit_hash, _tick in full] == [
        commit.commit_hash for commit in commits
    ]

    interior = [
        (commit_hash, decision.tick)
        async for commit_hash, decision in service.scheduler_decisions(
            commits[0].run_id,
            start_tick=1,
            end_tick_exclusive=3,
            config=config,
        )
    ]
    assert [tick for _hash, tick in interior] == [1, 2]
    assert [commit_hash for commit_hash, _tick in interior] == [
        commits[1].commit_hash,
        commits[2].commit_hash,
    ]

    empty = [
        item
        async for item in service.scheduler_decisions(
            commits[0].run_id,
            start_tick=2,
            end_tick_exclusive=2,
            config=config,
        )
    ]
    assert empty == []

    with pytest.raises(ValueError, match="scheduler_range_ahead_of_head"):
        [
            item
            async for item in service.scheduler_decisions(
                commits[0].run_id,
                start_tick=0,
                end_tick_exclusive=5,
                config=config,
            )
        ]
    with pytest.raises(ValueError, match="scheduler_range_inverted"):
        [
            item
            async for item in service.scheduler_decisions(
                commits[0].run_id,
                start_tick=3,
                end_tick_exclusive=2,
                config=config,
            )
        ]


@pytest.mark.asyncio
async def test_replay_rejects_missing_or_wrong_schedule_receipts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = v67_config(owners=1, ticks=3, idle=64)
    missing = _v67_commits(config, 3, missing_decision_tick=1)
    journal = _SchedulerJournal()
    _populate(journal, missing)
    head = _head(missing)

    async def fake_head(*_args: object, **_kwargs: object) -> DurableHead:
        return head

    monkeypatch.setattr("simulation.replay.resolve_durable_head", fake_head)
    service = ReplayService(_MemoryRunRepository(), journal, object())  # type: ignore[arg-type]
    with pytest.raises(
        PersistenceSerializationError, match="scheduler_decision_missing"
    ):
        [
            item
            async for item in service.scheduler_decisions(
                missing[0].run_id,
                start_tick=0,
                end_tick_exclusive=3,
                config=config,
            )
        ]

    wrong = _v67_commits(config, 3, wrong_schedule_tick=1)
    journal = _SchedulerJournal()
    _populate(journal, wrong)
    head = _head(wrong)

    async def fake_wrong_head(*_args: object, **_kwargs: object) -> DurableHead:
        return head

    monkeypatch.setattr("simulation.replay.resolve_durable_head", fake_wrong_head)
    service = ReplayService(_MemoryRunRepository(), journal, object())  # type: ignore[arg-type]
    with pytest.raises(
        PersistenceSerializationError, match="scheduler_schedule_mismatch"
    ):
        [
            item
            async for item in service.scheduler_decisions(
                wrong[0].run_id,
                start_tick=0,
                end_tick_exclusive=3,
                config=config,
            )
        ]


def test_rematerialize_tick_append_copies_the_receipt() -> None:
    parent = _commit(_decision())
    request = rematerialize_tick_append(
        parent_commit=parent,
        parent_events=(),
        child_run_id=RunId("run-child"),
        predecessor_commit_hash=None,
    )
    assert request.scheduler_decision == parent.scheduler_decision


def test_default_archive_commit_segment_fits_a_maximum_receipt() -> None:
    assert COMMIT_SEGMENT_BYTES == 2 * 1024 * 1024




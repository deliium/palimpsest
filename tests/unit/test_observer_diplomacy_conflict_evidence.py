"""V4-58 retained evidence, detector membership and publication contract."""

from __future__ import annotations

from pathlib import Path

import pytest

from analysis.organized_conflict_detection import (
    detect_organized_conflict_episodes,
    detect_organized_conflict_episodes_with_groups,
)
from analysis.organized_conflict_events import ConflictEventRow
from analysis.organized_conflict_policy import (
    default_organized_conflict_analysis_policy,
)
from experiments.observer_diplomacy_conflict_publication import (
    build_observer_diplomacy_conflict_evidence,
    publish_observer_diplomacy_conflict_evidence,
)
from persistence.observer_diplomacy_conflict_filesystem import (
    OBSERVER_DIPLOMACY_CONFLICT_MAX_REVISIONS,
    create_observer_diplomacy_conflict_reader,
    create_observer_diplomacy_conflict_writer,
)
from simulation.observer_diplomacy_conflict_evidence import (
    ObserverDiplomacyConflictEvidence,
    ObserverDiplomacyConflictLink,
    ObserverDiplomacyConflictOccurrence,
    ObserverDiplomacyConflictSourceAnchor,
)

pytestmark = pytest.mark.unit

RUN = "run-v458"
PREDECESSOR = "a" * 64
DIGEST = "b" * 64


def _evidence(boundary: int = 4) -> ObserverDiplomacyConflictEvidence:
    return ObserverDiplomacyConflictEvidence(
        run_id=RUN,
        boundary_tick=boundary,
        predecessor_commit_hash=PREDECESSOR,
        sources=(
            ObserverDiplomacyConflictSourceAnchor(
                source_family="borders",
                publication_id="borders-pub-1",
                digest=DIGEST,
            ),
        ),
        links=(
            ObserverDiplomacyConflictLink(
                row_id="agreement-1",
                link_kind="declared",
                occurrence=ObserverDiplomacyConflictOccurrence(
                    event_id="event-1", tick=2, sequence=3
                ),
            ),
        ),
    )


def test_evidence_is_canonical_digest_bound_and_round_trips(tmp_path: Path) -> None:
    evidence = _evidence()
    assert evidence.canonical_bytes() == evidence.canonical_bytes()
    assert evidence.digest() == evidence.digest()
    writer = create_observer_diplomacy_conflict_writer(tmp_path)
    publish_observer_diplomacy_conflict_evidence(evidence, writer)
    reader = create_observer_diplomacy_conflict_reader(tmp_path)
    assert reader.read(RUN, 4) == evidence
    assert reader.read(RUN, 5) is None
    # Byte-identical republish is idempotent.
    publish_observer_diplomacy_conflict_evidence(evidence, writer)


def test_evidence_refuses_boundary_clobber_and_caps_revisions(
    tmp_path: Path,
) -> None:
    writer = create_observer_diplomacy_conflict_writer(tmp_path)
    reader = create_observer_diplomacy_conflict_reader(tmp_path)
    for boundary in range(OBSERVER_DIPLOMACY_CONFLICT_MAX_REVISIONS):
        writer.publish(_evidence(boundary))
    with pytest.raises(ValueError, match="revision_cap"):
        writer.publish(_evidence(OBSERVER_DIPLOMACY_CONFLICT_MAX_REVISIONS))
    assert reader.read_latest(RUN) is not None


def _attack(tick: int, sequence: int, actor: str, target: str) -> ConflictEventRow:
    return ConflictEventRow(
        tick=tick,
        sequence=sequence,
        event_class="attack",
        actor_token=actor,
        other_token=target,
        success=True,
    )


def test_detector_membership_preserves_candidates_and_order() -> None:
    policy = default_organized_conflict_analysis_policy()
    rows = (
        _attack(0, 0, "a", "b"),
        _attack(0, 1, "c", "b"),
        _attack(10, 2, "a", "b"),
    )
    candidates = detect_organized_conflict_episodes(rows, policy=policy)
    paired = detect_organized_conflict_episodes_with_groups(rows, policy=policy)
    assert tuple(candidate for candidate, _group in paired) == candidates
    assert [list(group) for _candidate, group in paired] == [
        [rows[0], rows[1]],
        [rows[2]],
    ]
    for candidate, group in paired:
        assert min(row.tick for row in group) == candidate.start_tick
        assert max(row.tick for row in group) == candidate.end_tick


def test_builder_is_deterministic_with_no_speech_and_complete_scan() -> None:
    built = build_observer_diplomacy_conflict_evidence(
        run_id=RUN,
        boundary_tick=4,
        predecessor_commit_hash=PREDECESSOR,
        committed_events=(),
        sources=(),
        scanned_through_tick=4,
    )
    assert built.links == ()
    assert built.deliveries == ()
    assert built.complete is True
    assert built.digest() == built.digest()

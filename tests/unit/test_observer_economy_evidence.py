"""V4-59 economy evidence document and filesystem store contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from persistence.observer_economy_filesystem import (
    create_observer_economy_publisher,
    create_observer_economy_reader,
)
from simulation.observer_economy_evidence import (
    OBSERVER_ECONOMY_MAX_BYTES,
    ObserverEconomyCoverage,
    ObserverEconomyEvidence,
    ObserverEconomyFamily,
    ObserverEconomyLane,
    ObserverEconomyReason,
    ObserverEconomySelector,
    ObserverEconomyTradeRow,
    ObserverEconomyWindow,
    mint_economy_row_id,
    product_selector_key,
)

pytestmark = pytest.mark.unit

RUN = "run-v459"
PREDECESSOR = "a" * 64


def _row(*, window: int = 0, index: int = 0) -> ObserverEconomyTradeRow:
    source_key = f"loc-a|loc-b|corridor-{index}"
    return ObserverEconomyTradeRow(
        row_id=mint_economy_row_id(ObserverEconomyFamily.TRADE, source_key, window),
        window_index=window,
        coverage=ObserverEconomyCoverage.COMPLETE,
        from_location_id="loc-a",
        to_location_id="loc-b",
        corridor_id=f"corridor-{index}",
        transfer_count=1,
        flow_counts=(("food", 1),),
    )


def _lanes(
    *,
    trade: ObserverEconomyLane | None = None,
) -> tuple[ObserverEconomyLane, ...]:
    lanes: list[ObserverEconomyLane] = []
    for family in ObserverEconomyFamily:
        if family is ObserverEconomyFamily.TRADE:
            lanes.append(trade or ObserverEconomyLane(family=family))
        else:
            lanes.append(ObserverEconomyLane(family=family))
    return tuple(lanes)


def _evidence(boundary_tick: int = 70) -> ObserverEconomyEvidence:
    windows: list[ObserverEconomyWindow] = []
    for index in range((boundary_tick + 31) // 32):
        start = index * 32
        end = min(start + 32, boundary_tick)
        windows.append(
            ObserverEconomyWindow(
                window_index=index,
                start_tick=start,
                end_tick=end,
                terminal_partial=end - start < 32,
                lanes=_lanes(),
                selectors=(
                    ObserverEconomySelector(
                        key=product_selector_key("food", "bread"),
                        label="bread",
                    ),
                ),
            )
        )
    return ObserverEconomyEvidence(
        run_id=RUN,
        boundary_tick=boundary_tick,
        predecessor_commit_hash=PREDECESSOR,
        windows=tuple(windows),
    )


def _wrapper(evidence: ObserverEconomyEvidence) -> dict[str, object]:
    return {"revision": evidence.digest(), "evidence": evidence.payload()}


def _write_wrapper(path: Path, wrapper: dict[str, object]) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "evidence.json").write_bytes(
        json.dumps(
            wrapper,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("utf-8")
    )


def test_round_trip_short_terminal_window_and_selector(tmp_path: Path) -> None:
    evidence = _evidence(70)
    assert len(evidence.windows) == 3
    assert evidence.windows[-1].terminal_partial is True
    assert evidence.windows[-1].start_tick == 64
    assert evidence.windows[-1].end_tick == 70
    writer = create_observer_economy_publisher(tmp_path)
    revision = writer.publish(evidence)
    assert revision == evidence.digest()
    read = create_observer_economy_reader(tmp_path).read(RUN)
    assert read is not None
    assert read.evidence == evidence
    assert read.revision == revision
    # A short terminal window describes elapsed time; it does not by itself
    # change an otherwise missing lane into an incomplete one.
    assert (
        read.evidence.windows[-1].lane(ObserverEconomyFamily.TRADE).coverage
        is ObserverEconomyCoverage.MISSING
    )


def test_complete_empty_lane_differs_from_missing_lane(tmp_path: Path) -> None:
    complete_empty = ObserverEconomyLane(
        family=ObserverEconomyFamily.TRADE,
        coverage=ObserverEconomyCoverage.COMPLETE,
        reason=ObserverEconomyReason.NONE,
        rows=(),
    )
    evidence = ObserverEconomyEvidence(
        run_id=RUN,
        boundary_tick=32,
        predecessor_commit_hash=PREDECESSOR,
        windows=(
            ObserverEconomyWindow(
                window_index=0,
                start_tick=0,
                end_tick=32,
                terminal_partial=False,
                lanes=_lanes(trade=complete_empty),
            ),
        ),
    )
    writer = create_observer_economy_publisher(tmp_path)
    writer.publish(evidence)
    read = create_observer_economy_reader(tmp_path).read(RUN)
    assert read is not None
    lane = read.evidence.windows[0].lane(ObserverEconomyFamily.TRADE)
    assert lane.coverage is ObserverEconomyCoverage.COMPLETE
    assert lane.rows == ()


def test_missing_lane_with_rows_and_duplicate_rows_are_rejected() -> None:
    row = _row()
    with pytest.raises(ValueError):
        ObserverEconomyLane(
            family=ObserverEconomyFamily.TRADE,
            coverage=ObserverEconomyCoverage.MISSING,
            reason=ObserverEconomyReason.NOT_CAPTURED,
            rows=(row,),
        )
    with pytest.raises(ValueError):
        ObserverEconomyWindow(
            window_index=0,
            start_tick=0,
            end_tick=32,
            terminal_partial=False,
            lanes=_lanes(
                trade=ObserverEconomyLane(
                    family=ObserverEconomyFamily.TRADE,
                    coverage=ObserverEconomyCoverage.COMPLETE,
                    reason=ObserverEconomyReason.NONE,
                    rows=(row, row),
                )
            ),
        )


def test_unknown_field_and_noncanonical_bytes_rejected(tmp_path: Path) -> None:
    evidence = _evidence(32)
    run_dir = tmp_path / RUN
    _write_wrapper(run_dir, _wrapper(evidence))

    payload = json.loads((run_dir / "evidence.json").read_text())
    payload["evidence"]["window_ticks"] = 32
    (run_dir / "evidence.json").write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":"))
    )
    with pytest.raises(ValueError):
        create_observer_economy_reader(tmp_path).read(RUN)

    _write_wrapper(run_dir, _wrapper(evidence))
    raw = (run_dir / "evidence.json").read_bytes()
    (run_dir / "evidence.json").write_bytes(raw + b"\n")
    with pytest.raises(ValueError):
        create_observer_economy_reader(tmp_path).read(RUN)


def test_digest_mutation_and_wrong_run_identity_rejected(tmp_path: Path) -> None:
    evidence = _evidence(32)
    run_dir = tmp_path / RUN
    wrapper = _wrapper(evidence)
    payload = wrapper["evidence"]
    assert isinstance(payload, dict)
    payload["boundary_tick"] = 33
    _write_wrapper(run_dir, wrapper)
    with pytest.raises(ValueError):
        create_observer_economy_reader(tmp_path).read(RUN)

    other = ObserverEconomyEvidence(
        run_id="run-other",
        boundary_tick=32,
        predecessor_commit_hash=PREDECESSOR,
        windows=evidence.windows,
    )
    _write_wrapper(run_dir, _wrapper(other))
    with pytest.raises(ValueError):
        create_observer_economy_reader(tmp_path).read(RUN)


def test_identical_retry_succeeds_and_conflict_fails_closed(tmp_path: Path) -> None:
    evidence = _evidence(32)
    writer = create_observer_economy_publisher(tmp_path)
    writer.publish(evidence)
    assert writer.publish(evidence) == evidence.digest()
    changed = ObserverEconomyEvidence(
        run_id=RUN,
        boundary_tick=31,
        predecessor_commit_hash=PREDECESSOR,
        windows=(
            ObserverEconomyWindow(
                window_index=0,
                start_tick=0,
                end_tick=31,
                terminal_partial=True,
                lanes=_lanes(),
            ),
        ),
    )
    with pytest.raises(ValueError):
        writer.publish(changed)


def test_row_cap_marks_partial(tmp_path: Path) -> None:
    rows = tuple(_row(index=index) for index in range(101))
    lane = ObserverEconomyLane(
        family=ObserverEconomyFamily.TRADE,
        coverage=ObserverEconomyCoverage.COMPLETE,
        reason=ObserverEconomyReason.NONE,
        rows=rows,
    )
    evidence = ObserverEconomyEvidence(
        run_id=RUN,
        boundary_tick=32,
        predecessor_commit_hash=PREDECESSOR,
        windows=(
            ObserverEconomyWindow(
                window_index=0,
                start_tick=0,
                end_tick=32,
                terminal_partial=False,
                lanes=_lanes(trade=lane),
            ),
        ),
    )
    writer = create_observer_economy_publisher(tmp_path)
    writer.publish(evidence)
    read = create_observer_economy_reader(tmp_path).read(RUN)
    assert read is not None
    capped = read.evidence.windows[0].lane(ObserverEconomyFamily.TRADE)
    assert len(capped.rows) == 100
    assert capped.coverage is ObserverEconomyCoverage.PARTIAL
    assert capped.reason is ObserverEconomyReason.LIMIT_REACHED


def test_symlink_and_oversize_reads_are_rejected(tmp_path: Path) -> None:
    evidence = _evidence(32)
    run_dir = tmp_path / RUN
    _write_wrapper(run_dir, _wrapper(evidence))
    target = tmp_path / "outside.json"
    target.write_bytes((run_dir / "evidence.json").read_bytes())
    (run_dir / "evidence.json").unlink()
    (run_dir / "evidence.json").symlink_to(target)
    assert create_observer_economy_reader(tmp_path).read(RUN) is None

    (run_dir / "evidence.json").unlink()
    (run_dir / "evidence.json").write_bytes(b"x" * (OBSERVER_ECONOMY_MAX_BYTES + 2))
    with pytest.raises(ValueError):
        create_observer_economy_reader(tmp_path).read(RUN)

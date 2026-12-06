"""Deterministic dense workload fixture shape and bounds."""

from __future__ import annotations

import json

import pytest

from tests.compose.observer_dense_workload import (
    DEFAULT_AGENTS,
    DEFAULT_EVENTS,
    DEFAULT_ICONS,
    burst_events,
    dense_events,
    dense_fixture,
    dense_world,
    event_pages,
    seek_frame,
    trace_digest,
)

pytestmark = pytest.mark.unit


def test_dense_world_counts_and_unique_identities() -> None:
    world = dense_world()
    assert len(world["agents"]) == DEFAULT_AGENTS
    assert (
        len(world["agents"]) + len(world["structures"]) + len(world["items"])
        >= DEFAULT_ICONS
    )
    assert len({row["entity_id"] for row in world["agents"]}) == DEFAULT_AGENTS
    assert len({row["location_id"] for row in world["locations"]}) == 32
    assert all(
        row["location_id"] in {loc["location_id"] for loc in world["locations"]}
        for row in world["agents"]
    )


def test_dense_fixture_is_json_safe_and_ordered() -> None:
    fixture = dense_fixture()
    encoded = json.dumps(fixture, separators=(",", ":"), sort_keys=True)
    assert "NaN" not in encoded
    assert "Infinity" not in encoded
    events = fixture["frame"]["events"]
    assert len(events) == DEFAULT_EVENTS
    assert [event["sequence"] for event in events] == list(range(DEFAULT_EVENTS))
    assert len({event["event_id"] for event in events}) == DEFAULT_EVENTS


def test_dense_fixture_can_omit_folded_frame_events() -> None:
    fixture = dense_fixture(include_frame_events=False)
    assert fixture["frame"]["events"] == []
    assert fixture["frame"]["cursor"]["after_sequence"] == DEFAULT_EVENTS


def test_burst_is_monotonic_and_server_shaped() -> None:
    events = burst_events(total=1_000, per_tick=64)
    assert len(events) == 1_000
    pairs = [(int(event["tick"]), int(event["sequence"])) for event in events]
    assert pairs == sorted(pairs)
    assert len(set(pairs)) == len(pairs)
    assert pairs[0] == (2, 0)
    assert [sequence for tick, sequence in pairs if tick == 2] == list(range(64))
    assert len({event["event_id"] for event in events}) == len(events)


def test_trace_digest_applies_strict_cursor_and_repeats() -> None:
    events = dense_events(count=8)
    repeated = events + events[:3]
    trace = trace_digest(repeated, after_tick=1, after_sequence=5)
    assert [int(event["sequence"]) for event in trace["accepted"]] == [6, 7]
    assert trace["count"] == 2
    assert (trace["final_tick"], trace["final_sequence"]) == (1, 7)
    repeated_trace = trace_digest(repeated, after_tick=1, after_sequence=5)
    assert repeated_trace["digest"] == trace["digest"]
    assert trace_digest(events[:2])["count"] == 2


def test_event_pages_cover_the_trace_once() -> None:
    events = burst_events(total=1_003, per_tick=17)
    pages = event_pages(events, limit=250)
    assert len(pages) == 5
    flattened = [event for page in pages for event in page["events"]]
    assert flattened == events
    assert all(page["count"] == len(page["events"]) for page in pages)
    assert all(page["count"] <= page["limit"] == 250 for page in pages)


def test_seek_frame_cursor_is_exact() -> None:
    frame = seek_frame(tick=9, sequence=42, run_id="run-x")
    cursor = frame["frame"]["cursor"]
    assert (cursor["after_tick"], cursor["after_sequence"]) == (9, 42)
    assert cursor["mode"] == "replay"
    assert len(frame["frame"]["world"]["agents"]) == DEFAULT_AGENTS

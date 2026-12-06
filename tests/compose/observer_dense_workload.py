"""Deterministic protocol-valid dense observer fixture for Web qualification."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "observer-protocol-v1"
DEFAULT_AGENTS = 5_000
DEFAULT_ICONS = 2_000
DEFAULT_EVENTS = 10_000
DEFAULT_PER_TICK = 64


def _event(
    index: int,
    *,
    tick: int,
    sequence: int,
    agent_count: int,
    prefix: str,
) -> dict[str, Any]:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "type": "AGENT_WAITED",
        "domain_kind": "agent",
        "event_id": f"{prefix}-{index:06d}",
        "tick": tick,
        "sequence": sequence,
        "actor_id": f"body-{index % agent_count:05d}",
        "target_id": None,
        "item_id": None,
        "resource_id": None,
        "artifact_id": None,
        "origin_location_id": None,
        "destination_location_id": None,
        "recipe_id": None,
        "structure_id": None,
        "season": "spring",
        "temperature_band": None,
        "hazard_kind": None,
        "declared_confidence_band": None,
        "journey": None,
        "participant_body_ids": [],
    }


def _location(index: int, *, packed: bool) -> dict[str, Any]:
    if packed:
        x = float(index % 8) * 120.0
        y = float(index // 8) * 120.0
    else:
        x = float(index % 64) * 640.0
        y = float(index // 64) * 640.0
    return {
        "location_id": f"loc-{index:03d}",
        "name": f"Loc {index}",
        "display_name": f"Location {index}",
        "neighbor_ids": [f"loc-{(index + 1) % 32:03d}"],
        "presentation": {
            "screen_position": {"x": x, "y": y},
            "visual_bounds": {
                "x": x - 48.0,
                "y": y - 48.0,
                "w": 96.0,
                "h": 96.0,
            },
            "theme": "stone",
            "icon_ref": "location",
            "connection_anchors": [],
        },
    }


def dense_world(
    *,
    agents: int = DEFAULT_AGENTS,
    icons: int = DEFAULT_ICONS,
    packed: bool = True,
) -> dict[str, Any]:
    if agents < 1 or icons < 0:
        raise ValueError("invalid dense workload size")
    location_count = 32 if packed else 1
    locations = [_location(index, packed=packed) for index in range(location_count)]
    agent_rows: list[dict[str, Any]] = []
    for index in range(agents):
        location_id = f"loc-{index % location_count:03d}"
        agent_rows.append(
            {
                "entity_id": f"body-{index:05d}",
                "agent_id": f"agent-{index:05d}",
                "location_id": location_id,
                "life_status": "alive",
                "inventory_ids": [],
                "presentation_slot": {
                    "slot_index": index % 256,
                    "local_x": None,
                    "local_y": None,
                },
            }
        )
    item_rows = []
    structure_rows = []
    for index in range(icons):
        location_id = f"loc-{index % location_count:03d}"
        if index % 2 == 0:
            item_rows.append(
                {
                    "item_id": f"item-{index:05d}",
                    "name": f"Item {index}",
                    "kind": "tool" if index % 4 == 0 else "food",
                    "location_id": location_id,
                    "holder_id": None,
                }
            )
        else:
            structure_rows.append(
                {
                    "structure_id": f"struct-{index:05d}",
                    "location_id": location_id,
                    "kind": "shelter",
                    "integrity": 1.0,
                    "stored_quantity": index % 3,
                }
            )
    return {
        "tick": 1,
        "revision": 1,
        "locations": locations,
        "agents": agent_rows,
        "items": item_rows,
        "resources": [
            {
                "resource_id": "res-water",
                "name": "Water",
                "kind": "water",
                "location_id": locations[0]["location_id"],
                "quantity": 20.0,
                "unit": "litre",
            }
        ],
        "structures": structure_rows,
        "artifacts": [],
        "weather": [],
        "season": "spring",
    }


def dense_events(
    *,
    count: int = DEFAULT_EVENTS,
    tick: int = 1,
    agent_count: int = DEFAULT_AGENTS,
) -> list[dict[str, Any]]:
    if count < 0 or agent_count < 1:
        raise ValueError("invalid dense event size")
    events: list[dict[str, Any]] = []
    for index in range(count):
        events.append(
            _event(
                index,
                tick=tick,
                sequence=index,
                agent_count=agent_count,
                prefix="evt",
            )
        )
    return events


def burst_events(
    *,
    total: int = 10_000,
    start_tick: int = 2,
    per_tick: int = DEFAULT_PER_TICK,
    agent_count: int = DEFAULT_AGENTS,
    prefix: str = "burst",
) -> list[dict[str, Any]]:
    """Ordered live burst: server-shaped per-tick sequences on later ticks."""
    if total < 0 or per_tick < 1 or start_tick < 1 or agent_count < 1:
        raise ValueError("invalid burst workload")
    events: list[dict[str, Any]] = []
    for index in range(total):
        events.append(
            _event(
                index,
                tick=start_tick + index // per_tick,
                sequence=index % per_tick,
                agent_count=agent_count,
                prefix=prefix,
            )
        )
    return events


def _fnv1a(text: str, *, seed: int = 2166136261) -> int:
    value = seed
    for byte in text.encode("utf-8"):
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return value


def digest_events(events: list[dict[str, Any]]) -> int:
    """Cumulative FNV-1a over accepted occurrences in append order."""
    digest = 2166136261
    for event in events:
        digest = _fnv1a(
            f'{event["tick"]}:{event["sequence"]}:{event["event_id"]}\n',
            seed=digest,
        )
    return digest


def trace_digest(
    events: list[dict[str, Any]],
    *,
    after_tick: int | None = None,
    after_sequence: int | None = None,
) -> dict[str, Any]:
    """Independent accepted-order expectation using the observer cursor rule."""
    accepted: list[dict[str, Any]] = []
    tick = after_tick
    sequence = after_sequence
    for event in events:
        event_tick = int(event["tick"])
        event_sequence = int(event["sequence"])
        if tick is not None and sequence is not None:
            if event_tick < tick or (event_tick == tick and event_sequence <= sequence):
                continue
        tick = event_tick
        sequence = event_sequence
        accepted.append(event)
    digest = 2166136261
    for event in accepted:
        digest = _fnv1a(
            f'{event["tick"]}:{event["sequence"]}:{event["event_id"]}\n',
            seed=digest,
        )
    return {
        "accepted": accepted,
        "count": len(accepted),
        "final_tick": tick,
        "final_sequence": sequence,
        "digest": digest,
    }


def event_pages(
    events: list[dict[str, Any]],
    *,
    limit: int = 250,
) -> list[dict[str, Any]]:
    if limit < 1:
        raise ValueError("invalid page limit")
    pages: list[dict[str, Any]] = []
    for start in range(0, len(events), limit):
        chunk = events[start : start + limit]
        pages.append({"count": len(chunk), "limit": limit, "events": chunk})
    return pages


def seek_frame(
    *,
    tick: int,
    sequence: int,
    agents: int = DEFAULT_AGENTS,
    icons: int = DEFAULT_ICONS,
    packed: bool = True,
    run_id: str = "run-v463-dense",
) -> dict[str, Any]:
    """Historical frame with an exact cursor for a dense seek acknowledgement."""
    if tick < 0 or sequence < 0:
        raise ValueError("invalid seek cursor")
    world = dense_world(agents=agents, icons=icons, packed=packed)
    world["tick"] = tick
    return {
        "protocol_version": PROTOCOL_VERSION,
        "frame": {
            "protocol_version": PROTOCOL_VERSION,
            "cursor": {
                "run_id": run_id,
                "mode": "replay",
                "tick": tick,
                "protocol_version": PROTOCOL_VERSION,
                "sequence": sequence,
                "after_tick": tick,
                "after_sequence": sequence,
            },
            "world": world,
            "events": [],
        },
    }


def dense_fixture(
    *,
    agents: int = DEFAULT_AGENTS,
    icons: int = DEFAULT_ICONS,
    events: int = DEFAULT_EVENTS,
    packed: bool = True,
    run_id: str = "run-v463-dense",
    include_frame_events: bool = True,
) -> dict[str, Any]:
    """Dense state frame.

    ``include_frame_events`` keeps the legacy folded-history fixture. Web
    qualification delivers the ordered receipts through event pages and the live
    trace instead, matching the bounded state body a real server emits.
    """
    return {
        "protocol_version": PROTOCOL_VERSION,
        "frame": {
            "protocol_version": PROTOCOL_VERSION,
            "cursor": {
                "run_id": run_id,
                "mode": "live",
                "tick": 1,
                "protocol_version": PROTOCOL_VERSION,
                "sequence": events,
                "after_tick": 1,
                "after_sequence": events,
            },
            "world": dense_world(agents=agents, icons=icons, packed=packed),
            "events": (
                dense_events(count=events, agent_count=agents)
                if include_frame_events
                else []
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--agents", type=int, default=DEFAULT_AGENTS)
    parser.add_argument("--icons", type=int, default=DEFAULT_ICONS)
    parser.add_argument("--events", type=int, default=DEFAULT_EVENTS)
    parser.add_argument("--spread", action="store_true")
    args = parser.parse_args(argv)
    payload = dense_fixture(
        agents=args.agents,
        icons=args.icons,
        events=args.events,
        packed=not args.spread,
    )
    Path(args.output).write_text(
        json.dumps(payload, separators=(",", ":"), sort_keys=True),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "agents": args.agents,
                "icons": args.icons,
                "events": args.events,
                "packed": not args.spread,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

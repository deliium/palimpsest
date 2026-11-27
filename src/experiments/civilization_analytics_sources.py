"""Normalize one sealed civilization-analytics harvest into aligned windows.

Detached adaptation only. Native owner ledgers are read for attribution and
immediately reduced to typed counts/roots; peer ledger payloads and raw
messages never reach a published DTO.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Final, Literal, NoReturn

from analysis.civilization_history_evidence import (
    CIVILIZATION_EVIDENCE_LANES,
    CIVILIZATION_HISTORY_POLICY_VERSION,
    CivilizationEvidenceError,
    CivilizationEvidenceWindow,
    CivilizationLaneCoverage,
    CivilizationLink,
    CivilizationMacroAnchor,
    CivilizationMember,
)
from analysis.macro_society_contract import MacroSocietyLane
from analysis.macro_society_detection import detect_macro_society_candidates
from analysis.macro_society_evidence import (
    MacroSocietyEdge,
    MacroSocietyToken,
    MacroSocietyWindowEvidence,
)
from analysis.organizations import harvest_organization_rows
from experiments.civilization_analytics_capture import (
    CIVILIZATION_ANALYTICS_WINDOW_TICKS,
    CivilizationAnalyticsCompletedHarvest,
    CivilizationAnalyticsPhysicalBoundary,
)
from simulation.cultural_evidence import (
    CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
    CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
)
from simulation.institution_networks_evidence import (
    InstitutionNetworkBoundaryFacts,
)

__all__ = [
    "CivilizationAlignmentError",
    "align_civilization_evidence",
    "lane_digest",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.civilization_analytics_sources"
)

_MAX_OWNER_ROWS: Final[int] = 256
_MAX_LINKS: Final[int] = 4_096
_SPEECH_KINDS: Final[frozenset[str]] = frozenset({"talk", "ask", "tell"})


class CivilizationAlignmentError(CivilizationEvidenceError):
    """Fail-closed alignment failure with a stable reason code."""


def lane_digest(rows: tuple[object, ...]) -> str:
    """Return a stable digest over canonicalized coverage rows."""
    payload = "|".join(
        ":".join(
            (
                row.lane,
                row.status,
                str(row.expected),
                str(row.observed),
                row.reason_code or "",
            )
        )
        for row in rows
        if isinstance(row, CivilizationLaneCoverage)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fail(code: str) -> NoReturn:
    raise CivilizationAlignmentError(code)


def _region_map(
    harvest: CivilizationAnalyticsCompletedHarvest,
) -> dict[str, str]:
    return {location: region for location, region in harvest.location_regions}


def _lifecycle_map(
    harvest: CivilizationAnalyticsCompletedHarvest,
) -> dict[str, tuple[str, int | None]]:
    records: dict[str, tuple[str, int | None]] = {
        agent_id: (cohort_id, generation)
        for _, agent_id, generation, cohort_id in harvest.initial_lifecycle
    }
    for event in harvest.events:
        if event.kind != "agent_created":
            continue
        agent_id = event.get("agent_id")
        body_id = event.get("body_id")
        cohort_id = event.get("cohort_id")
        generation = event.get("generation_index")
        if type(agent_id) is str and type(body_id) is str:
            records[agent_id] = (
                cohort_id if type(cohort_id) is str else "unknown",
                generation if type(generation) is int else None,
            )
    return records


def _boundary(
    harvest: CivilizationAnalyticsCompletedHarvest, tick: int
) -> CivilizationAnalyticsPhysicalBoundary | None:
    for row in harvest.physical_boundaries:
        if row.boundary_tick == tick:
            return row
    return None


def _institution_boundary(
    harvest: CivilizationAnalyticsCompletedHarvest, tick: int
) -> InstitutionNetworkBoundaryFacts | None:
    for row in harvest.institution_boundaries:
        if row.boundary_tick == tick:
            return row
    return None


def _roster(
    harvest: CivilizationAnalyticsCompletedHarvest,
    *,
    endpoint: int,
    locations: dict[str, str],
) -> tuple[tuple[CivilizationMember, ...], bool]:
    boundary = _boundary(harvest, endpoint)
    if boundary is None:
        return (), False
    in_transit: set[str] = set()
    for journey in boundary.journeys:
        in_transit.update(journey.participant_body_ids)
    lifecycle = _lifecycle_map(harvest)
    members: list[CivilizationMember] = []
    seen: set[str] = set()
    for body in boundary.bodies:
        if not body.living or body.owner_id is None:
            continue
        if body.body_id in in_transit:
            continue
        region = locations.get(body.location_id)
        if region is None:
            continue
        if body.owner_id in seen:
            continue
        seen.add(body.owner_id)
        cohort, generation = lifecycle.get(body.owner_id, ("unknown", None))
        members.append(
            CivilizationMember(
                agent_id=body.owner_id,
                body_id=body.body_id,
                region_id=region,
                cohort_id=cohort,
                generation_index=generation,
            )
        )
    members.sort(key=lambda row: row.agent_id)
    return tuple(members), True


def _resolve_person(
    token: object,
    members_by_id: dict[str, CivilizationMember],
    body_to_agent: dict[str, str],
) -> str | None:
    if type(token) is not str:
        return None
    if token in members_by_id:
        return token
    return body_to_agent.get(token)


def _event_edges(
    harvest: CivilizationAnalyticsCompletedHarvest,
    *,
    start: int,
    end: int,
    members_by_id: dict[str, CivilizationMember],
    body_to_agent: dict[str, str],
) -> tuple[MacroSocietyEdge, ...]:
    edges: list[MacroSocietyEdge] = []
    for event in harvest.events:
        if not (start <= event.tick < end):
            continue
        kind = event.kind
        if kind in _SPEECH_KINDS:
            target = event.get("recipient_id")
            lane = MacroSocietyLane.COMMUNICATION
        elif kind == "help":
            target = event.get("target_id")
            lane = MacroSocietyLane.INTERACTION
        elif kind == "give":
            target = event.get("recipient_id")
            lane = MacroSocietyLane.EXCHANGE
        elif kind == "exchange_completed":
            target = event.get("counterparty_id")
            lane = MacroSocietyLane.EXCHANGE
        elif kind == "journey_arrived":
            participants = event.get("participant_body_ids")
            if type(participants) is tuple and len(participants) == 2:
                target = None
                bodies = [
                    next(
                        (
                            member.agent_id
                            for member in members_by_id.values()
                            if member.body_id == body_id
                        ),
                        None,
                    )
                    for body_id in participants
                ]
                if len(bodies) == 2 and bodies[0] and bodies[1]:
                    if bodies[0] != bodies[1]:
                        edges.append(
                            MacroSocietyEdge(
                                lane=MacroSocietyLane.MIGRATION,
                                source_person_id=bodies[0],
                                target_person_id=bodies[1],
                                tick=event.tick,
                            )
                        )
            continue
        else:
            continue
        actor = _resolve_person(event.actor_id, members_by_id, body_to_agent)
        resolved_target = _resolve_person(target, members_by_id, body_to_agent)
        if actor is None or resolved_target is None:
            continue
        target = resolved_target
        if actor == target:
            continue
        edges.append(
            MacroSocietyEdge(
                lane=lane,
                source_person_id=actor,
                target_person_id=target,
                tick=event.tick,
            )
        )
    edges.sort(
        key=lambda row: (
            row.lane.value,
            row.source_person_id,
            row.target_person_id,
            row.tick,
        )
    )
    return tuple(edges)


def _institution_harvest(
    harvest: CivilizationAnalyticsCompletedHarvest, *, endpoint: int
) -> tuple[tuple[object, ...], InstitutionNetworkBoundaryFacts | None]:
    facts = _institution_boundary(harvest, endpoint)
    if facts is None:
        return (), None
    ledgers = tuple(
        bundle.organization_concepts
        for bundle in facts.owner_ledgers
        if bundle.organization_concepts is not None
    )
    try:
        rows = harvest_organization_rows(ledgers)
    except Exception:
        return (), facts
    return rows[: _MAX_OWNER_ROWS], facts


def _institution_links(
    rows: tuple[object, ...],
    *,
    members_by_id: dict[str, CivilizationMember],
) -> tuple[CivilizationLink, ...]:
    by_owner: dict[str, list[tuple[str, frozenset[str], frozenset[str]]]] = {}
    for row in rows:
        owner = getattr(getattr(row, "owner", None), "owner_id", None)
        if type(owner) is not str or owner not in members_by_id:
            continue
        concepts = []
        for concept in getattr(row, "concepts", ()):
            organization_id = getattr(concept, "organization_id", None)
            if type(organization_id) is not str:
                continue
            member_ids = frozenset(
                item.member_id
                for item in getattr(row, "members", ())
                if item.organization_id == organization_id
            )
            tokens = frozenset(
                item.label_token
                for item in getattr(row, "identities", ())
                if item.organization_id == organization_id
                and isinstance(item.label_token, str)
            )
            concepts.append((organization_id, member_ids, tokens))
        if concepts:
            by_owner[owner] = concepts

    owners = sorted(by_owner)
    links: list[CivilizationLink] = []
    for left_index, owner_a in enumerate(owners):
        for owner_b in owners[left_index + 1 :]:
            pair = None
            for concept_a, members_a, tokens_a in by_owner[owner_a]:
                for concept_b, members_b, tokens_b in by_owner[owner_b]:
                    shared_members = len(members_a & members_b) >= 2
                    shared_tokens = bool(tokens_a & tokens_b)
                    if shared_members or shared_tokens:
                        pair = (concept_a, concept_b)
                        break
                if pair is not None:
                    break
            if pair is None:
                continue
            links.append(
                CivilizationLink(
                    lane="institutions",
                    owner_a=owner_a,
                    owner_b=owner_b,
                    owner_a_key=f"{owner_a}:{pair[0]}",
                    owner_b_key=f"{owner_b}:{pair[1]}",
                    context_key=f"org:{pair[0]}|{pair[1]}",
                    carrier_kind="organization_concept",
                )
            )
            if len(links) >= _MAX_LINKS:
                return tuple(links)
    links.sort(key=lambda row: (row.owner_a, row.owner_b, row.context_key))
    return tuple(links)


def _kinds(value: object) -> tuple[str, ...]:
    if not isinstance(value, tuple):
        return ()
    return tuple(item for item in value if type(item) is str)


def _exchange_links(
    harvest: CivilizationAnalyticsCompletedHarvest,
    *,
    start: int,
    end: int,
    members_by_id: dict[str, CivilizationMember],
    body_to_agent: dict[str, str],
) -> tuple[CivilizationLink, ...]:
    links: list[CivilizationLink] = []
    for event in harvest.events:
        if event.kind != "exchange_completed" or not (start <= event.tick < end):
            continue
        actor = _resolve_person(event.actor_id, members_by_id, body_to_agent)
        counterparty = _resolve_person(
            event.get("counterparty_id"), members_by_id, body_to_agent
        )
        if actor is None or counterparty is None:
            continue
        if actor == counterparty:
            continue
        links.append(
            CivilizationLink(
                lane="economy",
                owner_a=actor,
                owner_b=counterparty,
                owner_a_key=f"{event.event_id}:a",
                owner_b_key=f"{event.event_id}:b",
                context_key=event.event_id,
                carrier_kind="exchange_completed",
                give_kinds=_kinds(event.get("give_item_kinds")),
                take_kinds=_kinds(event.get("take_item_kinds")),
            )
        )
        if len(links) >= _MAX_LINKS:
            break
    links.sort(key=lambda row: (row.owner_a, row.owner_b, row.owner_a_key))
    return tuple(links)


def _culture_links(
    harvest: CivilizationAnalyticsCompletedHarvest,
    *,
    start: int,
    end: int,
    members_by_id: dict[str, CivilizationMember],
    body_to_agent: dict[str, str],
) -> tuple[tuple[CivilizationLink, ...], int, int]:
    frames = [
        frame
        for frame in harvest.cultural_frames
        if start <= frame.boundary_tick <= end
    ]
    if not frames:
        return (), 0, 0
    teaching_events = {
        event.event_id: event for event in harvest.events if event.kind in _SPEECH_KINDS
    }
    observed = 0
    for frame in frames:
        if frame.boundary_tick != end:
            continue
        for owner in getattr(frame, "owners", ()):
            owner_id = getattr(getattr(owner, "owner_id", None), "value", None)
            if owner_id not in members_by_id:
                continue
            for channel in getattr(owner, "channels", ()):
                if (
                    channel.channel == CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE
                    and channel.coverage == CULTURAL_EVIDENCE_COVERAGE_COMPLETE
                ):
                    observed += 1
                    break

    links: list[CivilizationLink] = []
    source_entries: dict[tuple[str, str], str] = {}
    for frame in frames:
        for owner in getattr(frame, "owners", ()):
            source = getattr(getattr(owner, "owner_id", None), "value", None)
            if type(source) is not str:
                continue
            for channel in getattr(owner, "channels", ()):
                if channel.channel != CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE:
                    continue
                ledger = getattr(channel, "ledger", None)
                for entry in getattr(ledger, "entries", ()):
                    if not bool(getattr(entry, "active", False)):
                        continue
                    content_key = getattr(entry, "content_key", None)
                    entry_id = getattr(entry, "entry_id", None)
                    if type(content_key) is str and type(entry_id) is str:
                        key = (source, content_key)
                        previous = source_entries.get(key)
                        if previous is None or entry_id < previous:
                            source_entries[key] = entry_id

    for frame in frames:
        if frame.boundary_tick < start:
            continue
        for owner in getattr(frame, "owners", ()):
            receiver = getattr(getattr(owner, "owner_id", None), "value", None)
            if receiver not in members_by_id:
                continue
            for channel in getattr(owner, "channels", ()):
                if channel.channel != CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE:
                    continue
                ledger = getattr(channel, "ledger", None)
                for entry in getattr(ledger, "entries", ()):
                    if not bool(getattr(entry, "active", False)):
                        continue
                    teacher = getattr(entry, "teacher_agent_id", None)
                    source = getattr(teacher, "value", None)
                    if type(source) is not str:
                        teacher = getattr(entry, "source_agent_id", None)
                        source = getattr(teacher, "value", None)
                    if type(source) is not str or source not in members_by_id:
                        continue
                    if source == receiver:
                        continue
                    acquired = getattr(entry, "acquired_tick", None)
                    refs = tuple(getattr(entry, "evidence_refs", ()))
                    carrier = None
                    for ref in refs:
                        if not (isinstance(ref, str) and ref.startswith("teach:")):
                            continue
                        event_id = ref.partition(":")[2]
                        event = teaching_events.get(event_id)
                        if (
                            event is not None
                            and _resolve_person(
                                event.actor_id, members_by_id, body_to_agent
                            )
                            == source
                            and _resolve_person(
                                event.get("recipient_id"),
                                members_by_id,
                                body_to_agent,
                            )
                            == receiver
                            and type(acquired) is int
                            and event.tick <= acquired
                        ):
                            carrier = ref
                            break
                    if carrier is None:
                        continue
                    content_key = getattr(entry, "content_key", None)
                    source_entry = source_entries.get((source, content_key or ""))
                    entry_id = getattr(entry, "entry_id", None)
                    if type(entry_id) is not str or source_entry is None:
                        continue
                    links.append(
                        CivilizationLink(
                            lane="culture",
                            owner_a=source,
                            owner_b=receiver,
                            owner_a_key=f"{source}:{source_entry}",
                            owner_b_key=f"{receiver}:{entry_id}",
                            context_key=carrier,
                            carrier_kind="teaching",
                        )
                    )
                    if len(links) >= _MAX_LINKS:
                        links.sort(
                            key=lambda row: (row.owner_a, row.owner_b, row.owner_a_key)
                        )
                        return tuple(links), observed, len(frames)
    links.sort(key=lambda row: (row.owner_a, row.owner_b, row.owner_a_key))
    return tuple(links), observed, len(frames)


def _tokens(
    rows: tuple[object, ...],
    *,
    members_by_id: dict[str, CivilizationMember],
) -> tuple[MacroSocietyToken, ...]:
    tokens: list[MacroSocietyToken] = []
    for row in rows:
        owner = getattr(getattr(row, "owner", None), "owner_id", None)
        if owner not in members_by_id:
            continue
        for concept in getattr(row, "concepts", ()):
            organization_id = getattr(concept, "organization_id", None)
            if type(organization_id) is not str:
                continue
            for member in getattr(row, "members", ()):
                if (
                    member.organization_id == organization_id
                    and member.member_id in members_by_id
                ):
                    tokens.append(
                        MacroSocietyToken(
                            lane=MacroSocietyLane.INSTITUTION,
                            person_id=member.member_id,
                            token_id=f"org:{organization_id}",
                        )
                    )
    tokens.sort(key=lambda row: (row.person_id, row.token_id))
    return tuple(tokens)


def _anchor_id(member_ids: tuple[str, ...]) -> str:
    digest = hashlib.sha256(
        f"msoc-anchor.v1|{','.join(sorted(member_ids))}".encode()
    ).hexdigest()[:32]
    return f"msoc-anchor:{digest}"


def _macro_anchors(
    *,
    window_index: int,
    start: int,
    end: int,
    members: tuple[CivilizationMember, ...],
    edges: tuple[MacroSocietyEdge, ...],
    tokens: tuple[MacroSocietyToken, ...],
) -> tuple[CivilizationMacroAnchor, ...]:
    if not members:
        return ()
    evidence = MacroSocietyWindowEvidence(
        window_index=window_index,
        tick_start=start,
        tick_end=end - 1,
        person_ids=tuple(row.agent_id for row in members),
        edges=edges,
        tokens=tokens,
    )
    try:
        result = detect_macro_society_candidates(evidence)
    except Exception:
        result = None
    anchors: list[CivilizationMacroAnchor] = []
    if result is not None:
        for candidate in result.candidates:
            anchors.append(
                CivilizationMacroAnchor(
                    macro_id=_anchor_id(candidate.member_ids),
                    member_ids=candidate.member_ids,
                )
            )
    if not anchors and edges:
        adjacency: dict[str, set[str]] = {row.agent_id: set() for row in members}
        for edge in edges:
            adjacency[edge.source_person_id].add(edge.target_person_id)
            adjacency[edge.target_person_id].add(edge.source_person_id)
        seen: set[str] = set()
        for person in sorted(adjacency):
            if person in seen or not adjacency[person]:
                continue
            stack = [person]
            component: set[str] = set()
            while stack:
                current = stack.pop()
                if current in component:
                    continue
                component.add(current)
                stack.extend(adjacency[current] - component)
            seen |= component
            if len(component) < 2:
                continue
            members_sorted = tuple(sorted(component))
            anchors.append(
                CivilizationMacroAnchor(
                    macro_id=_anchor_id(members_sorted),
                    member_ids=members_sorted,
                )
            )
    known = {row.agent_id for row in members}
    unique: dict[str, CivilizationMacroAnchor] = {}
    for anchor in anchors:
        retained = tuple(
            member_id for member_id in anchor.member_ids if member_id in known
        )
        if len(retained) < 2:
            continue
        unique[anchor.macro_id] = CivilizationMacroAnchor(
            macro_id=anchor.macro_id, member_ids=retained
        )
    return tuple(sorted(unique.values(), key=lambda row: row.macro_id))


def _coverage(
    *,
    roster_ok: bool,
    member_count: int,
    macro_ok: bool,
    macro_observed: int,
    institution_ok: bool,
    institution_expected: int,
    institution_observed: int,
    exchange_observed: int,
    culture_expected: int,
    culture_observed: int,
    frame_count: int,
) -> tuple[CivilizationLaneCoverage, ...]:
    rows: list[CivilizationLaneCoverage] = []
    if not roster_ok:
        return tuple(
            CivilizationLaneCoverage(
                lane=lane,
                status="unavailable",
                expected=0,
                observed=0,
                reason_code="boundary_missing",
            )
            for lane in sorted(CIVILIZATION_EVIDENCE_LANES)
        )
    rows.append(
        CivilizationLaneCoverage(
            lane="demography",
            status="complete" if roster_ok else "unavailable",
            expected=member_count if roster_ok else 0,
            observed=member_count if roster_ok else 0,
            reason_code=None if roster_ok else "boundary_missing",
        )
    )
    rows.append(
        CivilizationLaneCoverage(
            lane="macro_society",
            status="complete" if macro_ok else "unavailable",
            expected=institution_expected,
            observed=macro_observed,
            reason_code=None if macro_ok else "boundary_missing",
        )
    )
    rows.append(
        CivilizationLaneCoverage(
            lane="institutions",
            status=(
                "complete"
                if institution_ok and institution_observed == institution_expected
                else ("partial" if institution_ok else "unavailable")
            ),
            expected=institution_expected,
            observed=institution_observed,
            reason_code=(
                None
                if institution_ok and institution_observed == institution_expected
                else ("owner_gap" if institution_ok else "sample_missing")
            ),
        )
    )
    rows.append(
        CivilizationLaneCoverage(
            lane="economy",
            status="complete" if roster_ok else "unavailable",
            expected=institution_expected,
            observed=exchange_observed,
            reason_code=None if roster_ok else "boundary_missing",
        )
    )
    rows.append(
        CivilizationLaneCoverage(
            lane="culture",
            status=(
                "complete"
                if frame_count > 0 and culture_observed == culture_expected
                else ("partial" if frame_count > 0 else "unavailable")
            ),
            expected=culture_expected,
            observed=culture_observed,
            reason_code=(
                None
                if frame_count > 0 and culture_observed == culture_expected
                else ("coverage_gap" if frame_count > 0 else "frame_missing")
            ),
        )
    )
    return tuple(sorted(rows, key=lambda row: row.lane))


def align_civilization_evidence(
    harvest: CivilizationAnalyticsCompletedHarvest,
) -> tuple[CivilizationEvidenceWindow, ...]:
    """Align all five lanes at exact study windows and finalized cutoffs."""

    if type(harvest) is not CivilizationAnalyticsCompletedHarvest:
        raise TypeError("harvest must be CivilizationAnalyticsCompletedHarvest")
    if harvest.policy_version != CIVILIZATION_HISTORY_POLICY_VERSION:
        _fail("civilization_history_policy_mismatch")

    locations = _region_map(harvest)
    windows: list[CivilizationEvidenceWindow] = []
    ticks = harvest.ticks_committed
    index = 0
    start = 0
    while start < ticks:
        end = min(start + CIVILIZATION_ANALYTICS_WINDOW_TICKS, ticks)
        endpoint = end
        members, roster_ok = _roster(
            harvest, endpoint=endpoint, locations=locations
        )
        members_by_id = {row.agent_id: row for row in members}
        body_to_agent = {row.body_id: row.agent_id for row in members}
        edges = _event_edges(
            harvest,
            start=start,
            end=end,
            members_by_id=members_by_id,
            body_to_agent=body_to_agent,
        )
        institution_rows, institution_facts = _institution_harvest(
            harvest, endpoint=endpoint
        )
        tokens = _tokens(institution_rows, members_by_id=members_by_id)
        anchors = _macro_anchors(
            window_index=index,
            start=start,
            end=end,
            members=members,
            edges=edges,
            tokens=tokens,
        )
        institution_links = _institution_links(
            institution_rows, members_by_id=members_by_id
        )
        exchange_links = _exchange_links(
            harvest,
            start=start,
            end=end,
            members_by_id=members_by_id,
            body_to_agent=body_to_agent,
        )
        culture_links, culture_observed, frame_count = _culture_links(
            harvest,
            start=start,
            end=end,
            members_by_id=members_by_id,
            body_to_agent=body_to_agent,
        )

        expected_owners = len(members)
        observed_owners = 0
        if institution_facts is not None:
            for bundle in institution_facts.owner_ledgers:
                if (
                    bundle.agent_id in members_by_id
                    and bundle.organization_concepts is not None
                ):
                    observed_owners += 1
        coverage = _coverage(
            roster_ok=roster_ok,
            member_count=expected_owners,
            macro_ok=roster_ok,
            macro_observed=len(anchors),
            institution_ok=institution_facts is not None,
            institution_expected=expected_owners,
            institution_observed=observed_owners,
            exchange_observed=len(exchange_links),
            culture_expected=expected_owners,
            culture_observed=culture_observed,
            frame_count=frame_count,
        )
        statuses = {row.status for row in coverage}
        status: Literal["complete", "partial", "unavailable"]
        if statuses == {"complete"}:
            status = "complete"
        elif "unavailable" in statuses and all(
            row.status == "unavailable" for row in coverage
        ):
            status = "unavailable"
        else:
            status = "partial"
        windows.append(
            CivilizationEvidenceWindow(
                window_index=index,
                tick_start=start,
                tick_end=end,
                endpoint_tick=endpoint,
                status=status,
                members=members,
                macro_anchors=anchors,
                institution_links=institution_links,
                exchange_links=exchange_links,
                cultural_links=culture_links,
                coverage=coverage,
            )
        )
        _LOG.debug(
            "civilization_window_aligned run_id=%s index=%s start=%s end=%s "
            "status=%s members=%s anchors=%s institution_links=%s "
            "exchange_links=%s cultural_links=%s",
            harvest.run_id,
            index,
            start,
            end,
            status,
            len(members),
            len(anchors),
            len(institution_links),
            len(exchange_links),
            len(culture_links),
        )
        start = end
        index += 1

    _LOG.info(
        "civilization_evidence_aligned run_id=%s study=%s windows=%s lanes=%s",
        harvest.run_id,
        harvest.study_id,
        len(windows),
        len(CIVILIZATION_EVIDENCE_LANES),
    )
    return tuple(windows)

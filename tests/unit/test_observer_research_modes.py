"""V4-60 bounded research-mode contract, anchors and science projection."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from fastapi import Response
from pydantic import SecretStr
from starlette.requests import Request

from api.errors import ApiError
from api.observer_research_modes import (
    ObserverResearchModesQuery,
    ObserverResearchModesReadService,
)
from api.observer_research_modes_schemas import (
    ScienceHypothesisRowOut,
    validate_observer_research_response,
)
from api.observer_research_science import ObserverResearchScience
from api.observer_service import ObserverReadService
from api.routes.observer_research_modes import get_observer_research_modes
from infrastructure.settings import load_settings
from simulation.competing_theories_models import CompetingTheoriesSnapshot
from simulation.engine import WorldEngine
from simulation.observer_evidence_anchor import (
    ObserverEvidenceAnchor,
    read_observer_research_anchor,
    write_observer_evidence_anchor,
    write_observer_research_anchor,
)
from simulation.observer_research_modes import (
    EcologyChangeRow,
    EcologyDisasterRow,
    EpidemicInfectionRow,
    EpidemicSpreadRow,
    EpidemicSymptomRow,
    ObserverResearchAvailability,
    ObserverResearchFamily,
)
from simulation.replay import _project_research_receipts
from simulation.science_diffusion_codec import science_diffusion_digest
from simulation.science_diffusion_models import ScienceDiffusionSnapshot
from simulation.scientific_models_codec import scientific_models_snapshot_digest
from simulation.scientific_models_models import ScientificModelsSnapshot
from world.disasters import DisasterKind, DisasterOrigin
from world.effects import SystemCause, SystemEffectFamily
from world.events import (
    EVENT_SCHEMA_REPLAY_V24,
    EVENT_SCHEMA_REPLAY_V25,
    EVENT_SCHEMA_REPLAY_V26,
    EVENT_SCHEMA_REPLAY_V29,
    DisasterLocationTargetView,
    DisasterOutcome,
    DisasterResolved,
    DisasterSurgeEffectRecord,
    DiseaseRowView,
    DiseaseStateChanged,
    EcologicalResourceChanged,
    EventDetails,
    ResourceNodeDepleted,
    ResourceNodeRecovered,
    ResourcePressureRecorded,
    WorldEvent,
    build_occurrence_context,
)
from world.identifiers import EntityId, EventId, RequestId, WorldId, WorldRevision

pytestmark = pytest.mark.unit

RUN = "run-v460-research"
BOUNDARY = 32
PREDECESSOR = "b" * 64
DIGEST = "a" * 64


def _anchor(
    *,
    family: ObserverResearchFamily = ObserverResearchFamily.SCIENCE_HYPOTHESES,
    boundary: int = BOUNDARY,
    publication_id: str = "hpub-test",
    digest: str = DIGEST,
    predecessor: str = PREDECESSOR,
) -> ObserverEvidenceAnchor:
    return ObserverEvidenceAnchor(
        run_id=RUN,
        publication_id=publication_id,
        publication_digest=digest,
        boundary_tick=boundary,
        predecessor_commit_hash=predecessor,
    )


class _HypothesesReader:
    def __init__(self, snapshot: object) -> None:
        self.snapshot = snapshot
        self.calls: list[tuple[str, str | None]] = []

    def read_snapshot(self, run_id: str, publication_id: str | None = None) -> object:
        self.calls.append((run_id, publication_id))
        return self.snapshot


def _snapshot() -> object:
    return SimpleNamespace(
        publication_id="hpub-test",
        internal_digest=f"sha256:{DIGEST}",
        coverage=(
            SimpleNamespace(window_index=0, coverage="complete", state="complete"),
            SimpleNamespace(window_index=1, coverage="complete", state="complete"),
        ),
        hypotheses=(
            SimpleNamespace(
                window_index=0,
                hypothesis_token="hyp-old",
                status="active",
                condition_pairs=(),
                coverage="complete",
            ),
            SimpleNamespace(
                window_index=1,
                hypothesis_token="hyp-a",
                status="supported",
                condition_pairs=(("location", "loc-a"),),
                coverage="complete",
            ),
            SimpleNamespace(
                window_index=1,
                hypothesis_token="hyp-b",
                status="inconclusive",
                condition_pairs=(("location", "loc-hidden"),),
                coverage="complete",
            ),
        ),
    )


class _Observer:
    def __init__(self, *, predecessor: str | None = PREDECESSOR) -> None:
        self.calls = 0
        self.predecessor = predecessor

    async def resolve_v4_history(
        self,
        run_id: str,
        *,
        tick: int | None,
        through_sequence: int | None,
        family: object,
    ) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(
            v4_proof=SimpleNamespace(
                resolved_tick=BOUNDARY if tick is None else tick,
                resolved_through_sequence=None,
                predecessor_commit_hash=self.predecessor,
            ),
            scene=SimpleNamespace(
                locations=(
                    SimpleNamespace(entity_id=SimpleNamespace(value="loc-a")),
                )
            ),
        )

    async def project_research_mode(
        self,
        run_id: str,
        *,
        family: object,
        boundary: int,
        window_start: int,
    ) -> object:
        return SimpleNamespace(
            availability=ObserverResearchAvailability.DISABLED,
            reason="source_unconfigured",
            rows=(),
            source_fingerprint="0" * 64,
        )


def _service(
    tmp_path: Path,
    *,
    reader: object | None = None,
    anchor: bool = True,
    predecessor: str | None = PREDECESSOR,
) -> ObserverResearchModesReadService:
    root = tmp_path / "science"
    if anchor:
        write_observer_research_anchor(
            root,
            ObserverResearchFamily.SCIENCE_HYPOTHESES,
            _anchor(predecessor=PREDECESSOR if predecessor is None else predecessor),
        )
    science = ObserverResearchScience(
        hypotheses_reader=reader,
        models_reader=None,
        diffusion_reader=None,
        theories_reader=None,
        anchor_roots={
            ObserverResearchFamily.SCIENCE_HYPOTHESES: root,
            ObserverResearchFamily.SCIENCE_MODELS: None,
            ObserverResearchFamily.SCIENCE_DIFFUSION: None,
            ObserverResearchFamily.SCIENCE_THEORIES: None,
        },
    )
    return ObserverResearchModesReadService(
        cast(ObserverReadService, _Observer(predecessor=predecessor)),
        science=science,
    )


def _query(**overrides: object) -> ObserverResearchModesQuery:
    values = {
        "family": ObserverResearchFamily.SCIENCE_HYPOTHESES.value,
        "boundary": BOUNDARY,
        "limit": 25,
    }
    values.update(overrides)
    return ObserverResearchModesQuery(**values)  # type: ignore[arg-type]


async def test_disabled_source_returns_no_rows_and_no_revision(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, reader=None, anchor=False)
    result = await service.read(RUN, _query())
    assert result.availability == "disabled"
    assert result.reason == "source_unconfigured"
    assert result.rows == ()
    assert result.revision is None
    assert result.next_after_key is None


async def test_no_anchor_is_unavailable_not_empty(tmp_path: Path) -> None:
    reader = _HypothesesReader(_snapshot())
    service = _service(tmp_path, reader=reader, anchor=False)
    result = await service.read(RUN, _query())
    assert result.availability == "boundary_unavailable"
    assert result.rows == ()
    assert result.revision is None


async def test_hypothesis_projection_keeps_only_accepted_context(
    tmp_path: Path,
) -> None:
    reader = _HypothesesReader(_snapshot())
    service = _service(tmp_path, reader=reader)
    result = await service.read(RUN, _query())
    assert result.availability == "available"
    hypothesis_rows = [
        row for row in result.rows if isinstance(row, ScienceHypothesisRowOut)
    ]
    assert len(hypothesis_rows) == len(result.rows)
    assert [row.hypothesis_token for row in hypothesis_rows] == ["hyp-a", "hyp-b"]
    assert hypothesis_rows[0].declared_location_id == "loc-a"
    assert hypothesis_rows[1].declared_location_id is None
    assert hypothesis_rows[0].row_kind == "science_hypothesis"
    assert result.revision is not None and len(result.revision) == 64
    assert result.publication_id == "hpub-test"


async def test_page_continuation_is_bound_to_same_revision(
    tmp_path: Path,
) -> None:
    reader = _HypothesesReader(_snapshot())
    service = _service(tmp_path, reader=reader)
    first = await service.read(RUN, _query(limit=1))
    assert first.next_after_key == "hyp-a"
    second = await service.read(
        RUN,
        _query(
            limit=1,
            revision=first.revision,
            after_key=first.next_after_key,
        ),
    )
    second_rows = [
        row for row in second.rows if isinstance(row, ScienceHypothesisRowOut)
    ]
    assert len(second_rows) == len(second.rows)
    assert [row.hypothesis_token for row in second_rows] == ["hyp-b"]
    assert second.next_after_key is None
    with pytest.raises(ApiError) as exc:
        await service.read(
            RUN,
            _query(limit=1, revision="f" * 64, after_key=first.next_after_key),
        )
    assert exc.value.code == "observer_research_revision_mismatch"


async def test_unknown_after_key_is_rejected(tmp_path: Path) -> None:
    reader = _HypothesesReader(_snapshot())
    service = _service(tmp_path, reader=reader)
    first = await service.read(RUN, _query(limit=1))
    with pytest.raises(ApiError) as exc:
        await service.read(
            RUN,
            _query(
                limit=1,
                revision=first.revision,
                after_key="missing",
            ),
        )
    assert exc.value.code == "invalid_observer_research_modes_query"


async def test_history_window_is_bounded_and_not_implicit_latest(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, reader=_HypothesesReader(_snapshot()), anchor=False)
    disabled = await service.read(
        RUN,
        _query(family="ecology_changes", boundary=32, window_start=0),
    )
    assert disabled.availability == "disabled"
    assert disabled.rows == ()
    with pytest.raises(ApiError):
        await service.read(
            RUN,
            _query(family="ecology_changes", boundary=32, window_start=40),
        )
    with pytest.raises(ApiError):
        await service.read(
            RUN,
            _query(
                family="science_hypotheses",
                boundary=32,
                window_start=0,
            ),
        )


async def test_schema_rejects_cross_family_rows() -> None:
    with pytest.raises(ValueError):
        validate_observer_research_response(
            {
                "family": "science_hypotheses",
                "run_id": RUN,
                "boundary": 32,
                "evidence_class": "subjective_evidence",
                "availability": "available",
                "revision": DIGEST,
                "rows": [
                    {
                        "row_kind": "epidemic_infection",
                        "row_id": "body-a",
                        "body_id": "body-a",
                        "phase": "active",
                    }
                ],
            }
        )


async def test_anchor_reader_never_falls_back_to_another_boundary(
    tmp_path: Path,
) -> None:
    root = tmp_path / "science"
    write_observer_research_anchor(
        root,
        ObserverResearchFamily.SCIENCE_HYPOTHESES,
        _anchor(boundary=16),
    )
    assert (
        read_observer_research_anchor(
            root, RUN, ObserverResearchFamily.SCIENCE_HYPOTHESES, 32
        )
        is None
    )
    assert (
        read_observer_research_anchor(
            root, RUN, ObserverResearchFamily.SCIENCE_HYPOTHESES, 16
        )
        is not None
    )


def _models_snapshot() -> ScientificModelsSnapshot:
    return ScientificModelsSnapshot(
        schema_version="scientific-models-snapshot-v1",
        policy_version="scientific-models-publication.v1",
        run_token="3" * 32,
        publication_id=f"spub-{BOUNDARY:010d}",
        finalized_through_tick=BOUNDARY,
        coverage_status="complete",
    )


class _ModelReader:
    def __init__(self, snapshot: object) -> None:
        self.snapshot = snapshot
        self.calls: list[str | None] = []

    def read_snapshot(
        self, run_id: str, publication_id: str | None = None
    ) -> object:
        self.calls.append(publication_id)
        return self.snapshot


async def test_models_reuse_existing_publication_anchor(
    tmp_path: Path,
) -> None:
    root = tmp_path / "models"
    snapshot = _models_snapshot()
    digest = scientific_models_snapshot_digest(snapshot)
    write_observer_evidence_anchor(
        root,
        ObserverEvidenceAnchor(
            run_id=RUN,
            publication_id=snapshot.publication_id,
            publication_digest=digest,
            boundary_tick=BOUNDARY,
            predecessor_commit_hash=PREDECESSOR,
        ),
    )
    science = ObserverResearchScience(
        hypotheses_reader=None,
        models_reader=_ModelReader(snapshot),
        diffusion_reader=None,
        theories_reader=None,
        anchor_roots={
            ObserverResearchFamily.SCIENCE_HYPOTHESES: None,
            ObserverResearchFamily.SCIENCE_MODELS: root,
            ObserverResearchFamily.SCIENCE_DIFFUSION: None,
            ObserverResearchFamily.SCIENCE_THEORIES: None,
        },
    )
    projection = science.read(
        ObserverResearchFamily.SCIENCE_MODELS,
        run_id=RUN,
        boundary=BOUNDARY,
        accepted_locations=frozenset(),
        predecessor_commit_hash=PREDECESSOR,
    )
    assert projection.availability.value == "available"
    assert projection.rows == ()
    assert projection.publication_id == snapshot.publication_id


def _diffusion_snapshot() -> ScienceDiffusionSnapshot:
    return ScienceDiffusionSnapshot(
        run_id=RUN,
        publication_id="sdf-" + "1" * 64,
        policy_version="science-diffusion-policy.v1",
        input_revision="2" * 64,
        boundary_tick=BOUNDARY,
    )


class _DiffusionReader:
    def __init__(self, snapshot: object) -> None:
        self.snapshot = snapshot

    def read(
        self, run_id: str, publication_id: str | None = None
    ) -> object | None:
        return self.snapshot


async def test_diffusion_anchor_and_rows_are_allowlisted(
    tmp_path: Path,
) -> None:
    root = tmp_path / "diffusion"
    snapshot = _diffusion_snapshot()
    digest = science_diffusion_digest(snapshot)
    write_observer_research_anchor(
        root,
        ObserverResearchFamily.SCIENCE_DIFFUSION,
        ObserverEvidenceAnchor(
            run_id=RUN,
            publication_id=snapshot.publication_id,
            publication_digest=digest,
            boundary_tick=BOUNDARY,
            predecessor_commit_hash=PREDECESSOR,
        ),
    )
    science = ObserverResearchScience(
        hypotheses_reader=None,
        models_reader=None,
        diffusion_reader=_DiffusionReader(snapshot),
        theories_reader=None,
        anchor_roots={
            ObserverResearchFamily.SCIENCE_HYPOTHESES: None,
            ObserverResearchFamily.SCIENCE_MODELS: None,
            ObserverResearchFamily.SCIENCE_DIFFUSION: root,
            ObserverResearchFamily.SCIENCE_THEORIES: None,
        },
    )
    projection = science.read(
        ObserverResearchFamily.SCIENCE_DIFFUSION,
        run_id=RUN,
        boundary=BOUNDARY,
        accepted_locations=frozenset(),
        predecessor_commit_hash=PREDECESSOR,
    )
    assert projection.availability.value in {"available", "partial"}
    assert projection.rows == ()


class _TheoryReader:
    def __init__(self, snapshot: object) -> None:
        self.snapshot = snapshot

    def read(
        self, run_id: str, publication_id: str | None = None
    ) -> object | None:
        return self.snapshot


async def test_theory_anchor_is_required_for_an_exact_boundary(
    tmp_path: Path,
) -> None:
    root = tmp_path / "theories"
    snapshot = CompetingTheoriesSnapshot(
        run_id=RUN, publication_id="cth-" + "3" * 32
    )
    from simulation.competing_theories_codec import competing_theories_digest

    write_observer_research_anchor(
        root,
        ObserverResearchFamily.SCIENCE_THEORIES,
        ObserverEvidenceAnchor(
            run_id=RUN,
            publication_id=snapshot.publication_id,
            publication_digest=competing_theories_digest(snapshot),
            boundary_tick=BOUNDARY,
            predecessor_commit_hash=PREDECESSOR,
        ),
    )
    science = ObserverResearchScience(
        hypotheses_reader=None,
        models_reader=None,
        diffusion_reader=None,
        theories_reader=_TheoryReader(snapshot),
        anchor_roots={
            ObserverResearchFamily.SCIENCE_HYPOTHESES: None,
            ObserverResearchFamily.SCIENCE_MODELS: None,
            ObserverResearchFamily.SCIENCE_DIFFUSION: None,
            ObserverResearchFamily.SCIENCE_THEORIES: root,
        },
    )
    projection = science.read(
        ObserverResearchFamily.SCIENCE_THEORIES,
        run_id=RUN,
        boundary=BOUNDARY,
        accepted_locations=frozenset(),
        predecessor_commit_hash=PREDECESSOR,
    )
    assert projection.availability.value in {"available", "partial"}
    assert projection.rows == ()


def _event(
    details: EventDetails,
    *,
    tick: int,
    sequence: int,
    event_id: str,
    target: EntityId | None = None,
    schema: int | None = None,
) -> WorldEvent:
    if schema is None:
        if isinstance(details, DiseaseStateChanged):
            schema = EVENT_SCHEMA_REPLAY_V24
        elif isinstance(details, DisasterResolved):
            schema = EVENT_SCHEMA_REPLAY_V26
        elif isinstance(details, ResourcePressureRecorded):
            schema = EVENT_SCHEMA_REPLAY_V29
        else:
            schema = EVENT_SCHEMA_REPLAY_V25
    return WorldEvent(
        event_id=EventId(event_id),
        run_id=RUN,
        world_id=WorldId("world-v460"),
        tick=tick,
        sequence=sequence,
        request_id=RequestId(f"sys-{event_id}"),
        resulting_revision=WorldRevision(tick + 1),
        schema_version=schema,
        details=details,
        target_id=target,
        cause=SystemCause(
            RequestId(f"sys-{event_id}"),
            SystemEffectFamily.DISEASE,
            target or EntityId("body-a"),
            sequence,
        ),
        occurrence=build_occurrence_context(details, origin_location_id=None),
    )


def test_engine_infection_projection_omits_due_tick_and_transit() -> None:
    body = EntityId("body-a")
    traveller = EntityId("body-b")
    condition = SimpleNamespace(phase=SimpleNamespace(value="active"))
    state = SimpleNamespace(
        disease_state={body: condition, traveller: condition},
        bodies={
            body: SimpleNamespace(location_id=EntityId("loc-a")),
            traveller: SimpleNamespace(location_id=EntityId("loc-b")),
        },
        journeys={
            "journey-1": SimpleNamespace(
                participant_body_ids=(traveller,),
            )
        },
    )
    proxy = SimpleNamespace(
        _snapshot=SimpleNamespace(world=SimpleNamespace(state=state))
    )
    rows = cast(
        "tuple[EpidemicInfectionRow, ...] | None",
        WorldEngine.detached_research_infections(proxy),  # type: ignore[arg-type]
    )
    assert rows is not None
    assert [(row.body_id, row.location_id) for row in rows] == [
        ("body-a", "loc-a"),
        ("body-b", None),
    ]
    assert not hasattr(rows[0], "due_tick")

    disabled = SimpleNamespace(
        _snapshot=SimpleNamespace(
            world=SimpleNamespace(
                state=SimpleNamespace(
                    disease_state=None, bodies={}, journeys=None
                )
            )
        )
    )
    assert WorldEngine.detached_research_infections(disabled) is None  # type: ignore[arg-type]


def test_epidemic_symptom_transitions_are_net_and_attributed() -> None:
    body = EntityId("body-a")
    events = (
        _event(
            DiseaseStateChanged(
                body_id=body,
                before=None,
                after=DiseaseRowView(
                    phase="active", due_tick=5, symptomatic=True
                ),
            ),
            tick=1,
            sequence=0,
            event_id="d1",
            target=body,
        ),
        _event(
            DiseaseStateChanged(
                body_id=body,
                before=DiseaseRowView(
                    phase="active", due_tick=5, symptomatic=True
                ),
                after=DiseaseRowView(
                    phase="active", due_tick=6, symptomatic=False
                ),
            ),
            tick=2,
            sequence=0,
            event_id="d2",
            target=body,
        ),
    )
    rows = cast(
        "tuple[EpidemicSymptomRow, ...]",
        _project_research_receipts("epidemic_symptoms", events),
    )
    assert [row.transition for row in rows] == ["onset", "end"]
    assert all(row.location_id is None for row in rows)
    assert all(row.body_id == "body-a" for row in rows)


def test_epidemic_spread_groups_net_states_per_tick() -> None:
    body = EntityId("body-a")
    events = (
        _event(
            DiseaseStateChanged(
                body_id=body,
                before=None,
                after=DiseaseRowView(phase="latent", due_tick=5),
            ),
            tick=1,
            sequence=0,
            event_id="s1",
            target=body,
        ),
        _event(
            DiseaseStateChanged(
                body_id=body,
                before=DiseaseRowView(phase="latent", due_tick=5),
                after=DiseaseRowView(phase="active", due_tick=6, symptomatic=True),
            ),
            tick=1,
            sequence=1,
            event_id="s2",
            target=body,
        ),
    )
    rows = cast(
        "tuple[EpidemicSpreadRow, ...]",
        _project_research_receipts("epidemic_spread", events),
    )
    assert len(rows) == 1
    assert rows[0].new_latent_count == 1
    assert rows[0].activation_count == 1
    assert rows[0].immunity_count == 0


def test_ecology_changes_keep_exact_variants() -> None:
    resource = EntityId("res-water")
    events = (
        _event(
            ResourceNodeDepleted(
                resource_id=resource, resulting_quantity=0.0
            ),
            tick=1,
            sequence=0,
            event_id="e1",
            target=resource,
        ),
        _event(
            ResourceNodeRecovered(
                resource_id=resource, resulting_quantity=2.5
            ),
            tick=2,
            sequence=0,
            event_id="e2",
            target=resource,
        ),
        _event(
            EcologicalResourceChanged(
                resource_id=resource,
                before_damage_tenths=0,
                after_damage_tenths=3,
            ),
            tick=3,
            sequence=0,
            event_id="e3",
            target=resource,
        ),
        _event(
            ResourcePressureRecorded(
                resource_id=resource,
                start_tenths=10,
                post_action_tenths=7,
                healthy_potential_tenths=10,
                effective_potential_tenths=9,
                damage_threshold_tenths=9,
                before_damage_tenths=0,
                after_damage_tenths=1,
                regenerated_tenths=2,
            ),
            tick=4,
            sequence=0,
            event_id="e4",
            target=resource,
        ),
    )
    rows = cast(
        "tuple[EcologyChangeRow, ...]",
        _project_research_receipts("ecology_changes", events),
    )
    assert [row.change_kind for row in rows] == [
        "depleted",
        "recovered",
        "capacity_damage",
        "pressure",
    ]
    assert rows[0].resulting_quantity == 0.0
    assert rows[1].resulting_quantity == 2.5
    assert rows[2].before_damage_tenths == 0
    assert rows[2].after_damage_tenths == 3


def test_ecology_disasters_exclude_epidemic_surge_key_and_counts() -> None:
    location = EntityId("loc-a")
    surge = _event(
        DisasterResolved(
            rule_id="surge-a",
            disaster_kind=DisasterKind.EPIDEMIC_SURGE,
            origin=DisasterOrigin.SCHEDULED,
            target=DisasterLocationTargetView(location_id=location),
            outcome=DisasterOutcome.APPLIED,
            effect=DisasterSurgeEffectRecord(additional_latent_count=3),
        ),
        tick=1,
        sequence=0,
        event_id="surge",
        target=location,
    )
    fire = _event(
        DisasterResolved(
            rule_id="fire-a",
            disaster_kind=DisasterKind.FIRE,
            origin=DisasterOrigin.SCHEDULED,
            target=DisasterLocationTargetView(location_id=location),
            outcome=DisasterOutcome.NO_EFFECT,
            effect=None,
        ),
        tick=2,
        sequence=0,
        event_id="fire",
        target=location,
    )
    rows = cast(
        "tuple[EcologyDisasterRow, ...]",
        _project_research_receipts("ecology_disasters", (surge, fire)),
    )
    assert len(rows) == 1
    assert rows[0].disaster_kind == "fire"
    assert rows[0].outcome == "no_effect"
    assert rows[0].location_id == "loc-a"


def _request(family: str, *, token: str | None = None) -> Request:
    headers = [] if token is None else [
        (b"x-palimpsest-token", token.encode())
    ]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": f"/v1/simulations/{RUN}/observer/research-modes",
            "query_string": f"family={family}&boundary={BOUNDARY}".encode(),
            "headers": headers,
            "app": SimpleNamespace(
                state=SimpleNamespace(observer_v4_admission=None)
            ),
        }
    )


async def test_route_gates_epidemic_on_debug_and_ecology_on_inspection(
    tmp_path: Path,
) -> None:
    token = "d" * 40
    settings = load_settings(
        env_file=False,
        api_debug_enabled=True,
        api_debug_credential=SecretStr(token),
    )
    fake = SimpleNamespace(rows=(), availability="disabled")

    class _Service:
        async def read(self, run_id: str, query: object) -> object:
            return fake

    # The route only dispatches; a stub service keeps this focused on auth.
    with pytest.raises(ApiError) as denied:
        await get_observer_research_modes(
            RUN,
            _request("epidemic_infections"),
            Response(),
            settings,
            _Service(),  # type: ignore[arg-type]
        )
    assert denied.value.code in {"unauthorized", "missing_credential"}
    result = await get_observer_research_modes(
        RUN,
        _request("epidemic_infections", token=token),
        Response(),
        settings,
        _Service(),  # type: ignore[arg-type]
    )
    assert result is fake
    ecological = await get_observer_research_modes(
        RUN,
        _request("ecology_changes"),
        Response(),
        settings,
        _Service(),  # type: ignore[arg-type]
    )
    assert ecological is fake

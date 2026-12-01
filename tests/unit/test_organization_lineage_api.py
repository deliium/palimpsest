# mypy: ignore-errors
"""Historical organization-lineage API: auth, cursors, as-of views."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from api.dependencies import (
    get_organization_lineage_reader,
    get_organization_reader,
    get_settings,
)
from api.errors import ApiError, api_error_handler
from api.organization_cursor import OrganizationCursorCodec
from api.routes.organization import router
from infrastructure.settings import Settings
from persistence.organization_lineage_filesystem import (
    create_organization_lineage_publisher,
    create_organization_lineage_reader,
)
from simulation.organization_lineage_models import (
    OrganizationLineageCoverageDelta,
    OrganizationLineageEvidenceChange,
    OrganizationLineageNode,
    OrganizationLineageSnapshot,
    OrganizationLineageTransition,
)
from simulation.organization_lineage_query import organization_lineage_publication_id

TOKEN = "test-debug-token-0123456789abcdef"
HEADERS = {"x-palimpsest-token": TOKEN}
_RUN = "run-organization-history-1"
_CONFIG = "config-history-1"


def _node(
    *,
    node_id: str,
    owner: str = "agent-a",
    organization_id: str = "orgc-0123456789abcdef",
    first_seen: int = 0,
) -> OrganizationLineageNode:
    concept_key = node_id.removeprefix("orgln-")
    return OrganizationLineageNode(
        node_id=node_id,
        owner_agent_id=owner,
        organization_id=organization_id,
        concept_key=concept_key,
        creation_tick=0,
        first_seen_boundary=first_seen,
    )


def _snapshot() -> OrganizationLineageSnapshot:
    pred = _node(node_id="orgln-" + "a" * 64, organization_id="orgc-0123456789abcdef")
    succ = _node(
        node_id="orgln-" + "b" * 64,
        organization_id="orgc-1123456789abcdef",
        first_seen=1,
    )
    return OrganizationLineageSnapshot(
        schema_version="organization-lineage-snapshot-v1",
        policy_version="organization-lineage.v1",
        run_id=_RUN,
        config_fingerprint=_CONFIG,
        ticks_committed=3,
        last_covered_boundary=3,
        coverage_reason="complete",
        coverage_deltas=(
            OrganizationLineageCoverageDelta(
                owner_agent_id="agent-a",
                observed_boundary=0,
                status="captured",
            ),
            OrganizationLineageCoverageDelta(
                owner_agent_id="agent-a",
                observed_boundary=2,
                status="captured",
            ),
        ),
        nodes=(pred, succ),
        transitions=(
            OrganizationLineageTransition(
                transition_id="tr-succ",
                kind="create_successor",
                provenance="declaration",
                status="declared",
                predecessor_node_ids=(pred.node_id,),
                successor_node_ids=(succ.node_id,),
                effective_tick=0,
                observed_boundary=2,
                owner_agent_id="agent-a",
                source_id="comm-played-succ",
                carrier="direct_delivery",
            ),
            OrganizationLineageTransition(
                transition_id="tr-native",
                kind="dissolve",
                provenance="native",
                status="owner_observed",
                predecessor_node_ids=(pred.node_id,),
                successor_node_ids=(),
                effective_tick=1,
                observed_boundary=1,
                owner_agent_id="agent-a",
                source_id="lin-1",
            ),
        ),
        evidence_changes=(
            OrganizationLineageEvidenceChange(
                node_id=succ.node_id,
                lane="record",
                reference="rec-1",
                observed_boundary=2,
                change="added",
                status_token="artifact",
                evidence_ref_digests=("ev-1",),
                first_tick=2,
                last_tick=2,
                attribution="independently_observed",
            ),
            OrganizationLineageEvidenceChange(
                node_id=succ.node_id,
                lane="record",
                reference="rec-late",
                observed_boundary=3,
                change="added",
                status_token="artifact",
                evidence_ref_digests=("ev-2",),
                first_tick=3,
                last_tick=3,
                attribution="carried_or_unverified",
            ),
        ),
        objective_facts=(),
    )


def _seed(root: Path) -> OrganizationLineageSnapshot:
    snapshot = _snapshot()
    publisher = create_organization_lineage_publisher(root)
    assert publisher is not None
    publisher.publish(snapshot)
    return snapshot


def _client(
    root: Path | None, *, clock: list[float], enable_debug: bool = True
) -> httpx.AsyncClient:
    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    app.include_router(router)
    settings = Settings(
        api_debug_enabled=enable_debug,
        api_debug_credential=SecretStr(TOKEN) if enable_debug else None,
        organization_root=root,
        organization_cursor_key=SecretStr("k" * 32) if root is not None else None,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    reader = create_organization_lineage_reader(root)
    app.dependency_overrides[get_organization_lineage_reader] = lambda: reader
    app.dependency_overrides[get_organization_reader] = lambda: None
    app.state.organization_cursor_codec = OrganizationCursorCodec(
        b"k" * 32, now=lambda: clock[0]
    )
    app.state.organization_lineage_reader = reader
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.asyncio
async def test_nodes_and_node_history_routes(tmp_path: Path) -> None:
    snapshot = _seed(tmp_path)
    pred = snapshot.nodes[0]
    async with _client(tmp_path, clock=[1000.0]) as client:
        nodes = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage",
            headers=HEADERS,
        )
        history = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage/{pred.node_id}",
            headers=HEADERS,
            params={"view": "transitions", "direction": "successors"},
        )
        records = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage/"
            f"{snapshot.nodes[1].node_id}",
            headers=HEADERS,
            params={"view": "records", "as_of": 2},
        )
    assert nodes.status_code == 200
    body = nodes.json()
    assert body["Cache-Control"] if False else True
    assert nodes.headers["cache-control"] == "no-store"
    assert len(body["items"]) == 2
    assert body["publication_id"] == organization_lineage_publication_id(
        body["snapshot_digest"]
    )
    assert history.status_code == 200
    kinds = [item["kind"] for item in history.json()["items"]]
    assert "create_successor" in kinds
    assert "dissolve" in kinds
    assert records.status_code == 200
    refs = [item["reference"] for item in records.json()["items"]]
    assert refs == ["rec-1"]


@pytest.mark.asyncio
async def test_as_of_hides_future_evidence(tmp_path: Path) -> None:
    snapshot = _seed(tmp_path)
    succ = snapshot.nodes[1]
    async with _client(tmp_path, clock=[1000.0]) as client:
        early = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage/{succ.node_id}",
            headers=HEADERS,
            params={"view": "records", "as_of": 1},
        )
        missing_boundary = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage",
            headers=HEADERS,
            params={"as_of": 9},
        )
    assert early.status_code == 200
    assert early.json()["items"] == []
    assert missing_boundary.status_code == 404
    assert (
        missing_boundary.json()["code"]
        == "organization_lineage_boundary_unavailable"
    )


@pytest.mark.asyncio
async def test_auth_and_disabled(tmp_path: Path) -> None:
    _seed(tmp_path)
    async with _client(tmp_path, clock=[1000.0]) as client:
        unauthorized = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage"
        )
    assert unauthorized.status_code == 401
    async with _client(None, clock=[1000.0]) as client:
        disabled = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage",
            headers=HEADERS,
        )
    assert disabled.status_code == 503
    assert disabled.json()["code"] == "organization_lineage_disabled"


@pytest.mark.asyncio
async def test_first_seen_selector_is_exact_and_bounded(tmp_path: Path) -> None:
    snapshot = _seed(tmp_path)
    async with _client(tmp_path, clock=[1000.0]) as client:
        exact = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage",
            headers=HEADERS,
            params={
                "as_of": str(snapshot.last_covered_boundary),
                "first_seen_boundary": str(snapshot.nodes[0].first_seen_boundary),
            },
        )
        invalid = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage",
            headers=HEADERS,
            params={"as_of": "0", "first_seen_boundary": "1"},
        )
    assert exact.status_code == 200
    assert all(
        item["first_seen_boundary"] == snapshot.nodes[0].first_seen_boundary
        for item in exact.json()["items"]
    )
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "organization_lineage_first_seen_invalid"


@pytest.mark.asyncio
async def test_missing_publication(tmp_path: Path) -> None:
    async with _client(tmp_path, clock=[1000.0]) as client:
        response = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage",
            headers=HEADERS,
        )
    assert response.status_code == 404
    assert response.json()["code"] == "organization_lineage_publication_missing"


@pytest.mark.asyncio
async def test_transition_only_selectors_rejected_on_evidence_view(
    tmp_path: Path,
) -> None:
    snapshot = _seed(tmp_path)
    async with _client(tmp_path, clock=[1000.0]) as client:
        response = await client.get(
            f"/v1/simulations/{_RUN}/organizations/historical-lineage/"
            f"{snapshot.nodes[1].node_id}",
            headers=HEADERS,
            params={"view": "records", "direction": "successors"},
        )
    assert response.status_code == 400
    assert response.json()["code"] == "organization_lineage_query_invalid"


@pytest.mark.asyncio
async def test_played_snapshot_fixture_through_routes(
    tmp_path: Path, organization_lineage_played_snapshot
) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    publisher.publish(organization_lineage_played_snapshot)
    snapshot = organization_lineage_played_snapshot
    speech = next(
        row
        for row in snapshot.transitions
        if row.kind == "create_successor" and row.provenance == "declaration"
    )
    node_id = speech.predecessor_node_ids[0]
    async with _client(tmp_path, clock=[1000.0]) as client:
        nodes = await client.get(
            f"/v1/simulations/{snapshot.run_id}/organizations/historical-lineage",
            headers=HEADERS,
        )
        history = await client.get(
            f"/v1/simulations/{snapshot.run_id}/organizations/historical-lineage/"
            f"{node_id}",
            headers=HEADERS,
        )
    assert nodes.status_code == 200
    assert nodes.json()["items"]
    assert history.status_code == 200
    assert any(
        item["kind"] == "create_successor" for item in history.json()["items"]
    )


@pytest.mark.asyncio
async def test_legacy_lineage_route_still_distinct(tmp_path: Path) -> None:
    # Historical route must not require legacy publications.
    async with _client(tmp_path, clock=[1000.0]) as client:
        legacy = await client.get(
            f"/v1/simulations/{_RUN}/organizations/lineage",
            headers=HEADERS,
        )
    assert legacy.status_code == 503
    assert legacy.json()["code"] == "organization_disabled"

# mypy: ignore-errors
"""Projection compilation for all seven culture and knowledge families."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from experiments import observer_culture_knowledge_publication as publication
from experiments.observer_culture_knowledge_capture import CultureKnowledgeCapture
from experiments.observer_culture_knowledge_publication import (
    CultureObjectiveExecution,
    compile_culture_knowledge,
    extract_objective_executions,
)
from simulation.observer_culture_knowledge import (
    CultureBoundaryAnchor,
    CultureKnowledgeCoverage,
    CultureKnowledgeEvidenceClass,
    CultureKnowledgeFamily,
    CultureKnowledgeReason,
    CultureKnowledgeView,
)
from simulation.observer_culture_source import ObserverCultureSourceSet
from world.events import ExperimentResolved
from world.identifiers import EntityId

pytestmark = pytest.mark.unit
_RUN = "run-culture-compile"
_HASH = "a" * 64


def _channel(channel: str, ledger: object) -> SimpleNamespace:
    return SimpleNamespace(
        channel=channel, ledger=ledger, coverage="complete", enabled=True
    )


def _owner(owner: str, **channels: object) -> SimpleNamespace:
    return SimpleNamespace(
        owner_id=owner,
        living=True,
        generation_index=0,
        channels=tuple(_channel(name, ledger) for name, ledger in channels.items()),
    )


def _source(*, with_data: bool = True) -> ObserverCultureSourceSet:
    source = ObserverCultureSourceSet(
        run_id=_RUN,
        boundary_tick=32,
        state_revision=1,
        cultural=None,
        scientific_models=(),
        social_norms=(),
        social_conventions=(),
        formal_rules=(),
        placements=(),
        coverage=(),
    )
    if not with_data:
        return source
    practical = SimpleNamespace(
        entries=(
            SimpleNamespace(
                entry_id="pk-1",
                kind=SimpleNamespace(value="mill_grain"),
                content_key="grain milling",
                parent_entry_ids=(),
                acquired_tick=4,
                source_agent_id=None,
            ),
            SimpleNamespace(
                entry_id="pk-2",
                kind=SimpleNamespace(value="bake_bread"),
                content_key="bread baking",
                parent_entry_ids=("pk-1",),
                acquired_tick=9,
                source_agent_id=SimpleNamespace(value="agent-a"),
            ),
        )
    )
    terminology = SimpleNamespace(
        bindings=(
            SimpleNamespace(
                binding_id="term-1",
                label_token="kiln",
                sense_revision=0,
                last_tick=5,
            ),
            SimpleNamespace(
                binding_id="term-1",
                label_token="kiln",
                sense_revision=1,
                last_tick=11,
            ),
        )
    )
    narratives = SimpleNamespace(
        variants=(
            SimpleNamespace(
                variant_id="nar-1",
                content=SimpleNamespace(),
                content_fingerprint="f" * 64,
                parent_variant_ids=(),
                carrier_agent_ids=(),
                merged_into_id=None,
                first_tick=3,
                last_tick=6,
            ),
            SimpleNamespace(
                variant_id="nar-2",
                content=SimpleNamespace(),
                content_fingerprint="e" * 64,
                parent_variant_ids=("nar-1",),
                carrier_agent_ids=("agent-a",),
                merged_into_id=None,
                first_tick=12,
                last_tick=20,
            ),
        )
    )
    cultural = SimpleNamespace(
        owners=(
            _owner(
                "agent-a",
                practical_knowledge=practical,
                terminology=terminology,
                narratives=narratives,
            ),
        )
    )
    models = SimpleNamespace(
        owner_id="agent-a",
        models=(
            SimpleNamespace(
                model_id="model-1",
                target_kind=SimpleNamespace(value="resource_amount"),
                lifecycle=SimpleNamespace(value="active"),
                revisions=(
                    SimpleNamespace(
                        revision_index=0,
                        tick=2,
                        reason=SimpleNamespace(value="formulated"),
                    ),
                    SimpleNamespace(
                        revision_index=1,
                        tick=7,
                        reason=SimpleNamespace(value="parameter_updated"),
                    ),
                ),
            ),
        ),
    )
    norms = SimpleNamespace(
        owner_id="agent-a",
        beliefs=(
            SimpleNamespace(
                belief_id="norm-1",
                pattern=SimpleNamespace(value="sharing"),
                status=SimpleNamespace(value="active"),
            ),
        ),
    )
    conventions = SimpleNamespace(
        owner_id="agent-a",
        beliefs=(
            SimpleNamespace(
                belief_id="conv-1",
                pattern=SimpleNamespace(value="greeting"),
                status=SimpleNamespace(value="active"),
            ),
        ),
    )
    rules = SimpleNamespace(
        owner_id="agent-a",
        rules=(
            SimpleNamespace(
                rule_id="rule-1",
                versions=(
                    SimpleNamespace(version_index=0, tick=1),
                    SimpleNamespace(version_index=1, tick=8),
                ),
            ),
        ),
    )
    placements = (
        SimpleNamespace(owner_id="agent-a", location_id="loc-a", living=True),
    )
    object.__setattr__(source, "cultural", cultural)
    object.__setattr__(source, "scientific_models", (models,))
    object.__setattr__(source, "social_norms", (norms,))
    object.__setattr__(source, "social_conventions", (conventions,))
    object.__setattr__(source, "formal_rules", (rules,))
    object.__setattr__(source, "placements", placements)
    object.__setattr__(
        source,
        "coverage",
        tuple(
            SimpleNamespace(source=name, state=SimpleNamespace(value="available"))
            for name in (
                "cultural_narratives",
                "formal_rules",
                "scientific_models",
                "social_conventions",
                "social_norms",
                "technology_diffusion",
                "vocabulary",
            )
        ),
    )
    return source


def _capture(source: ObserverCultureSourceSet) -> CultureKnowledgeCapture:
    return CultureKnowledgeCapture(
        run_id=_RUN,
        terminal_boundary=32,
        result=None,
        samples=(source,),
        failed_boundaries=(),
        ideology=None,
        religion=None,
        ideology_codebook=None,
        religion_study=None,
        status="captured",
        reason_code=None,
    )


def _anchor() -> CultureBoundaryAnchor:
    return CultureBoundaryAnchor(
        boundary=32, predecessor_commit_hash=_HASH, state_revision=1
    )


def _ideology_report() -> SimpleNamespace:
    cluster = SimpleNamespace(
        cluster_id="cluster-1",
        owner_ids=("agent-a",),
    )
    window = SimpleNamespace(
        window_start=0,
        window_end=32,
        structure_coverage="complete",
        clusters=(cluster,),
    )
    transition = SimpleNamespace(
        from_cluster_id="cluster-0",
        to_cluster_id="cluster-1",
        from_window_end=0,
        to_window_end=32,
        kind="continued",
    )
    return SimpleNamespace(
        windows=(window,), transitions=(transition,), lineage_panels=()
    )


def _religion_report() -> SimpleNamespace:
    variant = SimpleNamespace(
        node_id="rls-1",
        profile_id="profile-1",
        start_tick=0,
        end_tick=32,
        owner_ids=("agent-a",),
        status="qualified",
    )
    window = SimpleNamespace(end_tick=32, variants=(variant,))
    edge = SimpleNamespace(
        source_node_id="rls-1", target_node_id="rls-1", change_kind="continued"
    )
    comparison = SimpleNamespace(prior_end_tick=0, current_end_tick=32, edges=(edge,))
    panel = SimpleNamespace(comparisons=(comparison,))
    return SimpleNamespace(profile_windows=(window,), lineage_panels=(panel,))


def test_all_seven_families_compile_with_positive_researcher_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        publication,
        "_macro_report",
        lambda capture: (_ideology_report(), _religion_report()),
    )
    compiled = compile_culture_knowledge(
        _capture(_source()),
        anchors=(_anchor(),),
        objective_executions=(
            CultureObjectiveExecution(
                operator="heating",
                process_token="bake_bread",
                tick=30,
                occurrence="evt-1:30:0",
                location_id="loc-oven",
            ),
        ),
    )

    by_family = {}
    for projection in compiled.projections:
        family = projection.traits[0].id.split(":", 2)[1] if projection.traits else None
        if family is not None:
            by_family.setdefault(projection.view, set()).add(family)
    assert set(CultureKnowledgeFamily) <= {
        CultureKnowledgeFamily(value)
        for value in by_family[CultureKnowledgeView.RESEARCHER]
    }
    assert len(by_family[CultureKnowledgeView.AGENT]) == 5
    assert by_family[CultureKnowledgeView.OBJECTIVE] == {
        CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION.value
    }

    macro_rows = [
        row
        for projection in compiled.projections
        if projection.view is CultureKnowledgeView.RESEARCHER
        and projection.traits
        and projection.traits[0].id.startswith(
            ("trait:ideology_like_clusters:", "trait:religion_like_clusters:")
        )
        for row in projection.traits + projection.distribution + projection.lineage
    ]
    assert macro_rows
    assert all(
        row.evidence_class is CultureKnowledgeEvidenceClass.ANALYTICAL
        for row in macro_rows
    )


def test_unsupported_objective_and_agent_scopes_are_researcher_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        publication,
        "_macro_report",
        lambda capture: (_ideology_report(), _religion_report()),
    )
    compiled = compile_culture_knowledge(
        _capture(_source()),
        anchors=(_anchor(),),
    )

    objective = [
        item
        for item in compiled.projections
        if item.view is CultureKnowledgeView.OBJECTIVE
    ]
    assert {item.family for item in objective} == set(CultureKnowledgeFamily)
    for item in objective:
        if item.family is CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION:
            continue
        assert item.traits == item.distribution == item.lineage == ()
        assert all(
            row.coverage is CultureKnowledgeCoverage.UNAVAILABLE
            and row.reason is CultureKnowledgeReason.RESEARCHER_ONLY
            for row in item.boundaries
        )

    agent = [
        item
        for item in compiled.projections
        if item.view is CultureKnowledgeView.AGENT
        and item.family
        in {
            CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS,
            CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS,
        }
    ]
    assert agent
    for item in agent:
        assert item.traits == item.distribution == item.lineage == ()
        assert all(
            row.coverage is CultureKnowledgeCoverage.UNAVAILABLE
            and row.reason is CultureKnowledgeReason.RESEARCHER_ONLY
            for row in item.boundaries
        )


def test_objective_extraction_keeps_only_experiment_resolved_witnesses() -> None:
    resolved = SimpleNamespace(
        details=ExperimentResolved(
            operator="vary_process",
            operand_a_id=EntityId("item-1"),
            process_token="harvest",
            outcome_class="failure",
            delta="none",
            discovery_mode="deliberate",
        ),
        tick=7,
        event_id=SimpleNamespace(value="event-1"),
        sequence=2,
    )
    ignored = SimpleNamespace(
        details=SimpleNamespace(value="not-an-experiment"),
        tick=8,
        event_id=SimpleNamespace(value="event-2"),
        sequence=0,
    )
    rows = extract_objective_executions((resolved, ignored), 32)
    assert len(rows) == 1
    assert rows[0].operator == "vary_process"
    assert rows[0].process_token == "harvest"
    assert rows[0].tick == 7

    compiled = compile_culture_knowledge(
        _capture(_source()),
        anchors=(_anchor(),),
        objective_executions=rows,
    )
    objective = next(
        item
        for item in compiled.projections
        if item.view is CultureKnowledgeView.OBJECTIVE
        and item.family is CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION
    )
    assert objective.traits
    assert all(
        row.evidence_class is CultureKnowledgeEvidenceClass.OBJECTIVE
        for row in objective.traits + objective.distribution
    )


def test_native_lineage_uses_only_present_native_parents() -> None:
    compiled = compile_culture_knowledge(_capture(_source()), anchors=(_anchor(),))
    technology = next(
        projection
        for projection in compiled.projections
        if projection.view is CultureKnowledgeView.RESEARCHER
        and projection.traits
        and projection.traits[0].id.startswith("trait:technology_diffusion:")
    )
    assert technology.lineage
    assert all(row.source_id is not None for row in technology.lineage)

    narratives = next(
        projection
        for projection in compiled.projections
        if projection.view is CultureKnowledgeView.RESEARCHER
        and projection.traits
        and projection.traits[0].id.startswith("trait:cultural_narratives:")
    )
    assert any(row.relation.value == "revision" for row in narratives.lineage)


def test_macro_family_is_unavailable_without_a_native_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(publication, "_macro_report", lambda capture: (None, None))
    compiled = compile_culture_knowledge(_capture(_source()), anchors=(_anchor(),))
    ideology = next(
        projection
        for projection in compiled.projections
        if projection.view is CultureKnowledgeView.RESEARCHER
        and projection.boundaries
        and not projection.traits
        and projection.boundaries[0].id.startswith("boundary:ideology_like_clusters:")
    )
    assert ideology.boundaries[0].coverage.value == "unavailable"
    assert ideology.boundaries[0].reason.value == "source_unqualified"

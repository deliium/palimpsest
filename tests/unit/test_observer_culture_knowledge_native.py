# mypy: ignore-errors
"""Native 32-tick macro qualification for culture-and-knowledge compilation."""

from __future__ import annotations

import pytest

from agents.models import AgentId
from experiments.observer_culture_knowledge_capture import (
    CultureKnowledgeCaptureOptions,
    run_with_culture_knowledge_capture,
)
from experiments.observer_culture_knowledge_publication import (
    compile_culture_knowledge,
)
from simulation.models import RunId
from simulation.observer_culture_knowledge import (
    CultureBoundaryAnchor,
    CultureKnowledgeFamily,
    CultureKnowledgeView,
)
from simulation.runner import SimulationRunner
from tests.unit.test_ideology_like_systems_runner import (
    _seed_uptake_state,
    _service_factories,
    _tell,
    _TellOnce,
    _uptake_codebook,
    _uptake_config,
)

pytestmark = pytest.mark.unit


def _anchor(boundary: int, revision: int) -> CultureBoundaryAnchor:
    return CultureBoundaryAnchor(
        boundary=boundary, predecessor_commit_hash="a" * 64, state_revision=revision
    )


def _has_family(compiled, family: CultureKnowledgeFamily) -> bool:
    return any(
        projection.view is CultureKnowledgeView.RESEARCHER
        and projection.traits
        and projection.traits[0].id.startswith(f"trait:{family.value}:")
        for projection in compiled.projections
    )


@pytest.mark.asyncio
async def test_native_ideology_window_compiles_analytical_rows() -> None:
    factories, beliefs, _ = _service_factories()
    runner = await SimulationRunner.from_config(
        _uptake_config(max_ticks=32),
        run_id=RunId("run-culture-native-ideology"),
        factories=factories,
    )
    await _seed_uptake_state(beliefs)
    runner.set_intervention_arbiter(
        _TellOnce(sender=AgentId("agent-1"), command=_tell())
    )
    async with runner:
        captured = await run_with_culture_knowledge_capture(
            runner, CultureKnowledgeCaptureOptions(codebook=_uptake_codebook())
        )

    assert captured.capture is not None
    sample = captured.capture.samples[-1]
    compiled = compile_culture_knowledge(
        captured.capture,
        anchors=(_anchor(sample.boundary_tick, sample.state_revision),),
    )
    assert _has_family(compiled, CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS)
    projection = next(
        item
        for item in compiled.projections
        if item.view is CultureKnowledgeView.RESEARCHER
        and item.traits
        and item.traits[0].id.startswith("trait:ideology_like_clusters:")
    )
    assert all(
        row.evidence_class.value == "ANALYTICAL"
        for row in projection.traits + projection.distribution + projection.lineage
    )


@pytest.mark.asyncio
async def test_native_cultural_modes_compile_narratives_vocabulary_and_norms() -> None:
    from dataclasses import replace

    from simulation.runner_models import (
        CulturalNarrativeMode,
        SemanticNamingMode,
        SocialConventionMode,
        SocialNormMode,
    )
    from tests.unit.test_observer_culture_knowledge_capture import _runner_config

    base = _runner_config(max_ticks=64)
    config = replace(
        base,
        agents=tuple(
            replace(
                agent,
                cognition=replace(
                    agent.cognition,
                    semantic_naming_mode=SemanticNamingMode.DETERMINISTIC,
                    cultural_narrative_mode=CulturalNarrativeMode.DETERMINISTIC,
                    social_norm_mode=SocialNormMode.DETERMINISTIC,
                    social_convention_mode=SocialConventionMode.DETERMINISTIC,
                ),
            )
            for agent in base.agents
        ),
    )
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-culture-native-modes")
    )
    async with runner:
        captured = await run_with_culture_knowledge_capture(
            runner, CultureKnowledgeCaptureOptions()
        )
    assert captured.capture is not None
    anchors = tuple(
        _anchor(sample.boundary_tick, sample.state_revision)
        for sample in captured.capture.samples
    )
    compiled = compile_culture_knowledge(captured.capture, anchors=anchors)
    for family in (
        CultureKnowledgeFamily.CULTURAL_NARRATIVES,
        CultureKnowledgeFamily.VOCABULARY,
        CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
    ):
        assert _has_family(compiled, family)


@pytest.mark.asyncio
async def test_native_practical_knowledge_compiles_technology_rows() -> None:
    from agents.cognition.practical_knowledge import (
        PracticalKnowledgeKind,
        empty_practical_knowledge_ledger,
        mint_experiment_practical_knowledge,
    )
    from experiments.observer_culture_knowledge_capture import (
        CultureKnowledgeCapture,
    )
    from simulation.cultural_evidence import (
        CULTURAL_EVIDENCE_BASIS_CARRIED_LEDGER,
        CULTURAL_EVIDENCE_BASIS_CHANNEL_OFF,
        CULTURAL_EVIDENCE_CHANNEL_CULTURAL_FEATURES,
        CULTURAL_EVIDENCE_CHANNEL_NARRATIVES,
        CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
        CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY,
        CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
        CULTURAL_EVIDENCE_COVERAGE_DISABLED,
        CulturalBoundaryExport,
        CulturalChannelExport,
        CulturalOwnerExport,
    )
    from simulation.observer_culture_source import build_observer_culture_source

    owner = AgentId("agent-a")
    ledger, entry_id = mint_experiment_practical_knowledge(
        empty_practical_knowledge_ledger(owner),
        enabled_kinds=("foraging_method",),
        tick=4,
        kind=PracticalKnowledgeKind.FORAGING_METHOD,
        technique_token="dig",
        evidence_refs=("evt-1",),
        fingerprint=("f" * 64,),
    )
    assert entry_id is not None
    disabled = tuple(
        CulturalChannelExport(
            channel=channel,
            enabled=False,
            coverage=CULTURAL_EVIDENCE_COVERAGE_DISABLED,
            basis=CULTURAL_EVIDENCE_BASIS_CHANNEL_OFF,
        )
        for channel in (
            CULTURAL_EVIDENCE_CHANNEL_CULTURAL_FEATURES,
            CULTURAL_EVIDENCE_CHANNEL_NARRATIVES,
            CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY,
        )
    )
    practical = CulturalChannelExport(
        channel=CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
        enabled=True,
        coverage=CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
        basis=CULTURAL_EVIDENCE_BASIS_CARRIED_LEDGER,
        ledger=ledger,
    )
    cultural = CulturalBoundaryExport(
        run_id="run-culture-native-technology",
        boundary_tick=32,
        owners=(
            CulturalOwnerExport(
                owner_id=owner,
                generation_index=0,
                living=True,
                channels=(*disabled, practical),
            ),
        ),
    )
    source = build_observer_culture_source(
        run_id=cultural.run_id,
        boundary_tick=32,
        state_revision=1,
        cultural=cultural,
    )
    capture = CultureKnowledgeCapture(
        run_id=cultural.run_id,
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
    compiled = compile_culture_knowledge(capture, anchors=(_anchor(32, 1),))
    assert _has_family(compiled, CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION)


@pytest.mark.asyncio
async def test_native_scientific_model_ledger_compiles_model_rows() -> None:
    from agents.cognition.scientific_models import (
        ModelHypothesis,
        ModelHypothesisRevision,
        ModelLifecycle,
        ModelPredictorVariant,
        ModelRevision,
        ModelRevisionReason,
        ModelSourceKind,
        ModelTargetKind,
        PredictiveModel,
        ScientificModelLedger,
    )
    from experiments.observer_culture_knowledge_capture import (
        CultureKnowledgeCapture,
    )
    from simulation.observer_culture_source import build_observer_culture_source

    owner = AgentId("agent-a")
    hypothesis_revision = ModelHypothesisRevision(
        revision_index=0,
        tick=1,
        reason=ModelRevisionReason.FORMULATED,
        conditions=(),
        predicted_class="increase",
    )
    hypothesis = ModelHypothesis(
        owner_id=owner,
        hypothesis_id="hyp-1",
        target_kind=ModelTargetKind.RESOURCE_REGENERATION,
        target_ref="water",
        unit_token="unit",
        horizon_ticks=2,
        source_kind=ModelSourceKind.OBSERVED_REGULARITY,
        revisions=(hypothesis_revision,),
        created_tick=1,
        sequence=1,
    )
    revision = ModelRevision(
        revision_index=0,
        tick=1,
        reason=ModelRevisionReason.FORMULATED,
        source_revision_ref="rev-1",
        parameter_digest="a" * 64,
        conditions=(),
        predicted_class=None,
    )
    model = PredictiveModel(
        owner_id=owner,
        model_id="model-1",
        hypothesis_id="hyp-1",
        target_kind=ModelTargetKind.RESOURCE_REGENERATION,
        target_ref="water",
        unit_token="unit",
        horizon_ticks=2,
        predictor_variant=ModelPredictorVariant.HYPOTHESIS_BASELINE_V1,
        source_revision_ref="rev-1",
        parameter_digest="a" * 64,
        lifecycle=ModelLifecycle.ACTIVE,
        revisions=(revision,),
        created_tick=1,
        sequence=1,
    )
    ledger = ScientificModelLedger(
        owner_id=owner, hypotheses=(hypothesis,), models=(model,)
    )
    source = build_observer_culture_source(
        run_id="run-culture-native-model",
        boundary_tick=32,
        state_revision=1,
        cultural=None,
        scientific_models=(ledger,),
    )
    capture = CultureKnowledgeCapture(
        run_id=source.run_id,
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
    compiled = compile_culture_knowledge(capture, anchors=(_anchor(32, 1),))
    assert _has_family(compiled, CultureKnowledgeFamily.SCIENTIFIC_MODELS)


def test_native_religion_report_maps_qualified_variant_to_analytical_rows() -> None:
    from analysis.religion_like_systems import build_religion_like_systems_report
    from experiments.observer_culture_knowledge_publication import (
        _add_boundary,
        _Builder,
        _macro_religion_rows,
    )
    from simulation.observer_culture_knowledge import (
        CultureKnowledgeCoverage,
        CultureKnowledgeEvidenceClass,
    )
    from simulation.observer_culture_source import (
        ObserverCulturePlacement,
        ObserverCultureSourceSet,
    )
    from tests.unit.test_religion_like_systems import (
        PROFILE_A,
        _row,
        _series,
        _study_with,
    )

    study = _study_with(PROFILE_A)
    rows = tuple(
        row
        for owner in ("alice", "bob")
        for row in (
            _row(owner, "myths", "myth", f"{owner}-myth"),
            _row(
                owner,
                "rituals",
                "rite",
                f"{owner}-rite",
                witnesses=((1, "obs-1"), (2, "obs-2")),
            ),
            _row(owner, "norms", "norm", f"{owner}-norm"),
        )
    )
    report = build_religion_like_systems_report(
        _series(
            owners=("alice", "bob"),
            rows_by_tick={32: rows},
            lanes=("myths", "rituals", "norms"),
            final_tick=32,
            study=study,
        ),
        study=study,
    )
    assert any(
        variant.status == "qualified"
        for window in report.profile_windows
        for variant in window.variants
    )
    source = ObserverCultureSourceSet(
        run_id="run-culture-native-religion-report",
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
    object.__setattr__(
        source,
        "placements",
        (
            ObserverCulturePlacement("alice", "loc-a", True),
            ObserverCulturePlacement("bob", "loc-a", True),
        ),
    )
    builder = _Builder(
        view=CultureKnowledgeView.RESEARCHER,
        owner_id=None,
        family=CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS,
        run_id=source.run_id,
    )
    _add_boundary(
        builder,
        boundary=32,
        coverage=CultureKnowledgeCoverage.COMPLETE,
        reason=None,
        evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
    )
    _macro_religion_rows(builder, report, source)
    assert builder.traits
    assert all(
        row.evidence_class is CultureKnowledgeEvidenceClass.ANALYTICAL
        for row in builder.traits.values()
    )

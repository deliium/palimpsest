"""Compile private capture sources into scoped culture and knowledge rows.

Only this trusted experiment composer may read retained owner ledgers and
detached macro reports. It emits neutral, canonical projection rows for the
observer; no row carries raw speech, claims, memories, checkpoints, referents,
study selectors, or world coordinates.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Final

from experiments.observer_culture_knowledge_capture import CultureKnowledgeCapture
from simulation.cultural_evidence import (
    CULTURAL_EVIDENCE_CHANNEL_NARRATIVES,
    CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
    CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY,
    CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
    CULTURAL_EVIDENCE_COVERAGE_DISABLED,
)
from simulation.observer_culture_knowledge import (
    CULTURE_KNOWLEDGE_MAX_OWNERS,
    CULTURE_KNOWLEDGE_MAX_SAMPLES,
    CULTURE_KNOWLEDGE_SAMPLE_INTERVAL,
    CultureBoundaryAnchor,
    CultureBoundaryRow,
    CultureDescriptor,
    CultureDistributionRow,
    CultureKnowledgeAnchorKind,
    CultureKnowledgeAxis,
    CultureKnowledgeCoverage,
    CultureKnowledgeDistributionRelation,
    CultureKnowledgeError,
    CultureKnowledgeEvidenceClass,
    CultureKnowledgeFamily,
    CultureKnowledgeLineageRelation,
    CultureKnowledgeProjection,
    CultureKnowledgeReason,
    CultureKnowledgeView,
    CultureLineageRow,
    CultureTechnologyDescriptor,
    CultureTraitRow,
    CultureVocabularyDescriptor,
    ScientificModelDescriptor,
    culture_boundary_id,
    culture_distribution_id,
    culture_lineage_id,
    culture_trait_id,
)
from simulation.observer_culture_source import (
    ObserverCultureCoverageState,
    ObserverCulturePlacement,
    ObserverCultureSourceSet,
)
from world.events import ExperimentResolved

__all__ = [
    "CultureKnowledgeCompilation",
    "CultureObjectiveExecution",
    "compile_culture_knowledge",
    "extract_objective_executions",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.observer_culture_knowledge_publication"
)

_FAMILY_CHANNEL: Final[dict[CultureKnowledgeFamily, str]] = {
    CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION: (
        CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE
    ),
    CultureKnowledgeFamily.CULTURAL_NARRATIVES: (CULTURAL_EVIDENCE_CHANNEL_NARRATIVES),
    CultureKnowledgeFamily.VOCABULARY: CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY,
}
_NATIVE_AGENT_FAMILIES: Final[tuple[CultureKnowledgeFamily, ...]] = (
    CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION,
    CultureKnowledgeFamily.SCIENTIFIC_MODELS,
    CultureKnowledgeFamily.CULTURAL_NARRATIVES,
    CultureKnowledgeFamily.VOCABULARY,
    CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
)
_RESEARCHER_FAMILIES: Final[tuple[CultureKnowledgeFamily, ...]] = (
    CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION,
    CultureKnowledgeFamily.SCIENTIFIC_MODELS,
    CultureKnowledgeFamily.CULTURAL_NARRATIVES,
    CultureKnowledgeFamily.VOCABULARY,
    CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS,
    CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS,
    CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
)


def _scope_supported(
    view: CultureKnowledgeView, family: CultureKnowledgeFamily
) -> bool:
    """Return whether a family can carry rows in one view."""

    if view is CultureKnowledgeView.OBJECTIVE:
        return family is CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION
    if view is CultureKnowledgeView.AGENT:
        return family in _NATIVE_AGENT_FAMILIES
    return True


@dataclass(frozen=True, slots=True)
class CultureObjectiveExecution:
    """Neutral objective execution receipt admitted from a verified prefix."""

    operator: str
    process_token: str
    tick: int
    occurrence: str
    location_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("operator", "process_token", "occurrence"):
            value = getattr(self, name)
            if type(value) is not str or not value:
                raise CultureKnowledgeError()
        if type(self.tick) is not int or self.tick < 0:
            raise CultureKnowledgeError()
        if self.location_id is not None and (
            type(self.location_id) is not str or not self.location_id
        ):
            raise CultureKnowledgeError()


@dataclass(frozen=True, slots=True)
class CultureKnowledgeCompilation:
    run_id: str
    terminal_boundary: int
    projections: tuple[CultureKnowledgeProjection, ...]


def _enum_value(value: object, default: str = "unknown") -> str:
    raw = getattr(value, "value", value)
    return raw if type(raw) is str and raw else default


def _owner_token(owner: object) -> str:
    raw = getattr(owner, "value", owner)
    if type(raw) is not str or not raw:
        raise CultureKnowledgeError()
    return raw


def _label(value: object, fallback: str) -> str:
    text = value if type(value) is str else ""
    if not text or len(text.encode("utf-8")) > 96 or text != text.strip():
        return fallback
    return text


def _short(value: object) -> str:
    text = value if type(value) is str else ""
    return text[:12] if text else "unknown"


def _expected_samples(terminal: int) -> tuple[int, ...]:
    samples = list(range(32, terminal + 1, CULTURE_KNOWLEDGE_SAMPLE_INTERVAL))
    if not samples or samples[-1] != terminal:
        samples.append(terminal)
    return tuple(samples)


def _channel_ledger(owner_export: object, channel: str) -> object | None:
    for item in getattr(owner_export, "channels", ()):
        if getattr(item, "channel", None) == channel:
            return getattr(item, "ledger", None)
    return None


def _channel_coverage(owner_export: object, channel: str) -> str:
    for item in getattr(owner_export, "channels", ()):
        if getattr(item, "channel", None) == channel:
            return _enum_value(getattr(item, "coverage", None), "missing")
    return "missing"


def _owner_export(sample: ObserverCultureSourceSet, owner: str) -> object | None:
    cultural = sample.cultural
    if cultural is None:
        return None
    for item in cultural.owners:
        if _owner_token(getattr(item, "owner_id", None)) == owner:
            return item
    return None


def _placement(
    sample: ObserverCultureSourceSet, owner: str
) -> ObserverCulturePlacement | None:
    for row in sample.placements:
        if row.owner_id == owner:
            return row
    return None


def _source_state(sample: ObserverCultureSourceSet, source: str) -> str:
    for row in sample.coverage:
        if row.source == source:
            return row.state.value
    return ObserverCultureCoverageState.UNAVAILABLE.value


def _coverage(
    sample: ObserverCultureSourceSet | None,
    family: CultureKnowledgeFamily,
    *,
    view: CultureKnowledgeView,
    owner: str | None,
    failed: bool,
) -> tuple[CultureKnowledgeCoverage, CultureKnowledgeReason | None]:
    if failed or sample is None:
        return CultureKnowledgeCoverage.UNAVAILABLE, CultureKnowledgeReason.CAPTURE_GAP
    if view is CultureKnowledgeView.OBJECTIVE:
        return CultureKnowledgeCoverage.COMPLETE, None
    if family in {
        CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS,
        CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS,
    }:
        return (
            CultureKnowledgeCoverage.UNAVAILABLE,
            CultureKnowledgeReason.SOURCE_UNQUALIFIED,
        )
    if family in _FAMILY_CHANNEL:
        channel = _FAMILY_CHANNEL[family]
        if view is CultureKnowledgeView.AGENT:
            assert owner is not None
            export = _owner_export(sample, owner)
            if export is None:
                return (
                    CultureKnowledgeCoverage.UNAVAILABLE,
                    CultureKnowledgeReason.OWNER_UNAVAILABLE,
                )
            coverage = _channel_coverage(export, channel)
        else:
            if sample.cultural is None or not sample.cultural.owners:
                return (
                    CultureKnowledgeCoverage.UNAVAILABLE,
                    CultureKnowledgeReason.OWNER_UNAVAILABLE,
                )
            coverages = {
                _channel_coverage(export, channel) for export in sample.cultural.owners
            }
            if coverages == {CULTURAL_EVIDENCE_COVERAGE_DISABLED}:
                return (
                    CultureKnowledgeCoverage.UNAVAILABLE,
                    CultureKnowledgeReason.CHANNEL_DISABLED,
                )
            if CULTURAL_EVIDENCE_COVERAGE_COMPLETE not in coverages:
                return (
                    CultureKnowledgeCoverage.PARTIAL,
                    CultureKnowledgeReason.SOURCE_UNQUALIFIED,
                )
            return CultureKnowledgeCoverage.COMPLETE, None
        if coverage == CULTURAL_EVIDENCE_COVERAGE_DISABLED:
            return (
                CultureKnowledgeCoverage.UNAVAILABLE,
                CultureKnowledgeReason.CHANNEL_DISABLED,
            )
        if coverage != CULTURAL_EVIDENCE_COVERAGE_COMPLETE:
            return (
                CultureKnowledgeCoverage.PARTIAL,
                CultureKnowledgeReason.SOURCE_UNQUALIFIED,
            )
        return CultureKnowledgeCoverage.COMPLETE, None
    if family is CultureKnowledgeFamily.SCIENTIFIC_MODELS:
        state = _source_state(sample, "scientific_models")
        if state == ObserverCultureCoverageState.DISABLED.value:
            return (
                CultureKnowledgeCoverage.UNAVAILABLE,
                CultureKnowledgeReason.CHANNEL_DISABLED,
            )
        if state != ObserverCultureCoverageState.AVAILABLE.value:
            return (
                CultureKnowledgeCoverage.PARTIAL,
                CultureKnowledgeReason.SOURCE_UNQUALIFIED,
            )
        return CultureKnowledgeCoverage.COMPLETE, None
    states = {
        _source_state(sample, "social_norms"),
        _source_state(sample, "social_conventions"),
        _source_state(sample, "formal_rules"),
    }
    if states == {ObserverCultureCoverageState.DISABLED.value}:
        return (
            CultureKnowledgeCoverage.UNAVAILABLE,
            CultureKnowledgeReason.CHANNEL_DISABLED,
        )
    if ObserverCultureCoverageState.AVAILABLE.value not in states:
        return (
            CultureKnowledgeCoverage.PARTIAL,
            CultureKnowledgeReason.SOURCE_UNQUALIFIED,
        )
    return CultureKnowledgeCoverage.COMPLETE, None


@dataclass
class _Builder:
    view: CultureKnowledgeView
    owner_id: str | None
    family: CultureKnowledgeFamily
    run_id: str
    boundary_rows: dict[int, CultureBoundaryRow] = field(default_factory=dict)
    anchors: tuple[CultureBoundaryAnchor, ...] = ()
    traits: dict[str, CultureTraitRow] = field(default_factory=dict)
    distribution: dict[str, CultureDistributionRow] = field(default_factory=dict)
    lineage: dict[str, CultureLineageRow] = field(default_factory=dict)
    keys: dict[tuple[str, str, str], str] = field(default_factory=dict)

    def trait_key(
        self, native_kind: str, native_id: str, native_owner: str | None
    ) -> tuple[str, str, str]:
        return (native_kind, native_id, native_owner or "")

    def add_trait(
        self,
        *,
        native_kind: str,
        native_id: str,
        native_owner: str | None,
        label: str,
        first_boundary: int,
        descriptor: CultureDescriptor | None,
        evidence_class: CultureKnowledgeEvidenceClass,
    ) -> str:
        key = self.trait_key(native_kind, native_id, native_owner)
        existing = self.keys.get(key)
        if existing is not None:
            return existing
        trait_id = culture_trait_id(
            run_id=self.run_id,
            view=self.view,
            owner_id=self.owner_id,
            family=self.family,
            native_kind=native_kind,
            native_id=native_id,
            native_owner=native_owner,
        )
        self.keys[key] = trait_id
        self.traits[trait_id] = CultureTraitRow(
            id=trait_id,
            evidence_class=evidence_class,
            label=label,
            first_boundary=first_boundary,
            descriptor=descriptor,
        )
        return trait_id

    def add_distribution(
        self,
        *,
        trait_id: str,
        axis: CultureKnowledgeAxis,
        anchor_kind: CultureKnowledgeAnchorKind | None,
        anchor_id: str | None,
        count: int,
        eligible: int | None,
        relation: CultureKnowledgeDistributionRelation,
        occurrence: str = "",
        evidence_class: CultureKnowledgeEvidenceClass,
    ) -> None:
        row_id = culture_distribution_id(
            run_id=self.run_id,
            view=self.view,
            owner_id=self.owner_id,
            family=self.family,
            trait_id=trait_id,
            axis=axis,
            anchor_kind=anchor_kind,
            anchor_id=anchor_id,
            relation=relation,
            occurrence=occurrence,
        )
        self.distribution[row_id] = CultureDistributionRow(
            id=row_id,
            evidence_class=evidence_class,
            trait_id=trait_id,
            axis=axis,
            anchor_kind=anchor_kind,
            anchor_id=anchor_id,
            count=count,
            eligible=eligible,
            relation=relation,
        )

    def add_lineage(
        self,
        *,
        trait_id: str,
        source_key: tuple[str, str, str] | None,
        target_key: tuple[str, str, str],
        relation: CultureKnowledgeLineageRelation,
        observed_boundary: int,
        window_start: int | None,
        native_tick: int | None,
        occurrence: str,
        evidence_class: CultureKnowledgeEvidenceClass,
    ) -> None:
        target_id = self.keys.get(target_key)
        if target_id is None:
            return
        observed_row = self.boundary_rows.get(observed_boundary)
        if (
            observed_row is None
            or observed_row.coverage is CultureKnowledgeCoverage.UNAVAILABLE
        ):
            return
        source_id = self.keys.get(source_key) if source_key is not None else None
        if source_id is None and relation not in {
            CultureKnowledgeLineageRelation.ORIGIN,
            CultureKnowledgeLineageRelation.UNKNOWN_SOURCE,
            CultureKnowledgeLineageRelation.REDISCOVERY,
        }:
            return
        source_label = self.traits[source_id].label if source_id else None
        target_label = self.traits[target_id].label
        if native_tick is not None and native_tick >= observed_boundary:
            native_tick = None
        if window_start is not None and window_start >= observed_boundary:
            window_start = None
        row_id = culture_lineage_id(
            run_id=self.run_id,
            view=self.view,
            owner_id=self.owner_id,
            family=self.family,
            trait_id=trait_id,
            source_id=source_id,
            target_id=target_id,
            relation=relation,
            observed_boundary=observed_boundary,
            occurrence=occurrence,
        )
        self.lineage[row_id] = CultureLineageRow(
            id=row_id,
            evidence_class=evidence_class,
            trait_id=trait_id,
            source_id=source_id,
            source_label=source_label,
            target_id=target_id,
            target_label=target_label,
            relation=relation,
            observed_boundary=observed_boundary,
            window_start=window_start,
            native_tick=native_tick,
        )

    def projection(self) -> CultureKnowledgeProjection:
        return CultureKnowledgeProjection(
            family=self.family,
            view=self.view,
            owner_id=self.owner_id,
            anchors=self.anchors,
            boundaries=tuple(
                self.boundary_rows[key] for key in sorted(self.boundary_rows)
            ),
            traits=tuple(
                sorted(
                    self.traits.values(),
                    key=lambda row: (row.first_boundary, row.id),
                )
            ),
            distribution=tuple(
                sorted(
                    self.distribution.values(),
                    key=lambda row: (row.axis.value, row.id),
                )
            ),
            lineage=tuple(
                sorted(
                    self.lineage.values(),
                    key=lambda row: (row.observed_boundary, row.id),
                )
            ),
        )


def _add_boundary(
    builder: _Builder,
    *,
    boundary: int,
    coverage: CultureKnowledgeCoverage,
    reason: CultureKnowledgeReason | None,
    evidence_class: CultureKnowledgeEvidenceClass,
) -> None:
    row_id = culture_boundary_id(
        run_id=builder.run_id,
        view=builder.view,
        owner_id=builder.owner_id,
        family=builder.family,
        boundary=boundary,
    )
    builder.boundary_rows[boundary] = CultureBoundaryRow(
        id=row_id,
        evidence_class=evidence_class,
        boundary=boundary,
        window_start=None,
        coverage=coverage,
        reason=reason,
    )


def _agent_evidence_class(view: CultureKnowledgeView) -> CultureKnowledgeEvidenceClass:
    if view is CultureKnowledgeView.OBJECTIVE:
        return CultureKnowledgeEvidenceClass.OBJECTIVE
    if view is CultureKnowledgeView.AGENT:
        return CultureKnowledgeEvidenceClass.SUBJECTIVE
    return CultureKnowledgeEvidenceClass.SUBJECTIVE


def _analytical_class(view: CultureKnowledgeView) -> CultureKnowledgeEvidenceClass:
    if view is CultureKnowledgeView.AGENT:
        return CultureKnowledgeEvidenceClass.SUBJECTIVE
    return CultureKnowledgeEvidenceClass.ANALYTICAL


def _ingest_technology(
    builder: _Builder, sample: ObserverCultureSourceSet, owner: str
) -> None:
    export = _owner_export(sample, owner)
    if export is None:
        return
    ledger = _channel_ledger(export, CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE)
    entries = tuple(getattr(ledger, "entries", ())) if ledger is not None else ()
    local: dict[str, str] = {}
    for entry in entries:
        entry_id = _enum_value(getattr(entry, "entry_id", None), "")
        if not entry_id:
            continue
        kind = _enum_value(getattr(entry, "kind", None))
        trait_id = builder.add_trait(
            native_kind="practical_entry",
            native_id=entry_id,
            native_owner=owner,
            label=_label(
                getattr(entry, "content_key", None), f"technique {_short(entry_id)}"
            ),
            first_boundary=sample.boundary_tick,
            descriptor=CultureTechnologyDescriptor(process_code=kind),
            evidence_class=_agent_evidence_class(builder.view),
        )
        local[entry_id] = trait_id
        builder.add_distribution(
            trait_id=trait_id,
            axis=CultureKnowledgeAxis.SOCIAL,
            anchor_kind=CultureKnowledgeAnchorKind.AGENT,
            anchor_id=owner,
            count=1,
            eligible=None,
            relation=CultureKnowledgeDistributionRelation.CARRIER,
            evidence_class=_agent_evidence_class(builder.view),
        )
        placement = _placement(sample, owner)
        if (
            builder.view is CultureKnowledgeView.RESEARCHER
            and placement is not None
            and placement.living
            and placement.location_id is not None
        ):
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.GEOGRAPHIC,
                anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
                anchor_id=placement.location_id,
                count=1,
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.PRESENT,
                evidence_class=_analytical_class(builder.view),
            )
        source_agent = _enum_value(getattr(entry, "source_agent_id", None), "")
        if source_agent:
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.SOCIAL,
                anchor_kind=CultureKnowledgeAnchorKind.AGENT,
                anchor_id=source_agent,
                count=1,
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.AUTHOR,
                evidence_class=_agent_evidence_class(builder.view),
            )
    for entry in entries:
        entry_id = _enum_value(getattr(entry, "entry_id", None), "")
        if not entry_id:
            continue
        target_key = builder.trait_key("practical_entry", entry_id, owner)
        for parent in getattr(entry, "parent_entry_ids", ()):
            if type(parent) is not str:
                continue
            builder.add_lineage(
                trait_id=local[entry_id],
                source_key=builder.trait_key("practical_entry", parent, owner),
                target_key=target_key,
                relation=CultureKnowledgeLineageRelation.TRANSMISSION,
                observed_boundary=sample.boundary_tick,
                window_start=None,
                native_tick=getattr(entry, "acquired_tick", None),
                occurrence=f"{entry_id}:{parent}",
                evidence_class=_agent_evidence_class(builder.view),
            )


def _ingest_narratives(
    builder: _Builder, sample: ObserverCultureSourceSet, owner: str
) -> None:
    export = _owner_export(sample, owner)
    if export is None:
        return
    ledger = _channel_ledger(export, CULTURAL_EVIDENCE_CHANNEL_NARRATIVES)
    variants = tuple(getattr(ledger, "variants", ())) if ledger is not None else ()
    for variant in variants:
        variant_id = _enum_value(getattr(variant, "variant_id", None), "")
        if not variant_id:
            continue
        fingerprint = _enum_value(getattr(variant, "content_fingerprint", None), "")
        builder.add_trait(
            native_kind="narrative_variant",
            native_id=variant_id,
            native_owner=owner,
            label=_label(
                getattr(variant, "content", None),
                f"narrative {_short(fingerprint or variant_id)}",
            ),
            first_boundary=sample.boundary_tick,
            descriptor=None,
            evidence_class=_agent_evidence_class(builder.view),
        )
        trait_id = builder.keys[
            builder.trait_key("narrative_variant", variant_id, owner)
        ]
        builder.add_distribution(
            trait_id=trait_id,
            axis=CultureKnowledgeAxis.SOCIAL,
            anchor_kind=CultureKnowledgeAnchorKind.AGENT,
            anchor_id=owner,
            count=1,
            eligible=None,
            relation=CultureKnowledgeDistributionRelation.AUTHOR,
            evidence_class=_agent_evidence_class(builder.view),
        )
        for carrier in getattr(variant, "carrier_agent_ids", ()):
            if type(carrier) is not str:
                continue
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.SOCIAL,
                anchor_kind=CultureKnowledgeAnchorKind.AGENT,
                anchor_id=carrier,
                count=1,
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.CARRIER,
                evidence_class=_agent_evidence_class(builder.view),
            )
    for variant in variants:
        variant_id = _enum_value(getattr(variant, "variant_id", None), "")
        if not variant_id:
            continue
        target_key = builder.trait_key("narrative_variant", variant_id, owner)
        trait_id = builder.keys[target_key]
        parents = tuple(getattr(variant, "parent_variant_ids", ()))
        if parents:
            for parent in parents:
                if type(parent) is not str:
                    continue
                builder.add_lineage(
                    trait_id=trait_id,
                    source_key=builder.trait_key("narrative_variant", parent, owner),
                    target_key=target_key,
                    relation=CultureKnowledgeLineageRelation.REVISION,
                    observed_boundary=sample.boundary_tick,
                    window_start=None,
                    native_tick=getattr(variant, "last_tick", None),
                    occurrence=f"{variant_id}:{parent}",
                    evidence_class=_agent_evidence_class(builder.view),
                )
        else:
            builder.add_lineage(
                trait_id=trait_id,
                source_key=None,
                target_key=target_key,
                relation=CultureKnowledgeLineageRelation.ORIGIN,
                observed_boundary=sample.boundary_tick,
                window_start=None,
                native_tick=getattr(variant, "first_tick", None),
                occurrence=f"{variant_id}:origin",
                evidence_class=_agent_evidence_class(builder.view),
            )
        merged = _enum_value(getattr(variant, "merged_into_id", None), "")
        if merged:
            builder.add_lineage(
                trait_id=trait_id,
                source_key=target_key,
                target_key=builder.trait_key("narrative_variant", merged, owner),
                relation=CultureKnowledgeLineageRelation.MERGE,
                observed_boundary=sample.boundary_tick,
                window_start=None,
                native_tick=getattr(variant, "last_tick", None),
                occurrence=f"{variant_id}:merge:{merged}",
                evidence_class=_agent_evidence_class(builder.view),
            )


def _ingest_vocabulary(
    builder: _Builder, sample: ObserverCultureSourceSet, owner: str
) -> None:
    export = _owner_export(sample, owner)
    if export is None:
        return
    ledger = _channel_ledger(export, CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY)
    bindings = tuple(getattr(ledger, "bindings", ())) if ledger is not None else ()
    previous: dict[str, str] = {}
    for binding in bindings:
        binding_id = _enum_value(getattr(binding, "binding_id", None), "")
        if not binding_id:
            continue
        sense = getattr(binding, "sense_revision", 0)
        native_id = f"{binding_id}:{sense}"
        lexeme = getattr(binding, "label_token", None)
        safe_lexeme = (
            lexeme
            if type(lexeme) is str
            and lexeme
            and not any(character.isspace() for character in lexeme)
            else None
        )
        descriptor = (
            CultureVocabularyDescriptor(lexeme=safe_lexeme)
            if safe_lexeme is not None
            else None
        )
        label = safe_lexeme or f"sense {_short(binding_id)} r{sense}"
        trait_id = builder.add_trait(
            native_kind="terminology_sense",
            native_id=native_id,
            native_owner=owner,
            label=label,
            first_boundary=sample.boundary_tick,
            descriptor=descriptor,
            evidence_class=_agent_evidence_class(builder.view),
        )
        builder.add_distribution(
            trait_id=trait_id,
            axis=CultureKnowledgeAxis.SOCIAL,
            anchor_kind=CultureKnowledgeAnchorKind.AGENT,
            anchor_id=owner,
            count=1,
            eligible=None,
            relation=CultureKnowledgeDistributionRelation.AUTHOR,
            evidence_class=_agent_evidence_class(builder.view),
        )
        prior = previous.get(binding_id)
        if prior is not None:
            builder.add_lineage(
                trait_id=trait_id,
                source_key=builder.trait_key("terminology_sense", prior, owner),
                target_key=builder.trait_key("terminology_sense", native_id, owner),
                relation=CultureKnowledgeLineageRelation.REVISION,
                observed_boundary=sample.boundary_tick,
                window_start=None,
                native_tick=getattr(binding, "last_tick", None),
                occurrence=f"{native_id}:revision",
                evidence_class=_agent_evidence_class(builder.view),
            )
        previous[binding_id] = native_id


def _ingest_scientific_models(
    builder: _Builder, sample: ObserverCultureSourceSet, owner: str
) -> None:
    ledger = next(
        (
            item
            for item in sample.scientific_models
            if _owner_token(getattr(item, "owner_id", None)) == owner
        ),
        None,
    )
    if ledger is None:
        return
    for model in getattr(ledger, "models", ()):
        model_id = _enum_value(getattr(model, "model_id", None), "")
        if not model_id:
            continue
        target_kind = _enum_value(getattr(model, "target_kind", None))
        lifecycle = _enum_value(getattr(model, "lifecycle", None))
        revisions = tuple(getattr(model, "revisions", ())) or (None,)
        for revision in revisions:
            index = getattr(revision, "revision_index", 0) if revision else 0
            native_id = f"{model_id}:{index}"
            trait_id = builder.add_trait(
                native_kind="scientific_model_revision",
                native_id=native_id,
                native_owner=owner,
                label=f"{target_kind} model {_short(model_id)} r{index}",
                first_boundary=sample.boundary_tick,
                descriptor=ScientificModelDescriptor(
                    target_kind=target_kind, lifecycle=lifecycle
                ),
                evidence_class=_agent_evidence_class(builder.view),
            )
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.SOCIAL,
                anchor_kind=CultureKnowledgeAnchorKind.AGENT,
                anchor_id=owner,
                count=1,
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.AUTHOR,
                evidence_class=_agent_evidence_class(builder.view),
            )
            if revision is not None and index > 0:
                builder.add_lineage(
                    trait_id=trait_id,
                    source_key=builder.trait_key(
                        "scientific_model_revision", f"{model_id}:{index - 1}", owner
                    ),
                    target_key=builder.trait_key(
                        "scientific_model_revision", native_id, owner
                    ),
                    relation=CultureKnowledgeLineageRelation.REVISION,
                    observed_boundary=sample.boundary_tick,
                    window_start=None,
                    native_tick=getattr(revision, "tick", None),
                    occurrence=f"{native_id}:revision",
                    evidence_class=_agent_evidence_class(builder.view),
                )


def _ingest_norms(
    builder: _Builder, sample: ObserverCultureSourceSet, owner: str
) -> None:
    for ledger, native_kind, relation in (
        (
            next(
                (
                    item
                    for item in sample.social_norms
                    if _owner_token(getattr(item, "owner_id", None)) == owner
                ),
                None,
            ),
            "social_norm",
            CultureKnowledgeDistributionRelation.SUPPORTER,
        ),
        (
            next(
                (
                    item
                    for item in sample.social_conventions
                    if _owner_token(getattr(item, "owner_id", None)) == owner
                ),
                None,
            ),
            "social_convention",
            CultureKnowledgeDistributionRelation.SUPPORTER,
        ),
        (
            next(
                (
                    item
                    for item in sample.formal_rules
                    if _owner_token(getattr(item, "owner_id", None)) == owner
                ),
                None,
            ),
            "formal_rule",
            CultureKnowledgeDistributionRelation.SUPPORTER,
        ),
    ):
        if ledger is None:
            continue
        records = getattr(ledger, "beliefs", None)
        if records is None:
            records = getattr(ledger, "rules", ())
        records = tuple(records or ())
        for record in records:
            record_id = _enum_value(
                getattr(record, "belief_id", None)
                or getattr(record, "convention_id", None)
                or getattr(record, "rule_id", None),
                "",
            )
            if not record_id:
                continue
            trait_id = builder.add_trait(
                native_kind=native_kind,
                native_id=record_id,
                native_owner=owner,
                label=f"{native_kind.replace('_', ' ')} {_short(record_id)}",
                first_boundary=sample.boundary_tick,
                descriptor=None,
                evidence_class=_agent_evidence_class(builder.view),
            )
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.SOCIAL,
                anchor_kind=CultureKnowledgeAnchorKind.AGENT,
                anchor_id=owner,
                count=1,
                eligible=None,
                relation=relation,
                evidence_class=_agent_evidence_class(builder.view),
            )
            versions = tuple(getattr(record, "versions", ()))
            for version in versions:
                index = getattr(version, "version_index", 0)
                if index <= 0:
                    continue
                builder.add_lineage(
                    trait_id=trait_id,
                    source_key=builder.trait_key(native_kind, record_id, owner),
                    target_key=builder.trait_key(native_kind, record_id, owner),
                    relation=CultureKnowledgeLineageRelation.REVISION,
                    observed_boundary=sample.boundary_tick,
                    window_start=None,
                    native_tick=getattr(version, "tick", None),
                    occurrence=f"{record_id}:v{index}",
                    evidence_class=_agent_evidence_class(builder.view),
                )


def _ingest_researcher_native(
    builder: _Builder,
    sample: ObserverCultureSourceSet,
    owners: tuple[str, ...],
) -> None:
    for owner in owners:
        if builder.family is CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION:
            _ingest_technology(builder, sample, owner)
        elif builder.family is CultureKnowledgeFamily.CULTURAL_NARRATIVES:
            _ingest_narratives(builder, sample, owner)
        elif builder.family is CultureKnowledgeFamily.VOCABULARY:
            _ingest_vocabulary(builder, sample, owner)
        elif builder.family is CultureKnowledgeFamily.SCIENTIFIC_MODELS:
            _ingest_scientific_models(builder, sample, owner)
        else:
            _ingest_norms(builder, sample, owner)


def _ingest_agent_native(
    builder: _Builder, sample: ObserverCultureSourceSet, owner: str
) -> None:
    if builder.family is CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION:
        _ingest_technology(builder, sample, owner)
    elif builder.family is CultureKnowledgeFamily.CULTURAL_NARRATIVES:
        _ingest_narratives(builder, sample, owner)
    elif builder.family is CultureKnowledgeFamily.VOCABULARY:
        _ingest_vocabulary(builder, sample, owner)
    elif builder.family is CultureKnowledgeFamily.SCIENTIFIC_MODELS:
        _ingest_scientific_models(builder, sample, owner)
    else:
        _ingest_norms(builder, sample, owner)


def _macro_ideology_rows(
    builder: _Builder, report: object | None, sample: ObserverCultureSourceSet
) -> None:
    if report is None:
        return
    for window in getattr(report, "windows", ()):
        if getattr(window, "window_end", -1) != sample.boundary_tick:
            continue
        coverage = _enum_value(
            getattr(window, "structure_coverage", None), "unavailable"
        )
        if coverage == "unavailable":
            continue
        for cluster_report in getattr(window, "clusters", ()):
            cluster = getattr(cluster_report, "cluster", cluster_report)
            cluster_id = _enum_value(getattr(cluster, "cluster_id", None), "")
            if not cluster_id:
                continue
            trait_id = builder.add_trait(
                native_kind="ideology_cluster",
                native_id=cluster_id,
                native_owner=None,
                label=f"analytical cluster {_short(cluster_id)}",
                first_boundary=sample.boundary_tick,
                descriptor=None,
                evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            )
            owners = tuple(
                _owner_token(owner) for owner in getattr(cluster, "owner_ids", ())
            )
            placed: dict[str, int] = {}
            unplaced = 0
            for owner in owners:
                placement = _placement(sample, owner)
                if placement is not None and placement.living and placement.location_id:
                    placed[placement.location_id] = (
                        placed.get(placement.location_id, 0) + 1
                    )
                else:
                    unplaced += 1
            for location, count in sorted(placed.items()):
                builder.add_distribution(
                    trait_id=trait_id,
                    axis=CultureKnowledgeAxis.GEOGRAPHIC,
                    anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
                    anchor_id=location,
                    count=count,
                    eligible=None,
                    relation=CultureKnowledgeDistributionRelation.SUPPORTER,
                    evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
                )
            if unplaced:
                builder.add_distribution(
                    trait_id=trait_id,
                    axis=CultureKnowledgeAxis.GEOGRAPHIC,
                    anchor_kind=None,
                    anchor_id=None,
                    count=unplaced,
                    eligible=None,
                    relation=CultureKnowledgeDistributionRelation.SUPPORTER,
                    evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
                )
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.SOCIAL,
                anchor_kind=CultureKnowledgeAnchorKind.CATEGORY,
                anchor_id="supporters",
                count=len(owners),
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.SUPPORTER,
                evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            )


def _macro_ideology_lineage(builder: _Builder, report: object | None) -> None:
    if report is None:
        return
    for transition in getattr(report, "transitions", ()):
        source = transition.from_cluster_id
        target = transition.to_cluster_id
        if source is None or target is None:
            continue
        target_key = builder.trait_key("ideology_cluster", target, None)
        if target_key not in builder.keys:
            continue
        builder.add_lineage(
            trait_id=builder.keys[target_key],
            source_key=builder.trait_key("ideology_cluster", source, None),
            target_key=target_key,
            relation=CultureKnowledgeLineageRelation.CONTINUATION,
            observed_boundary=transition.to_window_end,
            window_start=transition.from_window_end,
            native_tick=None,
            occurrence=f"{source}:{target}:{transition.kind}",
            evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
        )


def _macro_religion_rows(
    builder: _Builder, report: object | None, sample: ObserverCultureSourceSet
) -> None:
    if report is None:
        return
    for window in getattr(report, "profile_windows", ()):
        if getattr(window, "end_tick", -1) != sample.boundary_tick:
            continue
        for variant in getattr(window, "variants", ()):
            if _enum_value(getattr(variant, "status", None)) != "qualified":
                continue
            node_id = _enum_value(getattr(variant, "node_id", None), "")
            if not node_id:
                continue
            trait_id = builder.add_trait(
                native_kind="religion_variant",
                native_id=node_id,
                native_owner=None,
                label=f"analytical profile {_short(node_id)}",
                first_boundary=sample.boundary_tick,
                descriptor=None,
                evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            )
            owners = tuple(
                _owner_token(owner) for owner in getattr(variant, "owner_ids", ())
            )
            placed: dict[str, int] = {}
            unplaced = 0
            for owner in owners:
                placement = _placement(sample, owner)
                if placement is not None and placement.living and placement.location_id:
                    placed[placement.location_id] = (
                        placed.get(placement.location_id, 0) + 1
                    )
                else:
                    unplaced += 1
            for location, count in sorted(placed.items()):
                builder.add_distribution(
                    trait_id=trait_id,
                    axis=CultureKnowledgeAxis.GEOGRAPHIC,
                    anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
                    anchor_id=location,
                    count=count,
                    eligible=None,
                    relation=CultureKnowledgeDistributionRelation.SUPPORTER,
                    evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
                )
            if unplaced:
                builder.add_distribution(
                    trait_id=trait_id,
                    axis=CultureKnowledgeAxis.GEOGRAPHIC,
                    anchor_kind=None,
                    anchor_id=None,
                    count=unplaced,
                    eligible=None,
                    relation=CultureKnowledgeDistributionRelation.SUPPORTER,
                    evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
                )
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.SOCIAL,
                anchor_kind=CultureKnowledgeAnchorKind.CATEGORY,
                anchor_id="supporters",
                count=len(owners),
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.SUPPORTER,
                evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            )


def _macro_religion_lineage(builder: _Builder, report: object | None) -> None:
    if report is None:
        return
    for panel in getattr(report, "lineage_panels", ()):
        for comparison in getattr(panel, "comparisons", ()):
            for edge in getattr(comparison, "edges", ()):
                source = _enum_value(getattr(edge, "source_node_id", None), "")
                target = _enum_value(getattr(edge, "target_node_id", None), "")
                if not source or not target:
                    continue
                target_key = builder.trait_key("religion_variant", target, None)
                if target_key not in builder.keys:
                    continue
                builder.add_lineage(
                    trait_id=builder.keys[target_key],
                    source_key=builder.trait_key("religion_variant", source, None),
                    target_key=target_key,
                    relation=CultureKnowledgeLineageRelation.CONTINUATION,
                    observed_boundary=comparison.current_end_tick,
                    window_start=comparison.prior_end_tick,
                    native_tick=None,
                    occurrence=f"{source}:{target}:{edge.change_kind}",
                    evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
                )


def extract_objective_executions(
    events: tuple[object, ...], terminal: int
) -> tuple[CultureObjectiveExecution, ...]:
    """Allowlist committed experiment receipts without exposing event payloads."""

    rows: list[CultureObjectiveExecution] = []
    for event in events:
        details = getattr(event, "details", None)
        if not isinstance(details, ExperimentResolved):
            continue
        tick = getattr(event, "tick", None)
        if type(tick) is not int or tick + 1 > terminal:
            continue
        rows.append(
            CultureObjectiveExecution(
                operator=details.operator,
                process_token=details.process_token,
                tick=tick,
                occurrence=(
                    f"{getattr(getattr(event, 'event_id', None), 'value', '')}:"
                    f"{tick}:{getattr(event, 'sequence', 0)}"
                ),
            )
        )
    rows.sort(key=lambda row: (row.tick, row.occurrence))
    return tuple(rows)


def _objective_technology(
    builder: _Builder,
    sample: ObserverCultureSourceSet,
    executions: tuple[CultureObjectiveExecution, ...],
) -> None:
    for execution in executions:
        if execution.tick + 1 > sample.boundary_tick:
            continue
        trait_id = builder.add_trait(
            native_kind="experiment_process",
            native_id=f"{execution.operator}:{execution.process_token}",
            native_owner=None,
            label=f"{execution.process_token} ({execution.operator})",
            first_boundary=sample.boundary_tick,
            descriptor=CultureTechnologyDescriptor(
                process_code=execution.process_token
            ),
            evidence_class=CultureKnowledgeEvidenceClass.OBJECTIVE,
        )
        builder.add_distribution(
            trait_id=trait_id,
            axis=CultureKnowledgeAxis.SOCIAL,
            anchor_kind=CultureKnowledgeAnchorKind.CATEGORY,
            anchor_id=execution.operator,
            count=1,
            eligible=None,
            relation=CultureKnowledgeDistributionRelation.OBSERVED_EXECUTION,
            occurrence=execution.occurrence,
            evidence_class=CultureKnowledgeEvidenceClass.OBJECTIVE,
        )
        if execution.location_id is not None:
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.GEOGRAPHIC,
                anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
                anchor_id=execution.location_id,
                count=1,
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.OBSERVED_EXECUTION,
                occurrence=execution.occurrence,
                evidence_class=CultureKnowledgeEvidenceClass.OBJECTIVE,
            )
        else:
            builder.add_distribution(
                trait_id=trait_id,
                axis=CultureKnowledgeAxis.GEOGRAPHIC,
                anchor_kind=None,
                anchor_id=None,
                count=1,
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.OBSERVED_EXECUTION,
                occurrence=execution.occurrence,
                evidence_class=CultureKnowledgeEvidenceClass.OBJECTIVE,
            )


def _macro_report(
    capture: CultureKnowledgeCapture,
) -> tuple[object | None, object | None]:
    ideology = None
    religion = None
    if capture.ideology is not None and capture.ideology.boundaries:
        from analysis.ideology_like_systems import (
            IdeologyLikeSystemsError,
            build_ideology_like_systems_report,
        )
        from simulation.ideology_belief_evidence import IdeologyBeliefSeries

        try:
            ideology = build_ideology_like_systems_report(
                IdeologyBeliefSeries(
                    run_id=capture.ideology.run_id,
                    codebook_digest=capture.ideology.codebook_digest,
                    boundaries=capture.ideology.boundaries,
                    seal_reason=capture.ideology.seal_reason,
                )
            )
        except (IdeologyLikeSystemsError, ValueError):
            ideology = None
    if (
        capture.religion is not None
        and capture.religion.boundaries
        and capture.religion_study is not None
    ):
        from analysis.religion_like_systems import (
            ReligionLikeReportError,
            build_religion_like_systems_report,
        )
        from simulation.religion_like_evidence import (
            ReligionLikeSeries,
            ReligionLikeStudy,
        )

        study = capture.religion_study
        if type(study) is not ReligionLikeStudy:
            return ideology, religion
        try:
            religion = build_religion_like_systems_report(
                ReligionLikeSeries(
                    run_id=capture.religion.run_id,
                    study_digest=capture.religion.study_digest,
                    boundaries=capture.religion.boundaries,
                    final_committed_tick=capture.religion.ticks_committed,
                    seal_reason=capture.religion.seal_reason,
                ),
                study=study,
            )
        except (ReligionLikeReportError, ValueError):
            religion = None
    return ideology, religion


def compile_culture_knowledge(
    capture: CultureKnowledgeCapture,
    *,
    anchors: tuple[CultureBoundaryAnchor, ...],
    objective_executions: tuple[CultureObjectiveExecution, ...] = (),
) -> CultureKnowledgeCompilation:
    """Compile one capture into scoped projections without live fallback."""

    if type(capture) is not CultureKnowledgeCapture:
        raise TypeError("capture must be CultureKnowledgeCapture")
    terminal = capture.terminal_boundary
    expected = _expected_samples(terminal)
    if len(expected) > CULTURE_KNOWLEDGE_MAX_SAMPLES:
        raise CultureKnowledgeError("culture_knowledge_cap")
    anchor_set = {anchor.boundary for anchor in anchors}
    if not anchor_set.issubset(expected) or len(anchor_set) != len(anchors):
        raise CultureKnowledgeError()
    ideology_report, religion_report = _macro_report(capture)
    samples = {sample.boundary_tick: sample for sample in capture.samples}
    failed = set(capture.failed_boundaries)
    owner_set = {
        _owner_token(item.owner_id)
        for captured_sample in capture.samples
        for item in (
            captured_sample.cultural.owners if captured_sample.cultural else ()
        )
    }
    for captured_sample in capture.samples:
        for source in (
            captured_sample.scientific_models,
            captured_sample.social_norms,
            captured_sample.social_conventions,
            captured_sample.formal_rules,
        ):
            for item in source:
                owner = getattr(item, "owner_id", None)
                if owner is not None:
                    owner_set.add(_owner_token(owner))
    owners = tuple(sorted(owner_set))[:CULTURE_KNOWLEDGE_MAX_OWNERS]
    builders: list[_Builder] = []
    if owners:
        for family in _RESEARCHER_FAMILIES:
            builders.append(
                _Builder(
                    view=CultureKnowledgeView.RESEARCHER,
                    owner_id=None,
                    family=family,
                    run_id=capture.run_id,
                )
            )
            for owner in owners:
                builders.append(
                    _Builder(
                        view=CultureKnowledgeView.AGENT,
                        owner_id=owner,
                        family=family,
                        run_id=capture.run_id,
                    )
                )
    for family in _RESEARCHER_FAMILIES:
        builders.append(
            _Builder(
                view=CultureKnowledgeView.OBJECTIVE,
                owner_id=None,
                family=family,
                run_id=capture.run_id,
            )
        )
    for builder in builders:
        builder.anchors = tuple(
            anchor for anchor in anchors if anchor.boundary in expected
        )
        for boundary in expected:
            sample = samples.get(boundary)
            coverage, reason = _coverage(
                sample,
                builder.family,
                view=builder.view,
                owner=builder.owner_id,
                failed=boundary in failed,
            )
            supported = _scope_supported(builder.view, builder.family)
            if not supported:
                coverage = CultureKnowledgeCoverage.UNAVAILABLE
                reason = CultureKnowledgeReason.RESEARCHER_ONLY
            elif boundary not in anchor_set:
                coverage = CultureKnowledgeCoverage.UNAVAILABLE
                reason = CultureKnowledgeReason.CAPTURE_GAP
            if (
                supported
                and builder.family
                in {
                    CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS,
                    CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS,
                }
                and builder.view is CultureKnowledgeView.RESEARCHER
            ):
                report = (
                    ideology_report
                    if builder.family is CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS
                    else religion_report
                )
                if report is None:
                    coverage = CultureKnowledgeCoverage.UNAVAILABLE
                    reason = CultureKnowledgeReason.SOURCE_UNQUALIFIED
                else:
                    coverage = CultureKnowledgeCoverage.COMPLETE
                    reason = None
            _add_boundary(
                builder,
                boundary=boundary,
                coverage=coverage,
                reason=reason,
                evidence_class=(
                    CultureKnowledgeEvidenceClass.ANALYTICAL
                    if builder.view is CultureKnowledgeView.RESEARCHER
                    and builder.family
                    in {
                        CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS,
                        CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS,
                    }
                    else _agent_evidence_class(builder.view)
                ),
            )
            if coverage is CultureKnowledgeCoverage.UNAVAILABLE or sample is None:
                continue
            if builder.view is CultureKnowledgeView.OBJECTIVE:
                _objective_technology(builder, sample, objective_executions)
            elif builder.view is CultureKnowledgeView.AGENT:
                assert builder.owner_id is not None
                _ingest_agent_native(builder, sample, builder.owner_id)
            elif builder.family is CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS:
                _macro_ideology_rows(builder, ideology_report, sample)
            elif builder.family is CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS:
                _macro_religion_rows(builder, religion_report, sample)
            else:
                _ingest_researcher_native(builder, sample, owners)
        if builder.view is CultureKnowledgeView.RESEARCHER:
            if builder.family is CultureKnowledgeFamily.IDEOLOGY_LIKE_CLUSTERS:
                _macro_ideology_lineage(builder, ideology_report)
            elif builder.family is CultureKnowledgeFamily.RELIGION_LIKE_CLUSTERS:
                _macro_religion_lineage(builder, religion_report)
    projections: list[CultureKnowledgeProjection] = []
    for builder in builders:
        try:
            projections.append(builder.projection())
        except CultureKnowledgeError:
            raise
    projections.sort(key=lambda item: (item.view.value, item.owner_id or ""))
    _LOG.info(
        "culture_knowledge_compiled run_id=%s projections=%s samples=%s "
        "objective_executions=%s",
        capture.run_id,
        len(projections),
        len(expected),
        len(objective_executions),
    )
    return CultureKnowledgeCompilation(
        run_id=capture.run_id,
        terminal_boundary=terminal,
        projections=tuple(projections),
    )

"""Compatibility taxonomy for schema and protocol versions (V1-V3 scaffolding).

Single source of truth for write versions, accepted restore sets, bump
triggers, and owning packages. Cross-package version strings are mirrored as
literals here so ``simulation`` never imports ``analysis``, ``experiments``,
``api``, ``observer``, or Alembic. Unit tests assert those mirrors stay in sync.

Locked decisions for V3 scaffolding (this plan):
- Default runner write stays ``runner-config-v4`` when all V3 flags are off.
- Planned accepted schema ``runner-config-v23`` = full v22 keyset union root
  ``v3_capability_flags`` (sibling of V2 ``capability_flags``); writers emit
  v23 only when some V3 flag is true (Task 4 owns encode/decode).
- Event schema write remains replay-v5 (no write bump in this plan).
- Alembic migration head remains ``0017`` (no ``0018``); V3 flags live only in
  runner JSON inside ``run_control.config_payload``.
- Observer protocol / layout identities stay ``observer-protocol-v1`` /
  ``observer-layout-v1``; Research UI mount stays ``/research/``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from simulation.cognition_trace import COGNITION_TRACE_SCHEMA_VERSION
from simulation.evidence import EVIDENCE_MANIFEST_SCHEMA_VERSION
from simulation.models import (
    DERIVATION_VERSION,
    DERIVATION_VERSION_V1,
    DERIVATION_VERSION_V2,
    DERIVATION_VERSION_V3,
)
from simulation.persistence import (
    ACCEPTED_EVENT_SCHEMA_VERSIONS,
    ACCEPTED_PERSISTENCE_CODEC_VERSIONS,
    ACCEPTED_PROJECTOR_VERSIONS,
    EVENT_SCHEMA_VERSION,
    PERSISTENCE_CODEC_VERSION,
    PROJECTOR_VERSION,
)
from simulation.run_control import (
    FINALIZATION_COMMAND_CODEC_VERSION,
    STREAM_RECORD_SCHEMA_VERSION,
)
from simulation.runner_models import (
    _V4_CAPABILITY_FLAG_NAMES,
    COGNITION_POLICY_VERSION,
    RESULT_SCHEMA_VERSION,
    RESULT_SCHEMA_VERSION_V1,
    RESULT_SCHEMA_VERSION_V2,
    RESULT_SCHEMA_VERSION_V3,
    RUNNER_SCHEMA_VERSION,
    RUNNER_SCHEMA_VERSION_V3,
    RUNNER_SCHEMA_VERSION_V4,
    RUNNER_SCHEMA_VERSION_V5,
    RUNNER_SCHEMA_VERSION_V6,
    RUNNER_SCHEMA_VERSION_V7,
    RUNNER_SCHEMA_VERSION_V8,
    RUNNER_SCHEMA_VERSION_V9,
    RUNNER_SCHEMA_VERSION_V10,
    RUNNER_SCHEMA_VERSION_V11,
    RUNNER_SCHEMA_VERSION_V12,
    RUNNER_SCHEMA_VERSION_V13,
    RUNNER_SCHEMA_VERSION_V14,
    RUNNER_SCHEMA_VERSION_V15,
    RUNNER_SCHEMA_VERSION_V16,
    RUNNER_SCHEMA_VERSION_V17,
    RUNNER_SCHEMA_VERSION_V18,
    RUNNER_SCHEMA_VERSION_V19,
    RUNNER_SCHEMA_VERSION_V20,
    RUNNER_SCHEMA_VERSION_V21,
    RUNNER_SCHEMA_VERSION_V22,
    RUNNER_SCHEMA_VERSION_V23,
    RUNNER_SCHEMA_VERSION_V24,
    RUNNER_SCHEMA_VERSION_V25,
    RUNNER_SCHEMA_VERSION_V26,
    RUNNER_SCHEMA_VERSION_V27,
    RUNNER_SCHEMA_VERSION_V28,
    RUNNER_SCHEMA_VERSION_V29,
    RUNNER_SCHEMA_VERSION_V30,
    RUNNER_SCHEMA_VERSION_V31,
    RUNNER_SCHEMA_VERSION_V32,
    RUNNER_SCHEMA_VERSION_V33,
    RUNNER_SCHEMA_VERSION_V34,
    RUNNER_SCHEMA_VERSION_V35,
    RUNNER_SCHEMA_VERSION_V36,
    RUNNER_SCHEMA_VERSION_V37,
    RUNNER_SCHEMA_VERSION_V38,
    RUNNER_SCHEMA_VERSION_V39,
    RUNNER_SCHEMA_VERSION_V40,
    RUNNER_SCHEMA_VERSION_V44,
    RUNNER_SCHEMA_VERSION_V45,
    RUNNER_SCHEMA_VERSION_V46,
    RUNNER_SCHEMA_VERSION_V47,
    RUNNER_SCHEMA_VERSION_V48,
    RUNNER_SCHEMA_VERSION_V49,
    RUNNER_SCHEMA_VERSION_V53,
    RUNNER_SCHEMA_VERSION_V54,
    RUNNER_SCHEMA_VERSION_V55,
    RUNNER_SCHEMA_VERSION_V56,
    RUNNER_SCHEMA_VERSION_V57,
    RUNNER_SCHEMA_VERSION_V58,
    RUNNER_SCHEMA_VERSION_V59,
    RUNNER_SCHEMA_VERSION_V60,
    RUNNER_SCHEMA_VERSION_V61,
    RUNNER_SCHEMA_VERSION_V62,
    RUNNER_SCHEMA_VERSION_V63,
    RUNNER_SCHEMA_VERSION_V64,
    RUNNER_SCHEMA_VERSION_V65,
    RUNNER_SCHEMA_VERSION_V66,
    RUNNER_SCHEMA_VERSION_V67,
    RUNNER_SCHEMA_VERSION_V68,
    SUPPORTED_RESULT_SCHEMA_VERSIONS,
    SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS,
)
from simulation.subjective_serialization import SUBJECTIVE_SCHEMA_VERSION
from world.events import (
    EVENT_SCHEMA_REPLAY_V13,
    EVENT_SCHEMA_REPLAY_V14,
    EVENT_SCHEMA_REPLAY_V15,
    EVENT_SCHEMA_REPLAY_V16,
)

_LOG: Final[logging.Logger] = logging.getLogger("simulation.compatibility")

# Mirrored literals — owning packages must keep these equal (tested).
ALEMBIC_HEAD_REVISION: Final[str] = "0018"
EXPERIMENT_DEFINITION_SCHEMA_VERSION: Final[str] = "experiment-definition-v1"
METRIC_DOCUMENT_SCHEMA_VERSION: Final[str] = "1"
METRIC_CATALOG_VERSION: Final[str] = "metric-catalog-v1"
STREAM_ENVELOPE_VERSION: Final[str] = "stream-envelope-v1"
WS_PROTOCOL_VERSION: Final[str] = "palimpsest.v1"
API_HTTP_PREFIX: Final[str] = "/v1"
LEGACY_PENDING_FINALIZATION_CODEC_VERSION: Final[str] = "pending-finalization-v1"
COMMUNICATION_SCHEMA_VERSION: Final[str] = "communication.v1"
# Observer / Research UI mirrors — simulation must not import observer or api.
OBSERVER_PROTOCOL_VERSION: Final[str] = "observer-protocol-v1"
OBSERVER_LAYOUT_SCHEMA_VERSION: Final[str] = "observer-layout-v1"
RESEARCH_UI_MOUNT: Final[str] = "/research/"
# Accepted runner schema for V3 capability flags (encode/decode in Task 4).
# Alias kept for matrix wording from Task 2; prefer RUNNER_SCHEMA_VERSION_V23.
PLANNED_RUNNER_SCHEMA_VERSION_V23: Final[str] = RUNNER_SCHEMA_VERSION_V23
RUNNER_SCHEMA_VERSION_POPULATION_LIFECYCLE: Final[str] = RUNNER_SCHEMA_VERSION_V24
RUNNER_SCHEMA_VERSION_NEW_AGENT_INITIALIZATION: Final[str] = RUNNER_SCHEMA_VERSION_V25
V3_CAPABILITY_FLAGS_WIRE_KEY: Final[str] = "v3_capability_flags"
V3_OWNED_CAPABILITY_FLAGS: Final[frozenset[str]] = frozenset(
    {
        "generational_population",
        "kinship_inheritance",
        "cultural_historical_memory",
        "multi_polity_migration",
    }
)
V3_CAPABILITY_FLAG_NAMES: Final[tuple[str, ...]] = (
    "generational_population",
    "kinship_inheritance",
    "multi_polity_migration",
    "institutional_economy",
    "cultural_historical_memory",
)
V4_CAPABILITY_FLAGS_WIRE_KEY: Final[str] = "v4_capability_flags"
# Single source of truth: the closed flag tuple declared on V4CapabilityFlags.
V4_CAPABILITY_FLAG_NAMES: Final[tuple[str, ...]] = _V4_CAPABILITY_FLAG_NAMES
V4_OWNED_CAPABILITY_FLAGS: Final[frozenset[str]] = frozenset(
    {
        "organizations",
        "formal_rules",
        "legal_disputes",
        "diplomacy",
        "organized_conflict",
        "infrastructure_networks",
        "supply_chains",
        "markets_credit",
        "science",
        "epidemics",
        "ecological_feedback",
        "disasters",
    }
)

__all__ = [
    "ALEMBIC_HEAD_REVISION",
    "API_HTTP_PREFIX",
    "COMMUNICATION_SCHEMA_VERSION",
    "COMPATIBILITY_MATRIX",
    "EXPERIMENT_DEFINITION_SCHEMA_VERSION",
    "LEGACY_PENDING_FINALIZATION_CODEC_VERSION",
    "METRIC_CATALOG_VERSION",
    "METRIC_DOCUMENT_SCHEMA_VERSION",
    "OBSERVER_LAYOUT_SCHEMA_VERSION",
    "OBSERVER_PROTOCOL_VERSION",
    "PLANNED_RUNNER_SCHEMA_VERSION_V23",
    "RESEARCH_UI_MOUNT",
    "RUNNER_SCHEMA_VERSION_NEW_AGENT_INITIALIZATION",
    "RUNNER_SCHEMA_VERSION_POPULATION_LIFECYCLE",
    "RUNNER_SCHEMA_VERSION_V3",
    "RUNNER_SCHEMA_VERSION_V4",
    "RUNNER_SCHEMA_VERSION_V5",
    "RUNNER_SCHEMA_VERSION_V6",
    "RUNNER_SCHEMA_VERSION_V7",
    "RUNNER_SCHEMA_VERSION_V8",
    "RUNNER_SCHEMA_VERSION_V9",
    "RUNNER_SCHEMA_VERSION_V10",
    "RUNNER_SCHEMA_VERSION_V11",
    "RUNNER_SCHEMA_VERSION_V12",
    "RUNNER_SCHEMA_VERSION_V13",
    "RUNNER_SCHEMA_VERSION_V14",
    "RUNNER_SCHEMA_VERSION_V15",
    "RUNNER_SCHEMA_VERSION_V16",
    "RUNNER_SCHEMA_VERSION_V17",
    "RUNNER_SCHEMA_VERSION_V18",
    "RUNNER_SCHEMA_VERSION_V19",
    "RUNNER_SCHEMA_VERSION_V20",
    "RUNNER_SCHEMA_VERSION_V21",
    "RUNNER_SCHEMA_VERSION_V22",
    "RUNNER_SCHEMA_VERSION_V23",
    "RUNNER_SCHEMA_VERSION_V24",
    "RUNNER_SCHEMA_VERSION_V25",
    "RUNNER_SCHEMA_VERSION_V26",
    "STREAM_ENVELOPE_VERSION",
    "V3_CAPABILITY_FLAGS_WIRE_KEY",
    "V3_CAPABILITY_FLAG_NAMES",
    "V3_OWNED_CAPABILITY_FLAGS",
    "V4_CAPABILITY_FLAGS_WIRE_KEY",
    "V4_CAPABILITY_FLAG_NAMES",
    "V4_OWNED_CAPABILITY_FLAGS",
    "WS_PROTOCOL_VERSION",
    "CompatibilityEntry",
    "compatibility_entry",
    "list_compatibility_ids",
]


@dataclass(frozen=True, slots=True)
class CompatibilityEntry:
    """One row of the version taxonomy (V1/V2 pins + V3 scaffolding)."""

    entry_id: str
    write_version: str
    accepted_restore: frozenset[str]
    bump_trigger: str
    owner_package: str
    v1_fixture_impact: str


def _versions(*values: object) -> frozenset[str]:
    return frozenset(str(value) for value in values)


_MATRIX: dict[str, CompatibilityEntry] = {
    "event_schema": CompatibilityEntry(
        entry_id="event_schema",
        write_version=str(EVENT_SCHEMA_VERSION),
        accepted_restore=_versions(*sorted(ACCEPTED_EVENT_SCHEMA_VERSIONS)),
        bump_trigger=(
            "Wire shape change for WorldEvent / occurrence details; "
            "requires new ACCEPTED_* member and replay fixtures. "
            "Lifecycle channel writes replay-v9; scaffolding write stays "
            "replay-v5 when lifecycle off. Regional migration writes replay-v21, "
            "infrastructure networks replay-v23, and the V4-17 travel network "
            "writes replay-v27; infrastructure-only runs keep replay-v23."
        ),
        owner_package="world.events / simulation.persistence",
        v1_fixture_impact=(
            "Schemas 2-8 fixtures must remain restoreable; lifecycle adds replay-v9"
        ),
    ),
    "projector": CompatibilityEntry(
        entry_id="projector",
        write_version=PROJECTOR_VERSION,
        accepted_restore=_versions(*sorted(ACCEPTED_PROJECTOR_VERSIONS)),
        bump_trigger="Private world projector semantics change",
        owner_package="simulation.persistence / world._replay",
        v1_fixture_impact="v1 and v2 projector restores remain accepted",
    ),
    "persistence_codec": CompatibilityEntry(
        entry_id="persistence_codec",
        write_version=PERSISTENCE_CODEC_VERSION,
        accepted_restore=_versions(*sorted(ACCEPTED_PERSISTENCE_CODEC_VERSIONS)),
        bump_trigger=(
            "Canonical JSON codec for manifests/snapshots/commits changes. "
            "Write stays v2. Codec v3 is an accepted restore written only when "
            "the production catalog is non-empty. Codec v19 carries optional "
            "regions, routes, and pending journeys with replay-v21; codec v21 "
            "carries infrastructure networks with replay-v23; codec v25 adds "
            "the V4-17 travel-network rows with replay-v27 while v21/v19 "
            "restores remain accepted."
        ),
        owner_package="simulation.persistence / simulation.journal",
        v1_fixture_impact="Codec v1 and v2 restores remain accepted",
    ),
    "derivation": CompatibilityEntry(
        entry_id="derivation",
        write_version=DERIVATION_VERSION,
        accepted_restore=_versions(
            DERIVATION_VERSION_V1,
            DERIVATION_VERSION_V2,
            DERIVATION_VERSION_V3,
        ),
        bump_trigger="Seed/stream/ID derivation identity formula changes",
        owner_package="simulation.models / simulation.identifiers",
        v1_fixture_impact="Legacy derivation versions remain decodable for old runs",
    ),
    "runner_config": CompatibilityEntry(
        entry_id="runner_config",
        write_version=RUNNER_SCHEMA_VERSION,
        accepted_restore=_versions(*sorted(SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS)),
        bump_trigger=(
            "New runner fields require a versioned exact key set "
            f"(default write stays {RUNNER_SCHEMA_VERSION_V4}; "
            f"{RUNNER_SCHEMA_VERSION_V5} stays consolidation-only; "
            f"{RUNNER_SCHEMA_VERSION_V6} is accepted when reflection is enabled "
            "and may also carry consolidation; "
            f"{RUNNER_SCHEMA_VERSION_V7} is accepted when prospective imagination "
            "is enabled and may also carry consolidation and reflection; "
            f"{RUNNER_SCHEMA_VERSION_V8} is accepted when counterfactual mode "
            "is enabled and may also carry consolidation, reflection, and "
            "prospective imagination; "
            f"{RUNNER_SCHEMA_VERSION_V9} is accepted when communication strategy "
            "mode is deterministic and carries every v8 cognition key plus "
            "communication_strategy_mode; a non-disabled counterfactual mode "
            "is accepted on v8, v9, or v10; a non-disabled communication "
            "strategy is accepted on v9 or v10; "
            f"{RUNNER_SCHEMA_VERSION_V10} is accepted when reputation mode is "
            "deterministic and carries every v9 cognition key plus "
            "reputation_mode; reputation and earlier cognition modes stay "
            f"legal on {RUNNER_SCHEMA_VERSION_V11}; "
            f"{RUNNER_SCHEMA_VERSION_V11} is emitted only when some agent's "
            "skill learning mode is deterministic and carries every v10 "
            "cognition key plus skill_learning_mode and the locked rate keys; "
            "skill learning and the earlier cognition modes stay legal on "
            f"{RUNNER_SCHEMA_VERSION_V12}; "
            f"{RUNNER_SCHEMA_VERSION_V12} is emitted only when some agent's "
            "teaching interaction mode is deterministic and carries every v11 "
            "cognition key plus teaching_interaction_mode and the locked "
            "teaching weight keys; teaching-only runs stay on "
            f"{RUNNER_SCHEMA_VERSION_V12}; "
            f"{RUNNER_SCHEMA_VERSION_V13} is emitted only when the production "
            "catalog is non-empty or some agent's production knowledge mode is "
            "deterministic and carries every v12 cognition key plus "
            "production_knowledge_mode and production_catalog; skill learning "
            f"stays legal on {RUNNER_SCHEMA_VERSION_V13} and "
            f"{RUNNER_SCHEMA_VERSION_V14} and teaching stays legal on "
            f"{RUNNER_SCHEMA_VERSION_V13} and {RUNNER_SCHEMA_VERSION_V14}; "
            f"{RUNNER_SCHEMA_VERSION_V14} is emitted only when the "
            "environmental dynamics spec is set and carries every v13 "
            "cognition key plus environmental_dynamics; production stays "
            f"legal on {RUNNER_SCHEMA_VERSION_V14} and "
            f"{RUNNER_SCHEMA_VERSION_V15}; "
            f"{RUNNER_SCHEMA_VERSION_V15} is emitted only when some agent's "
            "territorial claim mode is deterministic and carries every v14 "
            "key plus territorial_claim_mode; a dynamics-only config stays on "
            f"{RUNNER_SCHEMA_VERSION_V14}; communication strategy, reputation, "
            "skill learning, teaching, production knowledge, reflection, "
            "consolidation, prospective imagination, counterfactual reasoning, "
            f"and environmental dynamics stay legal on {RUNNER_SCHEMA_VERSION_V15}; "
            f"{RUNNER_SCHEMA_VERSION_V16} is emitted only when some agent's "
            "group formation mode is deterministic and carries every v15 "
            "cognition key plus group_formation_mode; a territorial-only "
            "config stays on "
            f"{RUNNER_SCHEMA_VERSION_V15}; communication strategy, reputation, "
            "skill learning, teaching, production knowledge, reflection, "
            "consolidation, prospective imagination, counterfactual reasoning, "
            "environmental dynamics, and territorial claims stay legal on "
            f"{RUNNER_SCHEMA_VERSION_V16}; "
            f"{RUNNER_SCHEMA_VERSION_V17} is emitted only when some agent's "
            "social norm mode is deterministic and carries every v16 cognition "
            "key plus social_norm_mode; a group-only config stays on "
            f"{RUNNER_SCHEMA_VERSION_V16}; communication strategy, reputation, "
            "skill learning, teaching, production knowledge, reflection, "
            "consolidation, prospective imagination, counterfactual reasoning, "
            "environmental dynamics, territorial claims, and group formation "
            f"stay legal on {RUNNER_SCHEMA_VERSION_V17}; "
            f"{RUNNER_SCHEMA_VERSION_V18} is emitted only when some agent's "
            "social convention mode is deterministic and carries every v17 "
            "cognition key plus social_convention_mode; a norms-only config "
            f"stays on {RUNNER_SCHEMA_VERSION_V17}; prior modes including "
            "social norms stay legal on "
            f"{RUNNER_SCHEMA_VERSION_V18}; "
            f"{RUNNER_SCHEMA_VERSION_V19} is emitted only when some agent's "
            "artifact interpretation mode is deterministic and carries every "
            "v18 cognition key plus artifact_interpretation_mode; a "
            "conventions-only config stays on "
            f"{RUNNER_SCHEMA_VERSION_V18}; prior modes including social "
            "conventions stay legal on "
            f"{RUNNER_SCHEMA_VERSION_V19}; "
            f"{RUNNER_SCHEMA_VERSION_V20} is emitted only when some agent's "
            "semantic naming mode is deterministic and carries every v19 "
            "cognition key plus semantic_naming_mode; an artifacts-only "
            f"config stays on {RUNNER_SCHEMA_VERSION_V19}; prior modes "
            "including artifact interpretation stay legal on "
            f"{RUNNER_SCHEMA_VERSION_V20}; "
            f"{RUNNER_SCHEMA_VERSION_V21} is emitted only when some agent's "
            "cultural narrative mode is deterministic and carries every v20 "
            "cognition key plus cultural_narrative_mode; a naming-only "
            f"config stays on {RUNNER_SCHEMA_VERSION_V20}; prior modes "
            "including semantic naming stay legal on "
            f"{RUNNER_SCHEMA_VERSION_V21}; "
            f"{RUNNER_SCHEMA_VERSION_V22} is emitted only when some agent's "
            "cognitive budget mode is enforced and carries every v21 "
            "cognition key plus the nine budget keys; a narratives-only "
            f"config stays on {RUNNER_SCHEMA_VERSION_V21}; prior modes "
            "including cultural narratives stay legal on "
            f"{RUNNER_SCHEMA_VERSION_V22}; "
            f"planned {PLANNED_RUNNER_SCHEMA_VERSION_V23} = full v22 keyset "
            f"plus sibling root {V3_CAPABILITY_FLAGS_WIRE_KEY} (exact child "
            "keys = five reserved V3 flag names); "
            f"{RUNNER_SCHEMA_VERSION_V24} = full v23 keyset plus root "
            "population_lifecycle (owned generational_population requires "
            f"v24|v25|v26|v27); {RUNNER_SCHEMA_VERSION_V25} = full v24 keyset plus "
            "root new_agent_initialization (explicit init requires v25+; "
            "v24 decode synthesizes default init); "
            f"{RUNNER_SCHEMA_VERSION_V26} = full v25 keyset with developmental "
            "children under population_lifecycle (stage effects / gradual "
            "aging / lifespan distribution; non-default requires v26); "
            f"{RUNNER_SCHEMA_VERSION_V27} = full v23 keyset plus sibling root "
            "kinship (owned kinship_inheritance; kinship-only forbids lifecycle/"
            "init roots; combined requires both); kinship write-pair is "
            "replay-v11/codec v8; "
            "default write stays "
            f"{RUNNER_SCHEMA_VERSION_V4} when all V3 flags are off; "
            f"writers emit {PLANNED_RUNNER_SCHEMA_VERSION_V23} when some "
            "unowned V3 flag is true without generational_population; "
            f"writers emit {RUNNER_SCHEMA_VERSION_V24} when "
            "generational_population is true without explicit init; "
            f"writers emit {RUNNER_SCHEMA_VERSION_V25} when "
            "new_agent_initialization is explicit without developmental "
            "extensions; writers emit {RUNNER_SCHEMA_VERSION_V26} when "
            "developmental children are non-default; writers emit "
            f"{RUNNER_SCHEMA_VERSION_V27} when kinship is present; "
            f"writers emit {RUNNER_SCHEMA_VERSION_V28} when dependency_care is present "
            f"without developmental_learning; writers emit {RUNNER_SCHEMA_VERSION_V29} "
            "when developmental_learning is present without mentorship (may also carry "
            "dependency_care/kinship with lifecycle); writers emit "
            f"{RUNNER_SCHEMA_VERSION_V30} when mentorship is present (may also carry "
            "developmental_learning/dependency_care/kinship with lifecycle); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V31} when "
            "cultural_feature_provenance is present "
            "(owns cultural_historical_memory; may also carry mentorship/"
            "developmental_learning/dependency_care/kinship with lifecycle, or "
            "cultural-only / kinship+cultural without lifecycle); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V32} when "
            "historical_memory_layers is present "
            "(requires cultural_feature_provenance too; owns "
            "cultural_historical_memory; may also carry mentorship/"
            "developmental_learning/dependency_care/kinship with lifecycle, or "
            "cultural-only / kinship+cultural without lifecycle); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V33} when "
            "durable_records is present "
            "(requires cultural_feature_provenance + cultural_historical_memory; "
            "optional historical_memory_layers; write-pair "
            f"(EVENT_SCHEMA_REPLAY_V13={EVENT_SCHEMA_REPLAY_V13}, codec v10) "
            "when durable active; "
            "may also carry mentorship/developmental_learning/dependency_care/"
            "kinship with lifecycle, or cultural-only / kinship+cultural "
            "without lifecycle); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V34} when "
            "knowledge_repositories is present "
            "(requires cultural_feature_provenance + durable_records + "
            "cultural_historical_memory; optional historical_memory_layers; "
            "write-pair "
            f"(EVENT_SCHEMA_REPLAY_V14={EVENT_SCHEMA_REPLAY_V14}, codec v11) "
            "when repository active; "
            "may also carry mentorship/developmental_learning/dependency_care/"
            "kinship with lifecycle, or cultural-only / kinship+cultural "
            "without lifecycle); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V35} when "
            "knowledge_genealogy is present "
            "(requires cultural_feature_provenance + "
            "cultural_historical_memory; optional durable_records / "
            "knowledge_repositories / historical_memory_layers; "
            "genealogy-only does not change write-pair priority; "
            "may also carry mentorship/developmental_learning/dependency_care/"
            "kinship with lifecycle, or cultural-only / kinship+cultural "
            "without lifecycle); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V36} when "
            "bounded_experimentation is present "
            "(requires cultural_feature_provenance + "
            "cultural_historical_memory; optional knowledge_genealogy / "
            "durable_records / knowledge_repositories / "
            "historical_memory_layers; "
            "mode allowlists that top out at v35 widen to accept v36; "
            "cultural_historical_memory accepts {v31,v32,v33,v34,v35,v36}; "
            "durable_records accepts {v33,v34,v35,v36}; "
            "knowledge_repositories accepts {v34,v35,v36}; "
            "knowledge_genealogy accepts {v35,v36}; "
            f"write-pair (EVENT_SCHEMA_REPLAY_V15={EVENT_SCHEMA_REPLAY_V15}, "
            "codec v12) when bounded experimentation is active); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V37} when "
            "technique_lifecycle is present "
            "(requires cultural_feature_provenance + knowledge_genealogy + "
            "cultural_historical_memory; optional bounded_experimentation / "
            "durable_records / knowledge_repositories / "
            "historical_memory_layers; no new write-pair; "
            "cultural_historical_memory accepts {v31..v37}); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V38} when "
            "possession_succession is present "
            f"(and {RUNNER_SCHEMA_VERSION_V39} when structured_commitments "
            "is present; v39 does not enforce contracts); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V40} when "
            "subjective_valuation is present "
            "(v40 does not store a world price; structured_commitments stays "
            "optional); "
            f"writers emit {RUNNER_SCHEMA_VERSION_V44} when regions_migration "
            "is active; this composes optional v43 family channels and owns "
            "the multi_polity_migration substrate flag; "
            f"{RUNNER_SCHEMA_VERSION_V45} adds the required neutral "
            "cultural_contact sibling on the same regions substrate; "
            f"{RUNNER_SCHEMA_VERSION_V46} adds only a per-agent "
            "symbolic_language_mode and reuses the active v44/v45 family "
            "roots (no new root sibling; no new write-pair); "
            f"{RUNNER_SCHEMA_VERSION_V47} adds only a per-agent "
            "translation_mode and reuses the active v44/v45/v46 family "
            "roots (no new root sibling; no new write-pair); "
            f"{RUNNER_SCHEMA_VERSION_V48} adds the optional run-level "
            "generational_narratives sibling and requires "
            "cultural_feature_provenance + population_lifecycle + "
            "generational_population; no new write-pair; "
            f"{RUNNER_SCHEMA_VERSION_V49} adds only a per-agent "
            "institution_concept_mode and reuses the active v44/v45/v46/v47/v48 "
            "family roots (no new root sibling; no new write-pair); "
            f"{RUNNER_SCHEMA_VERSION_V53} adds only a per-agent "
            "institutional_memory_mode and reuses the v52 family roots "
            "(no new root sibling; no new write-pair); "
            f"{RUNNER_SCHEMA_VERSION_V54} adds only a per-agent "
            "institutional_decay_mode on the exact v53 cognition keyset and "
            "reuses the v53 family roots (requires that owner's institution "
            "concepts; no new root sibling; no new write-pair); "
            f"{RUNNER_SCHEMA_VERSION_V55} adds the required run-level "
            "generational_run sibling over the exact selected v54-compatible "
            "lower family (requires explicit population_lifecycle, "
            "new_agent_initialization, generational_population, and finite "
            "max_ticks; every institutional mode may be disabled; no new "
            "root beyond generational_run; no new write-pair); "
            f"(write-pair EVENT_SCHEMA_REPLAY_V16={EVENT_SCHEMA_REPLAY_V16}, "
            "codec v13 when the channel is active; no heir table); "
            "mode allowlists that top out at v34 widen to accept v35; "
            "cultural_historical_memory accepts {v31,v32,v33,v34,v35}; "
            "durable_records accepts {v33,v34,v35}; "
            "knowledge_repositories accepts {v34,v35}; "
            f"{RUNNER_SCHEMA_VERSION_V3} retained for V2 capability flags; "
            "v1-v4 omit consolidation_mode, reflection_mode, prospective_mode, "
            "counterfactual_mode, communication_strategy_mode, and "
            "reputation_mode and restore DISABLED; "
            "v5 omits reflection_mode, prospective_mode, counterfactual_mode, "
            "communication_strategy_mode, and reputation_mode; "
            "v6 omits prospective_mode, counterfactual_mode, "
            "communication_strategy_mode, and reputation_mode; "
            "v7 omits counterfactual_mode, communication_strategy_mode, and "
            "reputation_mode and restores DISABLED; "
            "v8 omits communication_strategy_mode and reputation_mode and "
            "restores DISABLED; "
            "v9 omits reputation_mode and restores DISABLED; "
            f"{RUNNER_SCHEMA_VERSION_V56} is accepted for V4 scaffolding and "
            "carries the closed v4_capability_flags sibling; six V4 flags are "
            "owned (V4-03/V4-06/V4-07/V4-10/V4-12/V4-16) while the remaining "
            "six are unowned, and any enabled unowned flag fails closed at "
            "SimulationRunner.from_config with capability_unimplemented; "
            "V4-17 deepens infrastructure_networks without adding a flag, "
            "context, or v57, and activates the separate deepening pair "
            "event 27 / codec v25 only when the travel-network channel is "
            "active; "
            f"{RUNNER_SCHEMA_VERSION_V57} is the accepted V4-29 measurement "
            "instrument family: the exact v56 family root plus one mandatory "
            "measurement_instruments sibling, selected only when the spec is "
            "present; active instrument runs use event 28 / codec v26; "
            f"{RUNNER_SCHEMA_VERSION_V58} is the accepted V4-34 disease family: "
            "the exact v56 family root plus mandatory disease_mechanics, with "
            "optional measurement_instruments when that channel is selected; "
            f"{RUNNER_SCHEMA_VERSION_V59} is the accepted V4-35 medical-beliefs "
            "family: the exact v58 disease family plus mandatory "
            "medical_beliefs, preserving the optional measurement_instruments "
            "sibling; "
            f"{RUNNER_SCHEMA_VERSION_V60} is the accepted V4-36 ecological "
            "resources family: the exact v56 family root plus mandatory "
            "ecological_resources and environmental_dynamics, with optional "
            "measurement_instruments, disease_mechanics, and medical_beliefs "
            "when those channels are selected; "
            f"{RUNNER_SCHEMA_VERSION_V61} is the accepted V4-37 "
            "overexploitation family: the exact v60 ecology family plus "
            "mandatory overexploitation, preserving optional inherited "
            "measurement, disease, and medical siblings; "
            f"{RUNNER_SCHEMA_VERSION_V62} is the accepted V4-38 "
            "commons-governance family: the exact v61 overexploitation family "
            "plus mandatory commons_governance, preserving optional inherited "
            "measurement, disease, and medical siblings; "
            f"{RUNNER_SCHEMA_VERSION_V63} is the accepted V4-39 disasters "
            "family: the exact v60 ecology family plus mandatory disasters, "
            "with optional overexploitation and commons_governance under the "
            "same sibling validation conditions as v61/v62, preserving optional "
            "inherited measurement, disease, and medical siblings; disasters "
            "is owned and selects write pair event 26 / codec v24; "
            f"default write remains {RUNNER_SCHEMA_VERSION_V4} and the latest "
            f"feature-specific domain base is {RUNNER_SCHEMA_VERSION_V63}; "
            f"{RUNNER_SCHEMA_VERSION_V64} is an accepted wire-only outer "
            "envelope around an exact accepted base config plus cognitive_lod; "
            f"{RUNNER_SCHEMA_VERSION_V65} wraps that same domain base with "
            "event_driven_cognition and optional cognitive_lod; "
            f"{RUNNER_SCHEMA_VERSION_V66} wraps the same domain base with "
            "mandatory routine_policy and independently optional "
            "cognitive_lod and event_driven_cognition; "
            f"{RUNNER_SCHEMA_VERSION_V67} wraps the same domain base with "
            "mandatory event_driven_cognition and hierarchical_scheduler plus "
            "independently optional cognitive_lod and routine_policy; "
            f"{RUNNER_SCHEMA_VERSION_V68} wraps the same domain base with "
            "mandatory model_routing plus independently optional cognitive_lod, "
            "event_driven_cognition, routine_policy, and hierarchical_scheduler. "
            "None of "
            "the wrappers is a domain base)."
        ),
        owner_package="simulation.runner_models / simulation.runner_serialization",
        v1_fixture_impact=(
            "Golden runner-config-v1/v2/v3/v4 fixtures must decode; "
            "catalog A-E fingerprints stay on v4; "
            "extended_self_model, predictive_world_model, "
            "short_term_emotional_state, and advanced_social_inference are "
            "owned default-off flags on existing keys and are off the V1 gate; "
            "V3 flags default off and do not change V1 trajectory identity"
        ),
    ),
    "runner_result": CompatibilityEntry(
        entry_id="runner_result",
        write_version=RESULT_SCHEMA_VERSION,
        accepted_restore=_versions(*sorted(SUPPORTED_RESULT_SCHEMA_VERSIONS)),
        bump_trigger=(
            "Prefer leaving runner-result-v2 for legacy runs; "
            f"{RESULT_SCHEMA_VERSION_V3} is emitted only for generational "
            "configs that add generational_progress and stop_evidence"
        ),
        owner_package="simulation.runner_models / simulation.runner_serialization",
        v1_fixture_impact=(
            f"{RESULT_SCHEMA_VERSION_V1}/{RESULT_SCHEMA_VERSION_V2} remain "
            f"accepted; {RESULT_SCHEMA_VERSION_V3} is accepted for generational "
            "runs"
        ),
    ),
    "cognition_trace": CompatibilityEntry(
        entry_id="cognition_trace",
        write_version=COGNITION_TRACE_SCHEMA_VERSION,
        accepted_restore=_versions(COGNITION_TRACE_SCHEMA_VERSION),
        bump_trigger=("Wire shape change for durable cognition-trace stage envelopes"),
        owner_package="simulation.cognition_trace / cognition_trace_serialization",
        v1_fixture_impact=(
            "Non-authoritative; outside EvidenceManifest / objective replay"
        ),
    ),
    "cognition_policy": CompatibilityEntry(
        entry_id="cognition_policy",
        write_version=COGNITION_POLICY_VERSION,
        accepted_restore=_versions(COGNITION_POLICY_VERSION),
        bump_trigger="Agent cognition policy contract fields change",
        owner_package="simulation.runner_models",
        v1_fixture_impact="Do not bump unless policy wire shape changes",
    ),
    "subjective_codec": CompatibilityEntry(
        entry_id="subjective_codec",
        write_version=SUBJECTIVE_SCHEMA_VERSION,
        accepted_restore=_versions(SUBJECTIVE_SCHEMA_VERSION),
        bump_trigger="Subjective belief/relationship/receipt codec shape changes",
        owner_package="simulation.subjective_serialization",
        v1_fixture_impact="Outside authoritative replay; keep subjective-v1 stable",
    ),
    "stream_record": CompatibilityEntry(
        entry_id="stream_record",
        write_version=STREAM_RECORD_SCHEMA_VERSION,
        accepted_restore=_versions(STREAM_RECORD_SCHEMA_VERSION),
        bump_trigger="Durable outbox stream record shape changes",
        owner_package="simulation.run_control",
        v1_fixture_impact="stream-record-v1 clients remain compatible",
    ),
    "stream_envelope": CompatibilityEntry(
        entry_id="stream_envelope",
        write_version=STREAM_ENVELOPE_VERSION,
        accepted_restore=_versions(STREAM_ENVELOPE_VERSION),
        bump_trigger="API WebSocket stream envelope shape changes",
        owner_package="api.schemas",
        v1_fixture_impact="Keep stream-envelope-v1; no /v2 routes in scaffolding",
    ),
    "finalization_command": CompatibilityEntry(
        entry_id="finalization_command",
        write_version=FINALIZATION_COMMAND_CODEC_VERSION,
        accepted_restore=_versions(
            FINALIZATION_COMMAND_CODEC_VERSION,
            LEGACY_PENDING_FINALIZATION_CODEC_VERSION,
        ),
        bump_trigger="Pending finalization command wire shape changes",
        owner_package="simulation.run_control / simulation.persistence",
        v1_fixture_impact="pending-finalization-v1 legacy decode retained",
    ),
    "evidence_manifest": CompatibilityEntry(
        entry_id="evidence_manifest",
        write_version=EVIDENCE_MANIFEST_SCHEMA_VERSION,
        accepted_restore=_versions(EVIDENCE_MANIFEST_SCHEMA_VERSION),
        bump_trigger="Evidence high-water mark envelope shape changes",
        owner_package="simulation.evidence",
        v1_fixture_impact="Counts/hashes only; never truth payloads",
    ),
    "experiment_definition": CompatibilityEntry(
        entry_id="experiment_definition",
        write_version=EXPERIMENT_DEFINITION_SCHEMA_VERSION,
        accepted_restore=_versions(EXPERIMENT_DEFINITION_SCHEMA_VERSION),
        bump_trigger="Trusted experiment catalog document shape changes",
        owner_package="experiments.models",
        v1_fixture_impact=(
            "Stay on experiment-definition-v1; flags ride inside runner JSON"
        ),
    ),
    "metric_document": CompatibilityEntry(
        entry_id="metric_document",
        write_version=METRIC_DOCUMENT_SCHEMA_VERSION,
        accepted_restore=_versions(METRIC_DOCUMENT_SCHEMA_VERSION),
        bump_trigger="Analysis metric document schema changes",
        owner_package="analysis.models",
        v1_fixture_impact='Schema "1" documents remain loadable',
    ),
    "metric_catalog": CompatibilityEntry(
        entry_id="metric_catalog",
        write_version=METRIC_CATALOG_VERSION,
        accepted_restore=_versions(METRIC_CATALOG_VERSION),
        bump_trigger="Metric family catalog identity changes",
        owner_package="analysis.specifications",
        v1_fixture_impact="metric-catalog-v1 family IDs remain stable",
    ),
    "api_http": CompatibilityEntry(
        entry_id="api_http",
        write_version=API_HTTP_PREFIX,
        accepted_restore=_versions(API_HTTP_PREFIX),
        bump_trigger=(
            "Introduce /v2 only when request/response shape cannot be "
            "expressed as optional additive fields on /v1"
        ),
        owner_package="api",
        v1_fixture_impact="/v1/simulations/* + /health remain stable in scaffolding",
    ),
    "ws_protocol": CompatibilityEntry(
        entry_id="ws_protocol",
        write_version=WS_PROTOCOL_VERSION,
        accepted_restore=_versions(WS_PROTOCOL_VERSION),
        bump_trigger="WebSocket subprotocol negotiation identity changes",
        owner_package="api.security",
        v1_fixture_impact="palimpsest.v1 credentials stay header/subprotocol only",
    ),
    "alembic_head": CompatibilityEntry(
        entry_id="alembic_head",
        write_version=ALEMBIC_HEAD_REVISION,
        accepted_restore=_versions(ALEMBIC_HEAD_REVISION),
        bump_trigger=(
            "New indexed SQL columns required for inspection; "
            "head 0018 adds the nullable bounded scheduler decision receipt "
            "to tick_commits; V3 capability flags live only in runner JSON "
            "config_payload, not Alembic columns"
        ),
        owner_package="alembic/versions",
        v1_fixture_impact=(
            "Head pin 0018; research forks (0015) store lineage outside "
            "AUTHORITATIVE_TABLES; no V3 flag columns"
        ),
    ),
    "communication": CompatibilityEntry(
        entry_id="communication",
        write_version=COMMUNICATION_SCHEMA_VERSION,
        accepted_restore=_versions(COMMUNICATION_SCHEMA_VERSION),
        bump_trigger=(
            "Structured utterance / declared transmission wire shape changes; "
            "domain-contract evolution rules apply (no bump in scaffolding)"
        ),
        owner_package="world.communications",
        v1_fixture_impact="communication.v1 + legacy text decode remain",
    ),
    "observer_protocol": CompatibilityEntry(
        entry_id="observer_protocol",
        write_version=OBSERVER_PROTOCOL_VERSION,
        accepted_restore=_versions(OBSERVER_PROTOCOL_VERSION),
        bump_trigger=(
            "Rename/bump only if wire identity cannot stay backward compatible; "
            "prefer additive optional fields and semantic types. "
            "V3 scaffolding: keep observer-protocol-v1 (no rename)."
        ),
        owner_package="observer.version",
        v1_fixture_impact=(
            "Presentation and HTTP clients stay on observer-protocol-v1; "
            "no V3 fields on GET /version"
        ),
    ),
    "observer_layout": CompatibilityEntry(
        entry_id="observer_layout",
        write_version=OBSERVER_LAYOUT_SCHEMA_VERSION,
        accepted_restore=_versions(OBSERVER_LAYOUT_SCHEMA_VERSION),
        bump_trigger=(
            "Layout catalog wire shape change; keep observer-layout-v1 unless "
            "a dual-accept bump is required"
        ),
        owner_package="observer.version",
        v1_fixture_impact="Presentation layout identity unchanged in V3 scaffolding",
    ),
    "research_ui_mount": CompatibilityEntry(
        entry_id="research_ui_mount",
        write_version=RESEARCH_UI_MOUNT,
        accepted_restore=_versions(RESEARCH_UI_MOUNT),
        bump_trigger=(
            "Research UI mount path or origin policy change; V3 scaffolding "
            "keeps /research/ on the API origin with /v1 data"
        ),
        owner_package="api.research_static",
        v1_fixture_impact="SPA mount /research/ remains stable; additive inspect only",
    ),
    "v3_capability_flags": CompatibilityEntry(
        entry_id="v3_capability_flags",
        write_version=V3_CAPABILITY_FLAGS_WIRE_KEY,
        accepted_restore=_versions(*V3_CAPABILITY_FLAG_NAMES),
        bump_trigger=(
            "Closed reserved V3 flag set on SimulationRunnerConfig; wire key "
            f"{V3_CAPABILITY_FLAGS_WIRE_KEY} is a sibling of V2 capability_flags; "
            f"generational_population is owned and requires "
            f"{RUNNER_SCHEMA_VERSION_V24}|{RUNNER_SCHEMA_VERSION_V25}|"
            f"{RUNNER_SCHEMA_VERSION_V26}|{RUNNER_SCHEMA_VERSION_V27} with exact "
            "population_lifecycle; "
            f"explicit new_agent_initialization requires "
            f"{RUNNER_SCHEMA_VERSION_V25}+; non-default developmental "
            f"children require {RUNNER_SCHEMA_VERSION_V26}; "
            f"owned kinship_inheritance requires {RUNNER_SCHEMA_VERSION_V27} "
            "with exact kinship (write-pair replay-v11/codec v8); "
            f"other flags still require at least {PLANNED_RUNNER_SCHEMA_VERSION_V23} "
            "and fail closed at SimulationRunner.from_config with "
            "capability_unimplemented until owned"
        ),
        owner_package="simulation.runner_models / simulation.runner",
        v1_fixture_impact=(
            "All five flags default off; decode of runner-config-v1..v22 "
            "synthesizes defaults; V1/V2 trajectory identity unchanged when off; "
            "owned generational_population may enable on v24|v25|v26|v27; v24/v25 "
            "decode synthesizes developmental passthrough defaults; v24 decode "
            "synthesizes default new_agent_initialization; kinship off leaves "
            "AE/AF/AG hashes unchanged"
        ),
    ),
    "v4_capability_flags": CompatibilityEntry(
        entry_id="v4_capability_flags",
        write_version=V4_CAPABILITY_FLAGS_WIRE_KEY,
        accepted_restore=_versions(*V4_CAPABILITY_FLAG_NAMES),
        bump_trigger=(
            "Closed reserved V4 capability set on SimulationRunnerConfig; wire key "
            f"{V4_CAPABILITY_FLAGS_WIRE_KEY} is a sibling of capability_flags and "
            f"{V3_CAPABILITY_FLAGS_WIRE_KEY}; organizations is owned by "
            f"V4-03/V4-04/V4-05, formal_rules is owned by V4-06, legal_disputes "
            f"is owned by V4-07, diplomacy is owned by V4-10, "
            f"organized_conflict is owned by V4-12, and infrastructure_networks "
            f"is owned by V4-16 on "
            f"{RUNNER_SCHEMA_VERSION_V56}; V4-17 deepens infrastructure_networks "
            "without adding a V4 flag or v57; V4-20 owns markets_credit and V4-27 "
            "owns science, V4-34 owns epidemics, and V4-36 owns "
            "ecological_feedback and disasters, so all twelve flags are owned; "
            "any enabled unowned flag fails closed at "
            "SimulationRunner.from_config with "
            "capability_unimplemented (stage v4_capability_flags)"
        ),
        owner_package="simulation.runner_models / simulation.runner",
        v1_fixture_impact=(
            "All twelve flags default off; decode of runner-config-v1..v55 "
            "synthesizes defaults; V1/V2/V3 identity unchanged when off"
        ),
    ),
}

COMPATIBILITY_MATRIX: Final[Mapping[str, CompatibilityEntry]] = MappingProxyType(
    _MATRIX
)

_LOG.debug(
    "compatibility_matrix_loaded",
    extra={
        "entry_count": len(COMPATIBILITY_MATRIX),
        "event_write": str(EVENT_SCHEMA_VERSION),
        "runner_write": RUNNER_SCHEMA_VERSION,
        "runner_v3": RUNNER_SCHEMA_VERSION_V3,
        "runner_v4": RUNNER_SCHEMA_VERSION_V4,
        "runner_v5": RUNNER_SCHEMA_VERSION_V5,
        "runner_v6": RUNNER_SCHEMA_VERSION_V6,
        "runner_v7": RUNNER_SCHEMA_VERSION_V7,
        "runner_v8": RUNNER_SCHEMA_VERSION_V8,
        "runner_v9": RUNNER_SCHEMA_VERSION_V9,
        "runner_v10": RUNNER_SCHEMA_VERSION_V10,
        "runner_v11": RUNNER_SCHEMA_VERSION_V11,
        "runner_v12": RUNNER_SCHEMA_VERSION_V12,
        "runner_v13": RUNNER_SCHEMA_VERSION_V13,
        "runner_v14": RUNNER_SCHEMA_VERSION_V14,
        "runner_v15": RUNNER_SCHEMA_VERSION_V15,
        "runner_v16": RUNNER_SCHEMA_VERSION_V16,
        "runner_v17": RUNNER_SCHEMA_VERSION_V17,
        "runner_v18": RUNNER_SCHEMA_VERSION_V18,
        "runner_v19": RUNNER_SCHEMA_VERSION_V19,
        "runner_v20": RUNNER_SCHEMA_VERSION_V20,
        "runner_v21": RUNNER_SCHEMA_VERSION_V21,
        "runner_v22": RUNNER_SCHEMA_VERSION_V22,
        "planned_runner_v23": PLANNED_RUNNER_SCHEMA_VERSION_V23,
        "runner_v24": RUNNER_SCHEMA_VERSION_V24,
        "runner_v25": RUNNER_SCHEMA_VERSION_V25,
        "runner_v26": RUNNER_SCHEMA_VERSION_V26,
        "runner_v27": RUNNER_SCHEMA_VERSION_V27,
        "runner_v28": RUNNER_SCHEMA_VERSION_V28,
        "runner_v29": RUNNER_SCHEMA_VERSION_V29,
        "runner_v30": RUNNER_SCHEMA_VERSION_V30,
        "runner_v31": RUNNER_SCHEMA_VERSION_V31,
        "runner_v32": RUNNER_SCHEMA_VERSION_V32,
        "runner_v33": RUNNER_SCHEMA_VERSION_V33,
        "runner_v34": RUNNER_SCHEMA_VERSION_V34,
        "runner_v35": RUNNER_SCHEMA_VERSION_V35,
        "runner_v36": RUNNER_SCHEMA_VERSION_V36,
        "runner_v37": RUNNER_SCHEMA_VERSION_V37,
        "runner_v38": RUNNER_SCHEMA_VERSION_V38,
        "runner_v39": RUNNER_SCHEMA_VERSION_V39,
        "runner_v40": RUNNER_SCHEMA_VERSION_V40,
        "runner_v44": RUNNER_SCHEMA_VERSION_V44,
        "runner_v45": RUNNER_SCHEMA_VERSION_V45,
        "runner_v46": RUNNER_SCHEMA_VERSION_V46,
        "runner_v47": RUNNER_SCHEMA_VERSION_V47,
        "runner_v48": RUNNER_SCHEMA_VERSION_V48,
        "runner_v49": RUNNER_SCHEMA_VERSION_V49,
        "runner_v53": RUNNER_SCHEMA_VERSION_V53,
        "runner_v54": RUNNER_SCHEMA_VERSION_V54,
        "runner_v55": RUNNER_SCHEMA_VERSION_V55,
        "runner_v56": RUNNER_SCHEMA_VERSION_V56,
        "runner_v57": RUNNER_SCHEMA_VERSION_V57,
        "runner_v58": RUNNER_SCHEMA_VERSION_V58,
        "runner_v59": RUNNER_SCHEMA_VERSION_V59,
        "runner_v60": RUNNER_SCHEMA_VERSION_V60,
        "runner_v61": RUNNER_SCHEMA_VERSION_V61,
        "runner_v62": RUNNER_SCHEMA_VERSION_V62,
        "runner_v63": RUNNER_SCHEMA_VERSION_V63,
        "observer_protocol": OBSERVER_PROTOCOL_VERSION,
        "research_ui_mount": RESEARCH_UI_MOUNT,
        "alembic_head": ALEMBIC_HEAD_REVISION,
        "accepted_event_count": len(ACCEPTED_EVENT_SCHEMA_VERSIONS),
        "v3_flag_count": len(V3_CAPABILITY_FLAG_NAMES),
        "v4_flag_count": len(V4_CAPABILITY_FLAG_NAMES),
    },
)


def compatibility_entry(entry_id: str) -> CompatibilityEntry:
    """Return one matrix row; fail closed on unknown ids."""
    try:
        return COMPATIBILITY_MATRIX[entry_id]
    except KeyError as exc:
        _LOG.error(
            "compatibility_entry_unknown",
            extra={"entry_id": entry_id, "reason_code": "unknown_compatibility_id"},
        )
        raise KeyError(f"unknown_compatibility_id:{entry_id}") from exc


def list_compatibility_ids() -> tuple[str, ...]:
    """Stable ordered entry ids for docs and tests."""
    return tuple(sorted(COMPATIBILITY_MATRIX))

"""Verified retained science projections for ``observer-research-modes-v1``.

Only already-published immutable native artifacts are read.  Each projection
keeps a closed allowlist, never serializes proposition text, forecast values or
unrelated private ledger state, and refuses a boundary without a matching
``observer-evidence-anchor-v1`` proof.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

from infrastructure.logging import get_logger
from simulation.observer_evidence_anchor import (
    ObserverEvidenceAnchor,
    find_observer_evidence_anchor,
)
from simulation.observer_research_modes import (
    ObserverResearchAvailability,
    ObserverResearchFamily,
    ScienceDiffusionRow,
    ScienceHypothesisRow,
    ScienceModelRow,
    ScienceTheoryRow,
)

__all__ = [
    "ObserverResearchScience",
    "ScienceProjection",
    "normalize_native_digest",
]


_LOGGER = get_logger("api.observer_research_science")


class _HypothesisReader(Protocol):
    def read_snapshot(
        self, run_id: str, publication_id: str | None = None
    ) -> object: ...


class _DiffusionReader(Protocol):
    def read(
        self, run_id: str, publication_id: str | None = None
    ) -> object | None: ...


class _TheoryReader(Protocol):
    def read(
        self, run_id: str, publication_id: str | None = None
    ) -> object | None: ...


class _ModelsReader(Protocol):
    def read_snapshot(
        self, run_id: str, publication_id: str | None = None
    ) -> object | None: ...


class ResearchSourceIntegrityError(ValueError):
    """A present anchor or native artifact failed verification."""

    def __init__(self, code: str = "observer_research_source_invalid") -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class ScienceProjection:
    availability: ObserverResearchAvailability
    reason: str
    rows: tuple[object, ...]
    publication_id: str | None
    source_digest: str | None


def normalize_native_digest(value: object) -> str | None:
    if type(value) is not str:
        return None
    candidate = value.removeprefix("sha256:")
    if len(candidate) == 64 and all(ch in "0123456789abcdef" for ch in candidate):
        return candidate
    return None


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def _fingerprint(rows: tuple[object, ...]) -> str:
    payload = [
        {
            "kind": type(row).__name__,
            **{
                name: getattr(row, name)
                for name in getattr(row, "__dataclass_fields__", {})
            },
        }
        for row in rows
    ]
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _coverage_state(snapshot: Any) -> str:
    rows = getattr(snapshot, "coverage", ())
    states = {str(getattr(row, "state", getattr(row, "coverage", ""))) for row in rows}
    if not states:
        return "partial"
    if states & {"partial", "unavailable"}:
        return "partial"
    return "complete"


def _coverage_reason(snapshot: Any) -> str:
    return "source_partial" if _coverage_state(snapshot) == "partial" else "none"


def _anchor(
    root: Path | None,
    *,
    run_id: str,
    family: ObserverResearchFamily,
    boundary: int,
    publication_id: str | None,
    digest: str | None,
    predecessor_commit_hash: str | None,
) -> ObserverEvidenceAnchor:
    if root is None:
        raise _Unavailable("unprovable_as_of")
    if family is ObserverResearchFamily.SCIENCE_MODELS:
        try:
            anchor = find_observer_evidence_anchor(
                root, run_id, publication_id or ""
            )
        except ValueError as exc:
            raise ResearchSourceIntegrityError() from exc
    else:
        from simulation.observer_evidence_anchor import (
            read_observer_research_anchor,
        )

        try:
            anchor = read_observer_research_anchor(root, run_id, family, boundary)
        except ValueError as exc:
            raise ResearchSourceIntegrityError() from exc
    if anchor is None:
        raise _Unavailable("unprovable_as_of")
    if (
        anchor.run_id != run_id
        or anchor.boundary_tick != boundary
        or (publication_id is not None and anchor.publication_id != publication_id)
        or (digest is not None and anchor.publication_digest != digest)
        or anchor.predecessor_commit_hash != predecessor_commit_hash
    ):
        _LOGGER.warning(
            "observer_research_anchor_mismatch family=%s run_match=%s "
            "boundary_match=%s publication_match=%s digest_match=%s "
            "predecessor_match=%s",
            family.value,
            anchor.run_id == run_id,
            anchor.boundary_tick == boundary,
            publication_id is None or anchor.publication_id == publication_id,
            digest is None or anchor.publication_digest == digest,
            anchor.predecessor_commit_hash == predecessor_commit_hash,
        )
        raise ResearchSourceIntegrityError()
    return anchor


class _Unavailable(ValueError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _hypothesis_rows(
    snapshot: Any, accepted_locations: frozenset[str]
) -> tuple[ScienceHypothesisRow, ...]:
    coverage_rows = tuple(getattr(snapshot, "coverage", ()))
    latest_window = max(
        (int(getattr(row, "window_index", 0)) for row in coverage_rows),
        default=0,
    )
    seen: set[str] = set()
    rows: list[ScienceHypothesisRow] = []
    for record in sorted(
        getattr(snapshot, "hypotheses", ()),
        key=lambda item: (item.window_index, item.hypothesis_token),
    ):
        if int(record.window_index) != latest_window or record.hypothesis_token in seen:
            continue
        seen.add(record.hypothesis_token)
        declared: str | None = None
        for key, value in record.condition_pairs:
            if key == "location" and value in accepted_locations:
                declared = value
                break
        rows.append(
            ScienceHypothesisRow(
                row_id=record.hypothesis_token,
                hypothesis_token=record.hypothesis_token,
                status=record.status,
                window_index=int(record.window_index),
                declared_location_id=declared,
                coverage=str(record.coverage),
            )
        )
    return tuple(sorted(rows, key=lambda row: row.row_id))


def _model_rows(snapshot: Any) -> tuple[ScienceModelRow, ...]:
    rows = tuple(
        ScienceModelRow(
            row_id=f"{record.owner_token}:{record.model_token}",
            owner_token=record.owner_token,
            model_token=record.model_token,
            lifecycle=record.lifecycle,
        )
        for record in sorted(
            getattr(snapshot, "models", ()),
            key=lambda item: (item.owner_token, item.model_token),
        )
    )
    return rows


def _diffusion_rows(snapshot: Any) -> tuple[ScienceDiffusionRow, ...]:
    rows: list[ScienceDiffusionRow] = []
    for record in getattr(snapshot, "transmissions", ()):
        source = record.from_version_key or record.occurrence_key
        target = record.to_version_key or record.recipient_owner_key
        if not source or not target:
            continue
        rows.append(
            ScienceDiffusionRow(
                row_id=f"transmission:{record.row_key}",
                source_ref=source,
                target_ref=target,
                stage=record.stage,
                transformation="transmission",
                confirmation_boundary=int(record.confirmation_boundary),
                coverage="partial" if record.exclusions else "complete",
            )
        )
    for record in getattr(snapshot, "changes", ()):
        source = record.from_version_key
        target = record.to_version_key
        if not source or not target:
            continue
        rows.append(
            ScienceDiffusionRow(
                row_id=f"change:{record.row_key}",
                source_ref=source,
                target_ref=target,
                stage=record.kind,
                transformation=record.kind,
                confirmation_boundary=int(record.confirmation_boundary),
                coverage="partial" if record.changed_fields else "complete",
            )
        )
    return tuple(sorted(rows, key=lambda row: row.row_id))


def _field_map(record: Any) -> dict[str, object]:
    return {str(key): value for key, value in getattr(record, "fields", ())}


def _theory_rows(snapshot: Any) -> tuple[ScienceTheoryRow, ...]:
    rows: list[ScienceTheoryRow] = []
    for section in ("support", "citations"):
        for record in getattr(snapshot, section, ()):
            fields = _field_map(record)
            support_type = str(fields.get("support_type", section))
            stance_raw = fields.get("stance", fields.get("polarity"))
            supporter_raw = fields.get(
                "supporter_token",
                fields.get("owner_token", fields.get("citation_token")),
            )
            stance = None if stance_raw is None else str(stance_raw)
            supporter = None if supporter_raw is None else str(supporter_raw)
            rows.append(
                ScienceTheoryRow(
                    row_id=f"{section}:{record.row_key}",
                    theory_ref=str(record.theory_id),
                    support_type=support_type,
                    stance=stance,
                    supporter_ref=supporter,
                    window_start=int(record.window_start),
                    window_end=int(record.window_end),
                    coverage="complete",
                )
            )
    return tuple(sorted(rows, key=lambda row: row.row_id))


class ObserverResearchScience:
    """Read one retained science family at an exact proved boundary."""

    __slots__ = ("_anchors", "_readers")

    def __init__(
        self,
        *,
        hypotheses_reader: object | None,
        models_reader: object | None,
        diffusion_reader: object | None,
        theories_reader: object | None,
        anchor_roots: dict[ObserverResearchFamily, Path | None],
    ) -> None:
        self._readers = {
            ObserverResearchFamily.SCIENCE_HYPOTHESES: hypotheses_reader,
            ObserverResearchFamily.SCIENCE_MODELS: models_reader,
            ObserverResearchFamily.SCIENCE_DIFFUSION: diffusion_reader,
            ObserverResearchFamily.SCIENCE_THEORIES: theories_reader,
        }
        self._anchors = anchor_roots

    def read(
        self,
        family: ObserverResearchFamily,
        *,
        run_id: str,
        boundary: int,
        accepted_locations: frozenset[str],
        predecessor_commit_hash: str | None,
    ) -> ScienceProjection:
        if family not in self._readers:
            raise ValueError("observer_research_family_invalid")
        reader = self._readers[family]
        if reader is None:
            return ScienceProjection(
                availability=ObserverResearchAvailability.DISABLED,
                reason="source_unconfigured",
                rows=(),
                publication_id=None,
                source_digest=None,
            )
        root = self._anchors.get(family)
        publication_id: str | None = None
        try:
            if family is ObserverResearchFamily.SCIENCE_MODELS:
                publication_id = f"spub-{boundary:010d}"
            else:
                if root is None:
                    raise _Unavailable("unprovable_as_of")
                from simulation.observer_evidence_anchor import (
                    read_observer_research_anchor,
                )

                try:
                    anchor = read_observer_research_anchor(
                        root, run_id, family, boundary
                    )
                except ValueError as exc:
                    raise ResearchSourceIntegrityError() from exc
                if anchor is None:
                    raise _Unavailable("unprovable_as_of")
                publication_id = anchor.publication_id
            snapshot = self._read(
                reader, family, run_id, boundary, publication_id
            )
            if snapshot is None:
                return ScienceProjection(
                    availability=ObserverResearchAvailability.NOT_CAPTURED,
                    reason="source_missing",
                    rows=(),
                    publication_id=None,
                    source_digest=None,
                )
            if family is not ObserverResearchFamily.SCIENCE_MODELS:
                publication_id = self._publication_id(family, snapshot, boundary)
            digest = self._digest(family, snapshot)
            anchor = _anchor(
                root,
                run_id=run_id,
                family=family,
                boundary=boundary,
                publication_id=publication_id,
                digest=digest,
                predecessor_commit_hash=predecessor_commit_hash,
            )
            rows: tuple[object, ...]
            if family is ObserverResearchFamily.SCIENCE_HYPOTHESES:
                rows = _hypothesis_rows(snapshot, accepted_locations)
            elif family is ObserverResearchFamily.SCIENCE_MODELS:
                rows = _model_rows(snapshot)
            elif family is ObserverResearchFamily.SCIENCE_DIFFUSION:
                rows = _diffusion_rows(snapshot)
            else:
                rows = _theory_rows(snapshot)
        except _Unavailable as exc:
            return ScienceProjection(
                availability=ObserverResearchAvailability.BOUNDARY_UNAVAILABLE,
                reason=exc.reason,
                rows=(),
                publication_id=None,
                source_digest=None,
            )
        except ResearchSourceIntegrityError:
            raise
        except (ValueError, TypeError) as exc:
            if isinstance(exc, (ResearchSourceIntegrityError,)):
                raise
            _LOGGER.warning(
                "observer_research_read_failed family=%s error_type=%s reason=%s",
                family.value,
                type(exc).__name__,
                str(exc),
            )
            raise ResearchSourceIntegrityError() from exc
        if family is ObserverResearchFamily.SCIENCE_MODELS:
            coverage = str(getattr(snapshot, "coverage_status", "partial"))
        else:
            coverage = _coverage_state(snapshot)
        return ScienceProjection(
            availability=(
                ObserverResearchAvailability.PARTIAL
                if coverage == "partial"
                else ObserverResearchAvailability.AVAILABLE
            ),
            reason=(
                "source_partial" if coverage == "partial" else "none"
            ),
            rows=rows,
            publication_id=anchor.publication_id,
            source_digest=anchor.publication_digest,
        )

    def _read(
        self,
        reader: object,
        family: ObserverResearchFamily,
        run_id: str,
        boundary: int,
        publication_id: str | None,
    ) -> object | None:
        if family is ObserverResearchFamily.SCIENCE_HYPOTHESES:
            snapshot = cast(
                object,
                reader.read_snapshot(  # type: ignore[attr-defined]
                    run_id, publication_id
                ),
            )
            if getattr(snapshot, "publication_id", ""):
                return snapshot
            return None
        if family is ObserverResearchFamily.SCIENCE_MODELS:
            selected = publication_id or f"spub-{boundary:010d}"
            return cast(
                object | None,
                reader.read_snapshot(  # type: ignore[attr-defined]
                    run_id, selected
                ),
            )
        return cast(
            object | None,
            reader.read(run_id, publication_id),  # type: ignore[attr-defined]
        )

    @staticmethod
    def _publication_id(
        family: ObserverResearchFamily, snapshot: Any, boundary: int
    ) -> str | None:
        if family is ObserverResearchFamily.SCIENCE_MODELS:
            return f"spub-{boundary:010d}"
        value = getattr(snapshot, "publication_id", None)
        return None if value in (None, "") else str(value)

    @staticmethod
    def _digest(family: ObserverResearchFamily, snapshot: Any) -> str | None:
        if family is ObserverResearchFamily.SCIENCE_HYPOTHESES:
            return normalize_native_digest(getattr(snapshot, "internal_digest", None))
        if family is ObserverResearchFamily.SCIENCE_MODELS:
            from simulation.scientific_models_codec import (
                scientific_models_snapshot_digest,
            )

            return scientific_models_snapshot_digest(snapshot)
        if family is ObserverResearchFamily.SCIENCE_DIFFUSION:
            from simulation.science_diffusion_codec import science_diffusion_digest

            return science_diffusion_digest(snapshot)
        from simulation.competing_theories_codec import competing_theories_digest

        return competing_theories_digest(snapshot)


def find_existing_model_anchor(
    root: Path | None, run_id: str, publication_id: str
) -> ObserverEvidenceAnchor | None:
    """Compatibility helper for the existing model publication anchor."""

    if root is None:
        return None
    return find_observer_evidence_anchor(root, run_id, publication_id)

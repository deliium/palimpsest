"""Atomic bounded filesystem store for the observer economy evidence sidecar.

One canonical wrapper ``{revision, evidence}`` lives under a validated run
directory. The stored revision is the SHA-256 of the canonical evidence bytes
and is checked independently on read. This is integrity within a trusted store,
not an authentication signature.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Final, cast

from simulation.observer_economy_evidence import (
    OBSERVER_ECONOMY_EVIDENCE_SCHEMA,
    OBSERVER_ECONOMY_MAX_BYTES,
    OBSERVER_ECONOMY_MAX_WINDOWS,
    ObserverEconomyCoverage,
    ObserverEconomyCreditRow,
    ObserverEconomyEvidence,
    ObserverEconomyFamily,
    ObserverEconomyInequalityRow,
    ObserverEconomyLane,
    ObserverEconomyMarketRow,
    ObserverEconomyProductionChainEdge,
    ObserverEconomyProductionChainRow,
    ObserverEconomyProductionSiteRow,
    ObserverEconomyRead,
    ObserverEconomyReason,
    ObserverEconomyResourceActivityRow,
    ObserverEconomyResourceMovementRow,
    ObserverEconomySelector,
    ObserverEconomySourceAnchor,
    ObserverEconomySupplyDependencyRow,
    ObserverEconomyTradeRow,
    ObserverEconomyWindow,
)

__all__ = [
    "FilesystemObserverEconomyEvidenceReader",
    "FilesystemObserverEconomyEvidenceWriter",
    "create_observer_economy_publisher",
    "create_observer_economy_reader",
]

_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_EVIDENCE_FILE: Final[str] = "evidence.json"
_WRAPPER_KEYS: Final[frozenset[str]] = frozenset({"revision", "evidence"})
_EVIDENCE_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "run_id",
        "boundary_tick",
        "predecessor_commit_hash",
        "source_window_ticks",
        "sources",
        "windows",
    }
)
_SOURCE_KEYS: Final[frozenset[str]] = frozenset(
    {"source_family", "policy", "digest"}
)
_WINDOW_KEYS: Final[frozenset[str]] = frozenset(
    {
        "window_index",
        "start_tick",
        "end_tick",
        "terminal_partial",
        "lanes",
        "selectors",
    }
)
_LANE_KEYS: Final[frozenset[str]] = frozenset(
    {"family", "coverage", "reason", "rows"}
)
_SELECTOR_KEYS: Final[frozenset[str]] = frozenset({"key", "label"})

_ROW_KEYS: Final[dict[str, frozenset[str]]] = {
    "trade_corridor": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "from_location_id",
            "to_location_id",
            "corridor_id",
            "transfer_count",
            "flow_counts",
        }
    ),
    "resource_movement": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "selector_keys",
            "origin_location_id",
            "destination_location_id",
            "observed_item_count",
        }
    ),
    "resource_activity": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "selector_keys",
            "location_id",
            "activity",
            "observed_item_count",
        }
    ),
    "supply_dependency": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "from_kind",
            "from_token",
            "to_kind",
            "to_token",
            "edge_kind",
            "recipe_id",
            "observed_count",
            "completed_count",
            "share_milli",
            "created_elsewhere_count",
            "filter_keys",
        }
    ),
    "production_site": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "location_id",
            "recipe_id",
            "action",
            "output_label",
            "attempts",
            "completions",
            "filter_keys",
        }
    ),
    "production_chain": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "chain_id",
            "depth",
            "completed_count",
            "edges",
            "filter_keys",
        }
    ),
    "market_venue": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "venue_id",
            "location_id",
            "status",
            "market_like",
            "exchange_count",
            "proposal_count",
            "recurrence_milli",
        }
    ),
    "credit_relationship": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "relationship_id",
            "owner_token",
            "counterparty_token",
            "direction",
            "status",
            "principal_kind",
            "principal_quantity",
            "repayment_kind",
            "repayment_quantity",
            "due_tick",
        }
    ),
    "inequality_dimension": frozenset(
        {
            "row_type",
            "row_id",
            "window_index",
            "coverage",
            "dimension",
            "measure",
            "source_window_tick",
            "observed_owner_count",
            "total_owner_count",
            "p25",
            "median",
            "p75",
            "gini_milli",
            "theil_t_milli",
            "atkinson_milli",
            "top_share_milli",
            "availability",
        }
    ),
}
_CHAIN_EDGE_KEYS: Final[frozenset[str]] = frozenset(
    {
        "edge_token",
        "recipe_id",
        "edge_kind",
        "from_kind",
        "from_token",
        "to_kind",
        "to_token",
    }
)


def _run_dir(root: Path, run_id: str) -> Path:
    if type(run_id) is not str or _RUN_RE.fullmatch(run_id) is None:
        raise ValueError("observer_economy_run_id")
    return Path(root) / run_id


def _evidence_path(root: Path, run_id: str) -> Path:
    return _run_dir(root, run_id) / _EVIDENCE_FILE


def _parse_enum(value: object, enum_type: type[object], code: str) -> object:
    if type(value) is not str:
        raise ValueError(code)
    try:
        return enum_type(value)  # type: ignore[call-arg]
    except ValueError as exc:
        raise ValueError(code) from exc


def _count(payload: dict[str, object], name: str) -> int:
    value = payload[name]
    if isinstance(value, bool) or type(value) is not int or value < 0:
        raise ValueError("observer_economy_evidence_corrupt")
    return value


def _optional_count(payload: dict[str, object], name: str) -> int | None:
    value = payload[name]
    if value is None:
        return None
    if isinstance(value, bool) or type(value) is not int or value < 0:
        raise ValueError("observer_economy_evidence_corrupt")
    return value


def _text(payload: dict[str, object], name: str) -> str:
    value = payload[name]
    if type(value) is not str:
        raise ValueError("observer_economy_evidence_corrupt")
    return value


def _optional_text(payload: dict[str, object], name: str) -> str | None:
    value = payload[name]
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError("observer_economy_evidence_corrupt")
    return value


def _exact(payload: object, keys: frozenset[str]) -> dict[str, object]:
    if type(payload) is not dict or set(payload) != keys:
        raise ValueError("observer_economy_evidence_corrupt")
    return cast(dict[str, object], payload)


def _text_list(payload: dict[str, object], name: str) -> tuple[str, ...]:
    value = payload[name]
    if type(value) is not list:
        raise ValueError("observer_economy_evidence_corrupt")
    items: list[str] = []
    for item in value:
        if type(item) is not str:
            raise ValueError("observer_economy_evidence_corrupt")
        items.append(item)
    return tuple(items)


def _decode_chain_edge(raw: object) -> ObserverEconomyProductionChainEdge:
    edge = _exact(raw, _CHAIN_EDGE_KEYS)
    return ObserverEconomyProductionChainEdge(
        edge_token=_text(edge, "edge_token"),
        recipe_id=_text(edge, "recipe_id"),
        edge_kind=_text(edge, "edge_kind"),
        from_kind=_text(edge, "from_kind"),
        from_token=_text(edge, "from_token"),
        to_kind=_text(edge, "to_kind"),
        to_token=_text(edge, "to_token"),
    )


def _decode_row(item: object) -> Any:
    if type(item) is not dict:
        raise ValueError("observer_economy_evidence_corrupt")
    discriminator = item.get("row_type")
    if type(discriminator) is not str or discriminator not in _ROW_KEYS:
        raise ValueError("observer_economy_evidence_corrupt")
    data = _exact(item, _ROW_KEYS[discriminator])
    coverage = _parse_enum(
        data["coverage"], ObserverEconomyCoverage, "observer_economy_evidence_corrupt"
    )
    row_id = _text(data, "row_id")
    window_index = _count(data, "window_index")
    if discriminator == "trade_corridor":
        raw_counts = data["flow_counts"]
        if type(raw_counts) is not list:
            raise ValueError("observer_economy_evidence_corrupt")
        pairs: list[tuple[str, int]] = []
        for pair in raw_counts:
            if type(pair) is not list or len(pair) != 2:
                raise ValueError("observer_economy_evidence_corrupt")
            name, count = pair
            if type(name) is not str or type(count) is not int:
                raise ValueError("observer_economy_evidence_corrupt")
            pairs.append((name, count))
        return ObserverEconomyTradeRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            from_location_id=_text(data, "from_location_id"),
            to_location_id=_text(data, "to_location_id"),
            corridor_id=_text(data, "corridor_id"),
            transfer_count=_count(data, "transfer_count"),
            flow_counts=tuple(pairs),
        )
    if discriminator == "resource_movement":
        return ObserverEconomyResourceMovementRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            selector_keys=_text_list(data, "selector_keys"),
            origin_location_id=_optional_text(data, "origin_location_id"),
            destination_location_id=_optional_text(data, "destination_location_id"),
            observed_item_count=_count(data, "observed_item_count"),
        )
    if discriminator == "resource_activity":
        return ObserverEconomyResourceActivityRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            selector_keys=_text_list(data, "selector_keys"),
            location_id=_optional_text(data, "location_id"),
            activity=_text(data, "activity"),
            observed_item_count=_count(data, "observed_item_count"),
        )
    if discriminator == "supply_dependency":
        return ObserverEconomySupplyDependencyRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            from_kind=_text(data, "from_kind"),
            from_token=_text(data, "from_token"),
            to_kind=_text(data, "to_kind"),
            to_token=_text(data, "to_token"),
            edge_kind=_text(data, "edge_kind"),
            recipe_id=_text(data, "recipe_id"),
            observed_count=_count(data, "observed_count"),
            completed_count=_count(data, "completed_count"),
            share_milli=_count(data, "share_milli"),
            created_elsewhere_count=_count(data, "created_elsewhere_count"),
            filter_keys=_text_list(data, "filter_keys"),
        )
    if discriminator == "production_site":
        return ObserverEconomyProductionSiteRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            location_id=_optional_text(data, "location_id"),
            recipe_id=_text(data, "recipe_id"),
            action=_text(data, "action"),
            output_label=_text(data, "output_label"),
            attempts=_count(data, "attempts"),
            completions=_count(data, "completions"),
            filter_keys=_text_list(data, "filter_keys"),
        )
    if discriminator == "production_chain":
        raw_edges = data["edges"]
        if type(raw_edges) is not list:
            raise ValueError("observer_economy_evidence_corrupt")
        return ObserverEconomyProductionChainRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            chain_id=_text(data, "chain_id"),
            depth=_count(data, "depth"),
            completed_count=_count(data, "completed_count"),
            edges=tuple(_decode_chain_edge(raw) for raw in raw_edges),
            filter_keys=_text_list(data, "filter_keys"),
        )
    if discriminator == "market_venue":
        market_like = data["market_like"]
        if type(market_like) is not bool:
            raise ValueError("observer_economy_evidence_corrupt")
        return ObserverEconomyMarketRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            venue_id=_text(data, "venue_id"),
            location_id=_optional_text(data, "location_id"),
            status=_text(data, "status"),
            market_like=market_like,
            exchange_count=_count(data, "exchange_count"),
            proposal_count=_count(data, "proposal_count"),
            recurrence_milli=_count(data, "recurrence_milli"),
        )
    if discriminator == "credit_relationship":
        return ObserverEconomyCreditRow(
            row_id=row_id,
            window_index=window_index,
            coverage=coverage,  # type: ignore[arg-type]
            relationship_id=_text(data, "relationship_id"),
            owner_token=_text(data, "owner_token"),
            counterparty_token=_text(data, "counterparty_token"),
            direction=_text(data, "direction"),
            status=_text(data, "status"),
            principal_kind=_text(data, "principal_kind"),
            principal_quantity=_count(data, "principal_quantity"),
            repayment_kind=_text(data, "repayment_kind"),
            repayment_quantity=_count(data, "repayment_quantity"),
            due_tick=_optional_count(data, "due_tick"),
        )
    return ObserverEconomyInequalityRow(
        row_id=row_id,
        window_index=window_index,
        coverage=coverage,  # type: ignore[arg-type]
        dimension=_text(data, "dimension"),
        measure=_text(data, "measure"),
        source_window_tick=_count(data, "source_window_tick"),
        observed_owner_count=_count(data, "observed_owner_count"),
        total_owner_count=_count(data, "total_owner_count"),
        p25=_optional_count(data, "p25"),
        median=_optional_count(data, "median"),
        p75=_optional_count(data, "p75"),
        gini_milli=_optional_count(data, "gini_milli"),
        theil_t_milli=_optional_count(data, "theil_t_milli"),
        atkinson_milli=_optional_count(data, "atkinson_milli"),
        top_share_milli=_optional_count(data, "top_share_milli"),
        availability=_text(data, "availability"),
    )


def _decode_evidence(payload: object) -> ObserverEconomyEvidence:
    data = _exact(payload, _EVIDENCE_KEYS)
    schema = _text(data, "schema_version")
    if schema != OBSERVER_ECONOMY_EVIDENCE_SCHEMA:
        raise ValueError("observer_economy_evidence_corrupt")
    raw_sources = data["sources"]
    if type(raw_sources) is not list:
        raise ValueError("observer_economy_evidence_corrupt")
    sources: list[ObserverEconomySourceAnchor] = []
    for raw in raw_sources:
        source = _exact(raw, _SOURCE_KEYS)
        sources.append(
            ObserverEconomySourceAnchor(
                source_family=cast(
                    ObserverEconomyFamily,
                    _parse_enum(
                        source["source_family"],
                        ObserverEconomyFamily,
                        "observer_economy_evidence_corrupt",
                    ),
                ),
                policy=_text(source, "policy"),
                digest=_text(source, "digest"),
            )
        )
    raw_windows = data["windows"]
    if type(raw_windows) is not list:
        raise ValueError("observer_economy_evidence_corrupt")
    windows: list[ObserverEconomyWindow] = []
    for raw in raw_windows:
        window = _exact(raw, _WINDOW_KEYS)
        terminal = window["terminal_partial"]
        if type(terminal) is not bool:
            raise ValueError("observer_economy_evidence_corrupt")
        raw_lanes = window["lanes"]
        if type(raw_lanes) is not list:
            raise ValueError("observer_economy_evidence_corrupt")
        lanes: list[ObserverEconomyLane] = []
        for raw_lane in raw_lanes:
            lane = _exact(raw_lane, _LANE_KEYS)
            raw_rows = lane["rows"]
            if type(raw_rows) is not list:
                raise ValueError("observer_economy_evidence_corrupt")
            lanes.append(
                ObserverEconomyLane(
                    family=cast(
                        ObserverEconomyFamily,
                        _parse_enum(
                            lane["family"],
                            ObserverEconomyFamily,
                            "observer_economy_evidence_corrupt",
                        ),
                    ),
                    coverage=cast(
                        ObserverEconomyCoverage,
                        _parse_enum(
                            lane["coverage"],
                            ObserverEconomyCoverage,
                            "observer_economy_evidence_corrupt",
                        ),
                    ),
                    reason=cast(
                        ObserverEconomyReason,
                        _parse_enum(
                            lane["reason"],
                            ObserverEconomyReason,
                            "observer_economy_evidence_corrupt",
                        ),
                    ),
                    rows=tuple(_decode_row(row) for row in raw_rows),
                )
            )
        raw_selectors = window["selectors"]
        if type(raw_selectors) is not list:
            raise ValueError("observer_economy_evidence_corrupt")
        selectors: list[ObserverEconomySelector] = []
        for raw_selector in raw_selectors:
            selector = _exact(raw_selector, _SELECTOR_KEYS)
            selectors.append(
                ObserverEconomySelector(
                    key=_text(selector, "key"),
                    label=_text(selector, "label"),
                )
            )
        windows.append(
            ObserverEconomyWindow(
                window_index=_count(window, "window_index"),
                start_tick=_count(window, "start_tick"),
                end_tick=_count(window, "end_tick"),
                terminal_partial=terminal,
                lanes=tuple(lanes),
                selectors=tuple(selectors),
            )
        )
    return ObserverEconomyEvidence(
        schema_version=schema,
        run_id=_text(data, "run_id"),
        boundary_tick=_count(data, "boundary_tick"),
        predecessor_commit_hash=_text(data, "predecessor_commit_hash"),
        source_window_ticks=_count(data, "source_window_ticks"),
        sources=tuple(sources),
        windows=tuple(windows),
    )


def _decode_wrapper(payload: bytes) -> ObserverEconomyRead:
    if len(payload) > OBSERVER_ECONOMY_MAX_BYTES + 1:
        raise ValueError("observer_economy_evidence_oversize")
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("observer_economy_evidence_corrupt") from exc
    wrapper = _exact(data, _WRAPPER_KEYS)
    revision = _text(wrapper, "revision")
    evidence = _decode_evidence(wrapper["evidence"])
    read = ObserverEconomyRead(evidence=evidence, revision=revision)
    if len(evidence.windows) > OBSERVER_ECONOMY_MAX_WINDOWS:
        raise ValueError("observer_economy_evidence_windows")
    if payload != _canonical_wrapper(evidence):
        raise ValueError("observer_economy_evidence_noncanonical")
    return read


def _canonical_wrapper(evidence: ObserverEconomyEvidence) -> bytes:
    return json.dumps(
        {"revision": evidence.digest(), "evidence": evidence.payload()},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


class FilesystemObserverEconomyEvidenceWriter:
    """Publish one immutable evidence revision without clobbering."""

    def __init__(self, root: Path | str) -> None:
        if not str(root):
            raise ValueError("observer_economy_root")
        self._root = Path(root)

    def publish(self, evidence: ObserverEconomyEvidence) -> str:
        if type(evidence) is not ObserverEconomyEvidence:
            raise TypeError("evidence must be ObserverEconomyEvidence")
        bounded = evidence.with_publication_cap()
        content = _canonical_wrapper(bounded)
        if len(content) > OBSERVER_ECONOMY_MAX_BYTES:
            raise ValueError("observer_economy_evidence_oversize")
        path = _evidence_path(self._root, bounded.run_id)
        run_dir = path.parent
        if run_dir.is_symlink():
            raise ValueError("observer_economy_path_invalid")
        if path.is_symlink():
            raise ValueError("observer_economy_path_invalid")
        if path.exists():
            existing = path.read_bytes()
            if existing == content:
                return bounded.digest()
            raise ValueError("observer_economy_evidence_conflict")
        run_dir.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=run_dir, suffix=".tmp")
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o644)
            try:
                os.link(temporary, path)
            except FileExistsError:
                if path.read_bytes() != content:
                    raise ValueError(
                        "observer_economy_evidence_conflict"
                    ) from None
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
        return bounded.digest()


class FilesystemObserverEconomyEvidenceReader:
    """Read and independently verify one retained evidence revision."""

    def __init__(self, root: Path | str) -> None:
        if not str(root):
            raise ValueError("observer_economy_root")
        self._root = Path(root)

    def read(self, run_id: str) -> ObserverEconomyRead | None:
        directory = _run_dir(self._root, run_id)
        if directory.is_symlink() or not directory.is_dir():
            return None
        path = directory / _EVIDENCE_FILE
        if path.is_symlink() or not path.is_file():
            return None
        try:
            payload = path.read_bytes()
        except OSError as exc:
            raise ValueError("observer_economy_evidence_unreadable") from exc
        if len(payload) > OBSERVER_ECONOMY_MAX_BYTES + 1:
            raise ValueError("observer_economy_evidence_oversize")
        read = _decode_wrapper(payload)
        if read.evidence.run_id != run_id:
            raise ValueError("observer_economy_evidence_run_id")
        if len(read.evidence.canonical_bytes()) > OBSERVER_ECONOMY_MAX_BYTES:
            raise ValueError("observer_economy_evidence_oversize")
        return read


def create_observer_economy_reader(
    root: Path | str,
) -> FilesystemObserverEconomyEvidenceReader:
    return FilesystemObserverEconomyEvidenceReader(root)


def create_observer_economy_publisher(
    root: Path | str,
) -> FilesystemObserverEconomyEvidenceWriter:
    return FilesystemObserverEconomyEvidenceWriter(root)

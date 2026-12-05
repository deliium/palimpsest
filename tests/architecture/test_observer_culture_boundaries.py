"""Architecture guards for the culture-and-knowledge observer seam."""

from __future__ import annotations

from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_CULTURE_API = _SRC / "api" / "observer_culture_service.py"
_CULTURE_ROUTE = _SRC / "api" / "routes" / "observer_culture.py"


def test_api_culture_reads_contracts_and_store_not_producers() -> None:
    text = _CULTURE_API.read_text(encoding="utf-8")
    assert "experiments" not in text
    assert "analysis." not in text
    assert "observer_culture_knowledge_filesystem" in text
    assert "observer_culture_knowledge import" in text
    assert "publish(" not in text


def test_culture_route_exposes_no_write_or_producer_path() -> None:
    text = _CULTURE_ROUTE.read_text(encoding="utf-8")
    assert "experiments" not in text
    assert "analysis." not in text
    assert "publish" not in text
    assert "CultureKnowledgeReadPort" not in text

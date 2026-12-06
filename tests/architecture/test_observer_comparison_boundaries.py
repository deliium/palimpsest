"""Architecture guards for the observer comparison seam."""

from __future__ import annotations

from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"


def test_simulation_contract_is_neutral() -> None:
    text = (_SRC / "simulation" / "observer_comparison.py").read_text(encoding="utf-8")
    for forbidden in (
        "from analysis",
        "import analysis",
        "from experiments",
        "from persistence",
        "from api",
        "import fastapi",
        "sqlalchemy",
    ):
        assert forbidden not in text


def test_producer_never_imports_api_or_persistence() -> None:
    text = (_SRC / "experiments" / "observer_comparison_publication.py").read_text(
        encoding="utf-8"
    )
    assert "from api" not in text
    assert "from persistence" not in text
    assert "from simulation.observer_comparison import" in text


def test_api_reads_store_and_contract_not_producers() -> None:
    service = (_SRC / "api" / "observer_comparison_service.py").read_text(
        encoding="utf-8"
    )
    route = (_SRC / "api" / "routes" / "observer_comparison.py").read_text(
        encoding="utf-8"
    )
    for text in (service, route):
        assert "from experiments" not in text
        assert "from analysis" not in text
        assert "publish(" not in text
    assert "observer_comparison" in service
    assert "require_http_capability" in route


def test_filesystem_store_has_no_analysis_or_producer_import() -> None:
    text = (_SRC / "persistence" / "observer_comparison_filesystem.py").read_text(
        encoding="utf-8"
    )
    assert "from analysis" not in text
    assert "from experiments" not in text
    assert "from api" not in text
    assert "decode_comparison_snapshot" in text

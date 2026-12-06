"""Immutable V4-65 artifacts, verification, and interrupted-slot resume."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_runner.causal_intervention_composition import (
    freeze_causal_payload,
    inspect_causal_study,
    resume_causal_study,
    run_causal_study,
    verify_causal_study,
)
from research_runner.causal_intervention_store import (
    CausalStoreIntegrityError,
    CausalStudyStore,
)
from world.artifacts import marks_sha256

pytestmark = pytest.mark.unit

_MARKS = ("causal_record_alpha", "causal_record_beta", "causal_record_gamma")


def _payload() -> dict[str, object]:
    return {
        "schema": "causal-intervention-spec-v1",
        "preset_id": "record-change@1",
        "seeds": [23, 47],
        "arms": [
            {"arm_id": "control", "label_code": "CONTROL", "payload": None},
            {
                "arm_id": "change",
                "label_code": "CHANGE",
                "payload": {
                    "kind": "replace_record_marks",
                    "artifact_id": "record-source",
                    "expected_marks_sha256": marks_sha256(_MARKS),
                    "replacement_marks": ["causal_alt_one"],
                },
            },
        ],
    }


def test_store_layout_and_tamper_evident_verification(tmp_path: Path) -> None:
    prepared = freeze_causal_payload(
        json.dumps(_payload()).encode(), code_revision="abcdef0"
    )
    digest, report = run_causal_study(
        prepared, artifact_root=tmp_path
    )
    assert report["status_counts"] == {"completed": 4}
    ensemble_id = prepared.manifest.ensemble_digest
    store = CausalStudyStore(tmp_path / ensemble_id)
    assert (store.root / "ensemble.json").exists()
    assert (store.root / "reports" / f"{digest}.json").exists()
    verify = verify_causal_study(
        artifact_root=tmp_path, ensemble_id=ensemble_id
    )
    assert verify["status"] == "verified"

    completion = next((store.root / "branches").glob("*/completion.json"))
    document = json.loads(completion.read_text())
    document["endpoint"]["value"] = 99.0
    completion.write_text(json.dumps(document))
    with pytest.raises(CausalStoreIntegrityError):
        verify_causal_study(artifact_root=tmp_path, ensemble_id=ensemble_id)


def test_resume_reexecutes_only_missing_assignment(tmp_path: Path) -> None:
    payload = _payload()
    payload["seeds"] = [23]
    prepared = freeze_causal_payload(
        json.dumps(payload).encode(), code_revision="abcdef0"
    )
    ensemble_id = prepared.manifest.ensemble_digest
    run_causal_study(prepared, artifact_root=tmp_path)
    store = CausalStudyStore(tmp_path / ensemble_id)
    removed = None
    for path in (store.root / "branches").iterdir():
        if path.is_dir():
            removed = path
            break
    assert removed is not None
    for child in removed.iterdir():
        child.unlink()
    removed.rmdir()
    before = inspect_causal_study(
        artifact_root=tmp_path, ensemble_id=ensemble_id
    )
    assert before["missing_assignment_ids"]
    resumed_digest, resumed = resume_causal_study(
        artifact_root=tmp_path, ensemble_id=ensemble_id
    )
    assert resumed_digest
    assert resumed["status_counts"] == {"completed": 2}
    after = inspect_causal_study(
        artifact_root=tmp_path, ensemble_id=ensemble_id
    )
    assert after["missing_assignment_ids"] == []

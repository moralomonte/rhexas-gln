"""Unit tests for the continuous theorem verification grinder (`rhexas_gln.grinder`)."""

from __future__ import annotations

import json
from pathlib import Path

from rhexas_gln.grinder import (
    _find_challenge_slice,
    _load_completed_theorems,
    _slugify_submitter,
)


def test_slugify_submitter() -> None:
    assert _slugify_submitter("Esteban MoraLomonte") == "moralomonte"
    assert _slugify_submitter("Alice Dev!") == "alice_dev"


def test_load_completed_theorems_and_diagnostics(tmp_path: Path) -> None:
    receipts = tmp_path / "receipts"
    diags = receipts / "diagnostics"
    receipts.mkdir()
    diags.mkdir()

    (receipts / "arthurForm_moralomonte.json").write_text(
        json.dumps(
            {
                "slice": {"target_names": ["Results.arthurForm"]},
                "kernels": {
                    "kernels": {
                        "con_ron": {"status": "passed"},
                        "con_ron_compare": {"status": "passed"},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (diags / "hugeThm_moralomonte.json").write_text(
        json.dumps(
            {
                "slice": {"target_names": ["Results.hugeThm"]},
                "kernels": {"kernels": {"con_ron": {"status": "failed_rc_1"}}},
            }
        ),
        encoding="utf-8",
    )

    passed, failed = _load_completed_theorems(tmp_path / "missing.db", receipts, diags)
    assert "Results.arthurForm" in passed
    assert "Results.hugeThm" in failed

    passed2, failed2 = _load_completed_theorems(tmp_path / "missing.db", receipts, diags, retry_failed=True)
    assert "Results.arthurForm" in passed2
    assert not failed2


def test_find_challenge_slice_legacy_fallback(tmp_path: Path) -> None:
    legacy = tmp_path / "challenge_rh_standard.ndjson"
    legacy.write_bytes(b"x" * 2048)
    found = _find_challenge_slice("riemann_hypothesis_standard_and_pairs", tmp_path)
    assert found == legacy

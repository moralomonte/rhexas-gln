"""Unit & integration tests for Challenge.lean parser, Spec Auditor, and FastAPI Workbench."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from rhexas_gln import LEAN_CHALLENGE_DIR
from rhexas_gln.auditor import run_spec_audit
from rhexas_gln.db import connect_db
from rhexas_gln.parser import index_challenge_to_db, split_top_level_conjuncts, verify_provenance
from rhexas_gln.report import generate_audit_report
from rhexas_gln.web.app import app


def test_split_top_level_conjuncts() -> None:
    expr = "(A ∧ B) ∧ C ∧ (∀ x, P x ∧ Q x) ∧ D"
    parts = split_top_level_conjuncts(expr)
    assert parts == ["(A ∧ B)", "C", "(∀ x, P x ∧ Q x)", "D"]


def test_provenance_sha256_matches_sutherland() -> None:
    prov = verify_provenance(LEAN_CHALLENGE_DIR)
    assert prov["ok"] is True
    assert prov["files"]["Challenge.lean"]["match"] is True
    assert prov["files"]["comparator.json"]["match"] is True


def test_index_audit_workbench_end_to_end(tmp_path: Path) -> None:
    db_path = tmp_path / "test_audit.db"
    idx = index_challenge_to_db(LEAN_CHALLENGE_DIR, db_path)
    assert idx["provenance_verified"] is True
    assert idx["headline_count"] == 29
    assert idx["total_declarations"] > 5000
    assert idx["total_edges"] > 20000

    aud = run_spec_audit(LEAN_CHALLENGE_DIR, db_path)
    # Zero custom axioms and zero unlisted sorrys in Challenge.lean!
    assert aud["by_rule"].get("CUSTOM_AXIOM", 0) == 0
    assert aud["by_rule"].get("UNLISTED_SORRY", 0) == 0
    assert aud["by_rule"].get("UNUSED_SPEC_BINDER", 0) == 0

    # Must catch all 3 known Issue #118 findings + our new Purity.IsIntegralSummand & IsPure findings
    conn = connect_db(db_path, read_only=True)
    lines_flagged = {
        (r["rule_id"], r["line_no"])
        for r in conn.execute("SELECT rule_id, line_no FROM spec_findings WHERE severity IN ('high','medium')")
    }
    conn.close()
    assert ("EXISTENTIAL_GALOIS_MISSING_CONTINUITY", 19515) in lines_flagged
    assert ("EXISTENTIAL_GALOIS_MISSING_CONTINUITY", 31715) in lines_flagged
    assert ("ASYMMETRIC_RANK_GUARD", 8226) in lines_flagged
    assert ("FREQUENTLY_COFINITE", 22316) in lines_flagged
    assert ("FREQUENTLY_COFINITE", 24165) in lines_flagged

    # Verify report generation
    paths = generate_audit_report(db_path, tmp_path / "reports")
    assert paths["markdown"].exists()
    assert paths["json"].exists()
    assert "Esteban MoraLomonte" in paths["markdown"].read_text(encoding="utf-8")

    # Verify FastAPI Workbench routes
    app.state.db_path = db_path
    client = TestClient(app)
    r_ov = client.get("/api/overview")
    assert r_ov.status_code == 200
    assert r_ov.json()["meta"]["headline_count"] == 29

    r_hl = client.get("/api/headlines")
    assert r_hl.status_code == 200
    assert len(r_hl.json()) == 29

    r_det = client.get("/api/headlines/Results.riemann_hypothesis_standard_and_pairs")
    assert r_det.status_code == 200
    assert "Mathlib._root_.RiemannHypothesis" in r_det.json()["mathlib_hooks"]

    r_f = client.get("/api/findings?severity=high")
    assert r_f.status_code == 200
    assert len(r_f.json()) == 2

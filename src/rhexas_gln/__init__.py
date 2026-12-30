"""Mega Rhexas Formal Math Observatory — Spec Auditor & Verification Suite for constantterm/gln."""

from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"

REPO_ROOT = Path(__file__).resolve().parents[2]
LEAN_CHALLENGE_DIR = REPO_ROOT / "lean_challenge"
DATA_DIR = REPO_ROOT / "data"
REPORTS_DIR = REPO_ROOT / "reports"
DOCS_DIR = REPO_ROOT / "docs"
DEFAULT_DB_PATH = DATA_DIR / "gln_audit.db"

# Pinned provenance constants matching constantterm/gln and Andrew V. Sutherland's MIT record
GLN_REPO = "constantterm/gln"
GLN_COMMIT = "2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474"
SUTHERLAND_URL = "https://math.mit.edu/~drew/gln/"
EXPECTED_SHA256 = {
    "Challenge.lean": "7192667d9446d5714487fb3907e57df3184e74b949f0810ab0477fc7f0b54e1d",
    "comparator.json": "ed38cb3f4b485b1110c11b77529d609d00f75b31283bc1e75ced2452e8e7b18e",
}
EXPECTED_PERMITTED_AXIOMS = ["propext", "Classical.choice", "Quot.sound"]


def github_challenge_url(line_start: int, line_end: int | None = None) -> str:
    """Return a pinned GitHub permalink into constantterm/gln's Challenge.lean."""
    base = f"https://github.com/{GLN_REPO}/blob/{GLN_COMMIT}/Challenge.lean"
    if line_end is not None and line_end > line_start:
        return f"{base}#L{line_start}-L{line_end}"
    return f"{base}#L{line_start}"

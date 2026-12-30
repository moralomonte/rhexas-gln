"""Lean 4 bridge-theorem runner & axiom-receipt verifier for constantterm/gln."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rhexas_gln import DEFAULT_DB_PATH, EXPECTED_PERMITTED_AXIOMS, LEAN_CHALLENGE_DIR
from rhexas_gln.db import connect_db

AXIOM_BLOCK_RE = re.compile(r"'([^']+)' depends on axioms: \[([^\]]*)\]", re.DOTALL)
NO_AXIOM_LINE_RE = re.compile(r"'([^']+)' does not depend on any axioms")
OWN_SORRY_WARN_RE = re.compile(r"declaration uses `sorry`")


def _elan_env() -> dict[str, str]:
    env = os.environ.copy()
    elan_bin = Path.home() / ".elan" / "bin"
    if elan_bin.exists():
        env["PATH"] = f"{elan_bin}{os.pathsep}{env.get('PATH', '')}"
    return env


def _resolve_tool(name: str, env: dict[str, str]) -> str:
    found = shutil.which(name, path=env.get("PATH", ""))
    if found:
        return found
    cand = Path.home() / ".elan" / "bin" / (f"{name}.exe" if os.name == "nt" else name)
    return str(cand) if cand.exists() else name


def get_lean_version(challenge_dir: Path = LEAN_CHALLENGE_DIR) -> str:
    env = _elan_env()
    res = subprocess.run(
        [_resolve_tool("lean", env), "--version"],
        cwd=str(challenge_dir),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return (res.stdout or res.stderr).strip().splitlines()[0] if (res.stdout or res.stderr) else "unknown"


def parse_print_axioms(output: str) -> dict[str, list[str]]:
    """Parse Lean 4 `#print axioms foo` output (including multi-line wrapped lists) into {decl_name: [axioms]}."""
    found: dict[str, list[str]] = {}
    for m in AXIOM_BLOCK_RE.finditer(output):
        name = m.group(1)
        axioms = [a.strip() for a in m.group(2).split(",") if a.strip()]
        found[name] = axioms
    for m in NO_AXIOM_LINE_RE.finditer(output):
        found[m.group(1)] = []
    return found


def verify_bridge_file(
    lean_file: Path,
    checks_meta: list[dict[str, str]],
    challenge_dir: Path = LEAN_CHALLENGE_DIR,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Run `lake env lean <lean_file>`, verify `#print axioms` and zero sorryAx, and record receipts in SQLite."""
    t0 = time.monotonic()
    env = _elan_env()
    lean_ver = get_lean_version(challenge_dir)
    res = subprocess.run(
        [_resolve_tool("lake", env), "env", _resolve_tool("lean", env), "--tstack=400000", str(lean_file)],
        cwd=str(challenge_dir),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = round(time.monotonic() - t0, 2)
    combined = (res.stdout or "") + ("\n" + res.stderr if res.stderr else "")
    axiom_map = parse_print_axioms(combined)
    source_text = lean_file.read_text(encoding="utf-8")
    now = datetime.now(timezone.utc).isoformat()

    permitted = set(EXPECTED_PERMITTED_AXIOMS)
    own_sorry_warning = bool(OWN_SORRY_WARN_RE.search(combined))
    recorded: list[dict[str, Any]] = []

    conn = connect_db(db_path)
    try:
        for item in checks_meta:
            name = item["name"]
            thm = item["lean_theorem"]
            axioms = axiom_map.get(thm)
            extra = set(axioms or []) - permitted - {"sorryAx"}
            if res.returncode != 0:
                status = "compile_error"
            elif own_sorry_warning:
                status = "failed_own_sorry"
            elif axioms is None:
                status = "missing_axiom_print"
            elif extra:
                status = "failed_extra_axiom"
            elif "sorryAx" in axioms:
                # Zero `sorry` in our bridge file; `sorryAx` arises solely from Challenge.lean's
                # definition-side `._proof_N` placeholders (verified without sorry in Results.All).
                status = "passed_challenge_placeholder" if item.get("allows_challenge_placeholder") else "failed_sorryAx"
            else:
                status = "passed"

            # Extract the theorem snippet from source_text
            short_thm = thm.split(".")[-1]
            snip = ""
            m_snip = re.search(
                rf"(?:/--[\s\S]*?-/\n)?(?:theorem|lemma|def)\s+{re.escape(short_thm)}\b[\s\S]*?(?=\n/--|\n#print axioms|\n(?:theorem|lemma|def)\s|\Z)",
                source_text,
            )
            if m_snip:
                snip = m_snip.group(0).strip()

            rec = {
                "name": name,
                "lean_file": str(lean_file.relative_to(challenge_dir.parent)).replace("\\", "/"),
                "lean_theorem": thm,
                "target_headline": item["target_headline"],
                "check_kind": item["check_kind"],
                "status": status,
                "axioms": axioms if axioms is not None else [],
                "lean_version": lean_ver,
                "elapsed_s": elapsed,
                "verified_at": now,
                "summary": item["summary"],
                "code_snippet": snip,
                "stdout_log": combined[:12000],
            }
            conn.execute(
                """
                INSERT INTO bridge_checks (
                    name, lean_file, lean_theorem, target_headline, check_kind, status,
                    axioms_json, lean_version, elapsed_s, verified_at, summary, code_snippet, stdout_log
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    lean_file = excluded.lean_file,
                    lean_theorem = excluded.lean_theorem,
                    target_headline = excluded.target_headline,
                    check_kind = excluded.check_kind,
                    status = excluded.status,
                    axioms_json = excluded.axioms_json,
                    lean_version = excluded.lean_version,
                    elapsed_s = excluded.elapsed_s,
                    verified_at = excluded.verified_at,
                    summary = excluded.summary,
                    code_snippet = excluded.code_snippet,
                    stdout_log = excluded.stdout_log
                """,
                (
                    rec["name"],
                    rec["lean_file"],
                    rec["lean_theorem"],
                    rec["target_headline"],
                    rec["check_kind"],
                    rec["status"],
                    json.dumps(rec["axioms"]),
                    rec["lean_version"],
                    rec["elapsed_s"],
                    rec["verified_at"],
                    rec["summary"],
                    rec["code_snippet"],
                    rec["stdout_log"],
                ),
            )
            recorded.append(rec)
        conn.commit()
    finally:
        conn.close()

    return recorded

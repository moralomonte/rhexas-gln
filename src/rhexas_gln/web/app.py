"""FastAPI backend for the Mega Rhexas Formal Math Observatory Workbench."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from rhexas_gln import DEFAULT_DB_PATH, GLN_COMMIT, GLN_REPO, SUTHERLAND_URL, __version__, github_challenge_url
from rhexas_gln.db import connect_db, get_meta

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Mega Rhexas Formal Math Observatory",
    version=__version__,
    description="Challenge.lean Spec Auditor, Lean 4 Bridge-Theorem Workbench, and NDJSON Export Slicer for constantterm/gln",
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _get_db_path() -> Path:
    return Path(app.state.db_path) if hasattr(app.state, "db_path") and app.state.db_path else DEFAULT_DB_PATH


class TriageUpdate(BaseModel):
    triage_status: str
    triage_note: str = ""


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/overview")
def api_overview() -> dict[str, Any]:
    db_path = _get_db_path()
    if not db_path.exists():
        raise HTTPException(status_code=503, detail="Audit database not initialized. Run `rhexas-gln index && rhexas-gln audit`.")
    conn = connect_db(db_path, read_only=True)
    try:
        meta = get_meta(conn)
        bridges = [dict(r) for r in conn.execute("SELECT status, check_kind FROM bridge_checks")]
        slices = [dict(r) for r in conn.execute("SELECT con_ron_status, con_leche_status, fits_con_ron FROM ndjson_slices")]
        finding_counts = {
            r["severity"]: r["cnt"]
            for r in conn.execute("SELECT severity, COUNT(*) AS cnt FROM spec_findings GROUP BY severity")
        }
        return {
            "version": __version__,
            "repo": GLN_REPO,
            "commit": GLN_COMMIT,
            "sutherland_url": SUTHERLAND_URL,
            "meta": meta,
            "finding_counts": finding_counts,
            "bridges_total": len(bridges),
            "bridges_passed": sum(1 for b in bridges if b["status"].startswith("passed")),
            "slices_total": len(slices),
            "slices_con_ron_passed": sum(1 for s in slices if str(s["con_ron_status"]).startswith("passed")),
        }
    finally:
        conn.close()


@app.get("/api/headlines")
def api_headlines() -> list[dict[str, Any]]:
    conn = connect_db(_get_db_path(), read_only=True)
    try:
        rows = conn.execute("SELECT * FROM headline_theorems ORDER BY line_start").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["clauses"] = json.loads(d.pop("clauses_json"))
            d["mathlib_hooks"] = json.loads(d.pop("mathlib_hooks_json"))
            d["github_url"] = github_challenge_url(d["line_start"], d["line_end"])
            out.append(d)
        return out
    finally:
        conn.close()


@app.get("/api/headlines/{full_name:path}")
def api_headline_detail(full_name: str) -> dict[str, Any]:
    conn = connect_db(_get_db_path(), read_only=True)
    try:
        row = conn.execute("SELECT * FROM headline_theorems WHERE full_name = ?", (full_name,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Headline theorem not found: {full_name}")
        d = dict(row)
        d["clauses"] = json.loads(d.pop("clauses_json"))
        d["mathlib_hooks"] = json.loads(d.pop("mathlib_hooks_json"))
        d["github_url"] = github_challenge_url(d["line_start"], d["line_end"])

        decl = conn.execute("SELECT signature, body FROM declarations WHERE id = ?", (d["decl_id"],)).fetchone()
        d["signature"] = decl["signature"] if decl else ""

        direct_deps = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.id, d.full_name, d.kind, d.line_start, d.line_end
                FROM dependencies dep
                JOIN declarations d ON d.id = dep.dst_id
                WHERE dep.src_id = ?
                ORDER BY d.line_start
                """,
                (d["decl_id"],),
            )
        ]
        for dep in direct_deps:
            dep["github_url"] = github_challenge_url(dep["line_start"], dep["line_end"])
        d["direct_deps"] = direct_deps

        findings = []
        for fr in conn.execute(
            "SELECT * FROM spec_findings ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, line_no"
        ):
            aff = json.loads(fr["affected_headlines_json"])
            if full_name in aff or "<global>" in aff:
                fd = dict(fr)
                fd["affected_headlines"] = aff
                fd["github_url"] = github_challenge_url(fd["line_no"], fd["line_end"])
                findings.append(fd)
        d["findings"] = findings

        bridges = []
        for br in conn.execute(
            "SELECT * FROM bridge_checks WHERE target_headline = ? OR target_headline LIKE ? ORDER BY id",
            (full_name, f"%{full_name}%"),
        ):
            bd = dict(br)
            bd["axioms"] = json.loads(bd.pop("axioms_json"))
            bridges.append(bd)
        d["bridges"] = bridges
        return d
    finally:
        conn.close()


@app.get("/api/findings")
def api_findings(
    severity: str | None = Query(default=None),
    rule_id: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    conn = connect_db(_get_db_path(), read_only=True)
    try:
        clauses = []
        params: list[Any] = []
        if severity:
            clauses.append("severity = ?")
            params.append(severity)
        if rule_id:
            clauses.append("rule_id = ?")
            params.append(rule_id)
        if q:
            clauses.append("(decl_full_name LIKE ? OR title LIKE ? OR description LIKE ? OR snippet LIKE ?)")
            like = f"%{q}%"
            params.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT * FROM spec_findings
            {where}
            ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, line_no
        """
        out = []
        for r in conn.execute(sql, params):
            d = dict(r)
            d["affected_headlines"] = json.loads(d.pop("affected_headlines_json"))
            d["github_url"] = github_challenge_url(d["line_no"], d["line_end"])
            out.append(d)
        return out
    finally:
        conn.close()


@app.post("/api/findings/{finding_id}/triage")
def api_triage_finding(finding_id: int, body: TriageUpdate) -> dict[str, Any]:
    allowed = {"open", "confirmed_gap", "benign_covered", "needs_bridge"}
    if body.triage_status not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid triage_status; expected one of {sorted(allowed)}")
    conn = connect_db(_get_db_path())
    try:
        cur = conn.execute(
            "UPDATE spec_findings SET triage_status = ?, triage_note = ? WHERE id = ?",
            (body.triage_status, body.triage_note, finding_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Finding not found")
        conn.commit()
        return {"id": finding_id, "triage_status": body.triage_status, "triage_note": body.triage_note}
    finally:
        conn.close()


@app.get("/api/declarations")
def api_declarations(
    q: str = Query(default=""),
    kind: str | None = Query(default=None),
    limit: int = Query(default=60, ge=1, le=300),
) -> list[dict[str, Any]]:
    conn = connect_db(_get_db_path(), read_only=True)
    try:
        clauses = []
        params: list[Any] = []
        if q:
            clauses.append("(full_name LIKE ? OR signature LIKE ?)")
            like = f"%{q}%"
            params.extend([like, like])
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, full_name, short_name, kind, namespace, line_start, line_end,
                   in_comparator, is_headline, has_sorry, body_lines
            FROM declarations
            {where}
            ORDER BY is_headline DESC, line_start ASC
            LIMIT ?
        """
        params.append(limit)
        out = []
        for r in conn.execute(sql, params):
            d = dict(r)
            d["github_url"] = github_challenge_url(d["line_start"], d["line_end"])
            out.append(d)
        return out
    finally:
        conn.close()


@app.get("/api/declarations/{decl_id:int}")
def api_declaration_detail(decl_id: int) -> dict[str, Any]:
    conn = connect_db(_get_db_path(), read_only=True)
    try:
        row = conn.execute("SELECT * FROM declarations WHERE id = ?", (decl_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Declaration not found")
        d = dict(row)
        d["github_url"] = github_challenge_url(d["line_start"], d["line_end"])
        d["callees"] = [
            dict(r)
            for r in conn.execute(
                """
                SELECT x.id, x.full_name, x.kind, x.line_start
                FROM dependencies dep JOIN declarations x ON x.id = dep.dst_id
                WHERE dep.src_id = ? ORDER BY x.line_start LIMIT 100
                """,
                (decl_id,),
            )
        ]
        d["callers"] = [
            dict(r)
            for r in conn.execute(
                """
                SELECT x.id, x.full_name, x.kind, x.line_start
                FROM dependencies dep JOIN declarations x ON x.id = dep.src_id
                WHERE dep.dst_id = ? ORDER BY x.line_start LIMIT 100
                """,
                (decl_id,),
            )
        ]
        return d
    finally:
        conn.close()


@app.get("/api/bridges")
def api_bridges() -> list[dict[str, Any]]:
    conn = connect_db(_get_db_path(), read_only=True)
    try:
        out = []
        for r in conn.execute("SELECT * FROM bridge_checks ORDER BY id"):
            d = dict(r)
            d["axioms"] = json.loads(d.pop("axioms_json"))
            out.append(d)
        return out
    finally:
        conn.close()


@app.get("/api/slices")
def api_slices() -> list[dict[str, Any]]:
    conn = connect_db(_get_db_path(), read_only=True)
    try:
        out = []
        for r in conn.execute("SELECT * FROM ndjson_slices ORDER BY id"):
            d = dict(r)
            d["target_names"] = json.loads(d.pop("target_names_json"))
            out.append(d)
        return out
    finally:
        conn.close()


@app.get("/api/worker")
def api_worker() -> dict[str, Any]:
    from rhexas_gln.telemetry import read_live_worker_state

    return read_live_worker_state()

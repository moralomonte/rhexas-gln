"""Publication-ready Markdown & JSON audit dossier generator for constantterm/gln."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rhexas_gln import DEFAULT_DB_PATH, GLN_COMMIT, GLN_REPO, REPORTS_DIR, SUTHERLAND_URL, github_challenge_url
from rhexas_gln.db import connect_db, get_meta


def generate_audit_report(
    db_path: Path = DEFAULT_DB_PATH,
    out_dir: Path = REPORTS_DIR,
) -> dict[str, Path]:
    """Export both Markdown and JSON audit reports from data/gln_audit.db."""
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = connect_db(db_path, read_only=True)
    try:
        meta = get_meta(conn)
        headlines = [dict(r) for r in conn.execute("SELECT * FROM headline_theorems ORDER BY line_start")]
        findings = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM spec_findings
                ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, line_no
                """
            )
        ]
        bridges = [dict(r) for r in conn.execute("SELECT * FROM bridge_checks ORDER BY id")]
        slices = [dict(r) for r in conn.execute("SELECT * FROM ndjson_slices ORDER BY id")]

        payload: dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "author": {
                "name": "Esteban MoraLomonte",
                "affiliation": "Independent Researcher",
                "orcid": "0009-0006-8838-7140",
                "email": "mora@moralomonte.com",
                "project": "Mega Rhexas Formal Math Observatory (rhexas-gln)",
            },
            "target": {
                "repo": GLN_REPO,
                "commit": GLN_COMMIT,
                "sutherland_verification_url": SUTHERLAND_URL,
            },
            "meta": meta,
            "headline_theorems": headlines,
            "spec_findings": findings,
            "bridge_checks": bridges,
            "ndjson_slices": slices,
        }

        json_path = out_dir / "gln_audit_dossier.json"
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

        # Build concise, high-credibility Markdown report
        md: list[str] = []
        md.append("# Mega Rhexas Formal Math Observatory — `constantterm/gln` Audit Dossier")
        md.append("")
        md.append(
            f"- **Author**: Esteban MoraLomonte (Independent Researcher, ORCID `0009-0006-8838-7140`)"
        )
        md.append(f"- **Target**: [`{GLN_REPO}@{GLN_COMMIT[:12]}`](https://github.com/{GLN_REPO}/tree/{GLN_COMMIT})")
        md.append(f"- **MIT Independent Verification Reference**: {SUTHERLAND_URL}")
        md.append(f"- **Generated (UTC)**: `{payload['generated_at']}`")
        md.append("")

        prov = meta.get("provenance", {})
        md.append("## 1. Cryptographic Provenance & Inventory")
        md.append("")
        md.append(f"- **Provenance SHA-256 Match**: `{meta.get('provenance_verified')}`")
        for fname, info in prov.get("files", {}).items():
            md.append(f"  - `{fname}`: `{info.get('actual')}` ({info.get('size_bytes', 0):,} bytes, match=`{info.get('match')}`)")
        md.append(f"- **Total Lines**: `{meta.get('total_lines', 0):,}` across `{meta.get('total_sections', 0)}` `new_file` sections")
        md.append(f"- **Parsed Declarations**: `{meta.get('total_declarations', 0):,}` (`{meta.get('total_edges', 0):,}` internal dependency edges)")
        md.append(f"- **Comparator Targets**: `{meta.get('comparator', {}).get('theorem_count', 0):,}` (permitted axioms: `{meta.get('comparator', {}).get('permitted_axioms', [])}`)")
        md.append("")

        md.append("## 2. Lean 4 Machine-Checked Bridge Theorems & Non-Vacuity Witnesses")
        md.append("")
        if bridges:
            md.append("| Check | Kind | Target Headline | Status | Axioms | Summary |")
            md.append("| --- | --- | --- | --- | --- | --- |")
            for b in bridges:
                axioms = ", ".join(json.loads(b["axioms_json"])) if b["axioms_json"] else "—"
                md.append(
                    f"| `{b['name']}` | `{b['check_kind']}` | `{b['target_headline']}` | **{b['status']}** | `{axioms}` | {b['summary']} |"
                )
        else:
            md.append("_No Lean 4 bridge checks recorded yet. Run `rhexas-gln verify-bridges`._")
        md.append("")

        md.append("## 3. Headline Theorems Dependency & Mathlib Grounding Matrix (29 `Results.*`)")
        md.append("")
        md.append("| Theorem | Line | Clauses | Transitive Deps | Custom Defs/Structs | High / Med Findings | Mathlib Hooks |")
        md.append("| --- | --- | ---: | ---: | ---: | ---: | --- |")
        for h in headlines:
            url = github_challenge_url(h["line_start"], h["line_end"])
            hooks = ", ".join(json.loads(h["mathlib_hooks_json"])) or "—"
            md.append(
                f"| [`{h['full_name']}`]({url}) | L{h['line_start']} | {h['clause_count']} | "
                f"{h['transitive_deps_count']} | {h['custom_defs_count']} / {h['custom_structures_count']} | "
                f"{h['findings_high']} / {h['findings_medium']} | {hooks} |"
            )
        md.append("")

        audit_sum = meta.get("audit_summary", {})
        md.append("## 4. Automated Spec-Smell Audit Findings (High & Medium)")
        md.append("")
        md.append(f"Summary by rule: `{json.dumps(audit_sum.get('by_rule', {}))}`")
        md.append("")
        important = [f for f in findings if f["severity"] in {"high", "medium"}]
        for f in important[:100]:
            url = github_challenge_url(f["line_no"], f["line_end"])
            aff = json.loads(f["affected_headlines_json"])
            aff_str = ", ".join(aff[:4]) + (f" (+{len(aff) - 4} more)" if len(aff) > 4 else "")
            md.append(f"### [{f['severity'].upper()}] `{f['rule_id']}` — {f['title']}")
            md.append(f"- **Location**: [`Challenge.lean#L{f['line_no']}`]({url}) (`{f['decl_full_name']}`)")
            if aff_str:
                md.append(f"- **Affected Headlines**: `{aff_str}`")
            md.append(f"- **Analysis**: {f['description']}")
            md.append("```lean")
            md.append(f["snippet"])
            md.append("```")
            md.append("")

        if slices:
            md.append("## 5. NDJSON Export Slices (`con-ron` Unblocking & Distributed Verification)")
            md.append("")
            md.append("| Slice | Targets | Decls | Exprs | Lines | Size (MB) | `con-ron` Fits | `con-ron` Status |")
            md.append("| --- | --- | ---: | ---: | ---: | ---: | --- | --- |")
            for s in slices:
                mb = s["uncompressed_bytes"] / (1024 * 1024)
                md.append(
                    f"| `{s['slice_name']}` | `{s['target_names_json']}` | {s['decl_count']:,} | "
                    f"{s['expr_count']:,} | {s['line_count']:,} | {mb:,.1f} | {bool(s['fits_con_ron'])} | `{s['con_ron_status']}` |"
                )
            md.append("")

        md_path = out_dir / "gln_audit_dossier.md"
        md_path.write_text("\n".join(md), encoding="utf-8")
        return {"markdown": md_path, "json": json_path}
    finally:
        conn.close()

"""Command-line interface for Mega Rhexas Formal Math Observatory (`rhexas-gln`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rhexas_gln import DEFAULT_DB_PATH, LEAN_CHALLENGE_DIR, REPORTS_DIR, __version__
from rhexas_gln.auditor import run_spec_audit
from rhexas_gln.db import connect_db, get_meta
from rhexas_gln.distributed import (
    build_verification_receipt,
    decompress_export_with_sha256,
    generate_work_unit_manifest,
)
from rhexas_gln.lean_runner import verify_bridge_file
from rhexas_gln.ndjson_slicer import slice_ndjson_export, verify_slice_with_kernels
from rhexas_gln.parser import index_challenge_to_db, verify_provenance
from rhexas_gln.report import generate_audit_report

DEFAULT_BRIDGE_CHECKS = [
    {
        "name": "bridge_riemann_hypothesis_mathlib",
        "lean_theorem": "RhexasAudit.bridge_riemann_hypothesis_mathlib",
        "target_headline": "Results.riemann_hypothesis_standard_and_pairs",
        "check_kind": "mathlib_bridge",
        "allows_challenge_placeholder": True,
        "summary": "Extracts Mathlib's exact `_root_.RiemannHypothesis` directly from `Results.riemann_hypothesis_standard_and_pairs` with zero custom definitions in the conclusion (zero sorry in bridge; `sorryAx` solely from Challenge.lean definition-level `._proof_N` obligations discharged in `Results.All`).",
    },
    {
        "name": "bridge_rh_critical_strip_nonvanishing",
        "lean_theorem": "RhexasAudit.bridge_rh_critical_strip_nonvanishing",
        "target_headline": "Results.riemann_hypothesis_standard_and_pairs",
        "check_kind": "mathlib_bridge_pure",
        "allows_challenge_placeholder": False,
        "summary": "Pure-Mathlib zero-`sorryAx` theorem: `_root_.RiemannHypothesis` implies `riemannZeta s ≠ 0` for all `0 < Re(s) < 1` with `Re(s) ≠ 1/2`.",
    },
    {
        "name": "bridge_grand_riemann_strip_nonvanishing",
        "lean_theorem": "RhexasAudit.bridge_grand_riemann_strip_nonvanishing",
        "target_headline": "Results.grandRiemann",
        "check_kind": "mathlib_bridge",
        "allows_challenge_placeholder": True,
        "summary": "Proves `Results.grandRiemann` implies `riemannZeta s ≠ 0` everywhere in the critical strip `0 < Re(s) < 1` off `Re(s) = 1/2`.",
    },
    {
        "name": "nonvacuity_local_langlands_data",
        "lean_theorem": "RhexasAudit.nonvacuity_local_langlands_data",
        "target_headline": "Results.words",
        "check_kind": "non_vacuity",
        "allows_challenge_placeholder": True,
        "summary": "Mechanically discharges vacuity for all 11 headline theorems quantifying over `IsLocalLanglandsData` by extracting an explicit inhabitant from `Results.words`.",
    },
    {
        "name": "bridge_selberg_eigenvalue_quarter",
        "lean_theorem": "RhexasAudit.bridge_selberg_eigenvalue_quarter",
        "target_headline": "Results.ramanujan_selberg",
        "check_kind": "mathlib_bridge",
        "allows_challenge_placeholder": True,
        "summary": "Proves `Results.ramanujan_selberg` implies the classical Selberg eigenvalue lower bound `μ.im = 0 ∧ 1/4 ≤ μ.re` for arbitrary complex `μ` on nonzero Γ₀(N) Maass cusp forms without a Hecke hypothesis.",
    },
    {
        "name": "bridge_selberg_isolated_clean",
        "lean_theorem": "RhexasAudit.bridge_selberg_isolated_clean",
        "target_headline": "Results.ramanujan_selberg",
        "check_kind": "mathlib_bridge_pure",
        "allows_challenge_placeholder": False,
        "summary": "Zero-`sorryAx` isolated Selberg implication for Γ₀(N) Maass cusp forms (reproducing & extending Issue #4 `selbergTest` under pinned Lean v4.34.1 + Mathlib v4.34.1).",
    },
    {
        "name": "bridge_grothendieck_p_curvature_over_Q",
        "lean_theorem": "RhexasAudit.bridge_grothendieck_p_curvature_over_Q",
        "target_headline": "Results.p_curvature_theorem",
        "check_kind": "mathlib_bridge_pure",
        "allows_challenge_placeholder": False,
        "summary": "Zero-`sorryAx` direct bridge: `Results.p_curvature_theorem` directly implies the classical Grothendieck–Katz p-curvature conjecture over `ℚ[X]` into Mathlib `Polynomial`, `Matrix`, `PowerSeries`, and `IsAlgebraic` with strictly `[propext, Classical.choice, Quot.sound]`.",
    },
    {
        "name": "bridge_nonvacuous_grand_riemann_over_Q",
        "lean_theorem": "RhexasAudit.bridge_nonvacuous_grand_riemann_over_Q",
        "target_headline": "Results.riemann_hypothesis_standard_and_pairs",
        "check_kind": "non_vacuity",
        "allows_challenge_placeholder": True,
        "summary": "Combines `Results.words` and `Results.riemann_hypothesis_standard_and_pairs` to exhibit an inhabited `(a, ε, rec)` triple satisfying `IsLocalLanglandsData` AND `GrandRiemann ε rec ℚ`.",
    },
]


def cmd_status(_args: argparse.Namespace) -> int:
    prov = verify_provenance(LEAN_CHALLENGE_DIR)
    print(f"Mega Rhexas Formal Math Observatory (rhexas-gln v{__version__})")
    print(f"Provenance SHA-256 Match: {prov['ok']}")
    for fname, info in prov["files"].items():
        print(f"  - {fname}: match={info['match']} sha256={info['actual']}")
    if DEFAULT_DB_PATH.exists():
        conn = connect_db(DEFAULT_DB_PATH, read_only=True)
        meta = get_meta(conn)
        bridges = conn.execute("SELECT COUNT(*) FROM bridge_checks WHERE status LIKE 'passed%'").fetchone()[0]
        slices = conn.execute("SELECT COUNT(*) FROM ndjson_slices").fetchone()[0]
        conn.close()
        print(f"DB: {DEFAULT_DB_PATH}")
        print(
            f"  Declarations: {meta.get('total_declarations', 0):,} | Edges: {meta.get('total_edges', 0):,} | "
            f"Headlines: {meta.get('headline_count', 0)}"
        )
        print(f"  Audit Findings: {json.dumps(meta.get('audit_summary', {}).get('by_severity', {}))}")
        print(f"  Passed Lean Bridges: {bridges} | NDJSON Slices: {slices}")
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    summary = index_challenge_to_db(Path(args.challenge_dir), Path(args.db))
    print(json.dumps({k: v for k, v in summary.items() if k != "provenance"}, indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    summary = run_spec_audit(Path(args.challenge_dir), Path(args.db))
    print(json.dumps(summary, indent=2))
    return 0


def cmd_verify_bridges(args: argparse.Namespace) -> int:
    lean_file = Path(args.lean_file)
    res = verify_bridge_file(
        lean_file,
        DEFAULT_BRIDGE_CHECKS,
        challenge_dir=Path(args.challenge_dir),
        db_path=Path(args.db),
    )
    compact = [{k: v for k, v in r.items() if k not in {"code_snippet", "stdout_log"}} for r in res]
    print(json.dumps(compact, indent=2))
    failed = [r for r in res if not r["status"].startswith("passed")]
    if failed:
        print("\n--- LEAN COMPILER OUTPUT ---", file=sys.stderr)
        print(failed[0]["stdout_log"], file=sys.stderr)
        return 1
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    paths = generate_audit_report(Path(args.db), Path(args.out_dir))
    for k, p in paths.items():
        print(f"{k}: {p}")
    return 0


def cmd_work_units(args: argparse.Namespace) -> int:
    out_path = Path(args.output)
    manifest = generate_work_unit_manifest(Path(args.db), out_path)
    print(f"Wrote {manifest['total_work_units']} distributed verification work units -> {out_path}")
    for wu in manifest["work_units"][:10]:
        print(f"  #{wu['priority_rank']:2d} {wu['unit_id']:48s} challenge_deps={wu['challenge_transitive_deps']:4d} status={wu['slice_status']}")
    return 0


def cmd_decompress(args: argparse.Namespace) -> int:
    res = decompress_export_with_sha256(Path(args.source), Path(args.output))
    print(json.dumps(res, indent=2))
    return 0


def cmd_slice(args: argparse.Namespace) -> int:
    targets = [t.strip() for t in args.targets.split(",") if t.strip()]
    if args.no_renumber or args.engine == "python":
        stats = slice_ndjson_export(
            Path(args.source),
            Path(args.output),
            targets,
            slice_name=args.name,
            renumber=not args.no_renumber,
            db_path=Path(args.db),
        )
    else:
        from rhexas_gln.fast_slicer import fast_slice_ndjson_export

        stats = fast_slice_ndjson_export(
            Path(args.source),
            Path(args.output),
            targets,
            slice_name=args.name,
            db_path=Path(args.db),
        )
    print(json.dumps(stats.__dict__, indent=2))
    if args.verify:
        from rhexas_gln.telemetry import write_worker_state

        write_worker_state(
            stage="verify",
            active=True,
            task_title=f"Verifying slice `{stats.slice_name}` with con-ron, con-leche & leanchecker",
            detail=f"{stats.decl_count:,} decls · {stats.expr_count:,} exprs · {stats.uncompressed_bytes/(1024*1024):.1f} MB",
            progress_pct=50.0,
            bytes_done=stats.uncompressed_bytes,
            bytes_total=stats.uncompressed_bytes,
            pass_name="Independent Kernel Verification (con-ron + con-leche + leanchecker)",
            direction="forward",
            cursor_frac=0.5,
            needed_decls=stats.decl_count,
            needed_exprs=stats.expr_count,
            needed_names=stats.name_count,
            needed_levels=stats.level_count,
            target_theorem=", ".join(targets),
            log_event=f"Running con-ron, con-leche, leanchecker on {stats.slice_name} ({stats.decl_count:,} decls)",
        )
        vres = verify_slice_with_kernels(
            Path(args.output),
            stats.slice_name,
            challenge_slice_path=Path(args.compare_challenge) if args.compare_challenge else None,
            db_path=Path(args.db),
            emit_telemetry=True,
            target_label=", ".join(targets),
            decl_count=stats.decl_count,
            expr_count=stats.expr_count,
            name_count=stats.name_count,
            level_count=stats.level_count,
            skip_leanchecker=args.skip_leanchecker,
        )
        print(json.dumps(vres, indent=2))
        cr = vres["kernels"].get("con_ron", {}).get("status", "unknown")
        cl = vres["kernels"].get("con_leche", {}).get("status", "unknown")
        lc = vres["kernels"].get("leanchecker", {}).get("status", "unknown")
        write_worker_state(
            stage="receipt" if args.receipt else "done",
            active=False,
            task_title=f"Verification Finished: {stats.slice_name}",
            detail=f"con-ron={cr} · con-leche={cl} · leanchecker={lc}",
            progress_pct=100.0,
            bytes_done=stats.uncompressed_bytes,
            bytes_total=stats.uncompressed_bytes,
            pass_name=f"con-ron={cr} · con-leche={cl} · leanchecker={lc}",
            direction="idle",
            cursor_frac=1.0,
            needed_decls=stats.decl_count,
            needed_exprs=stats.expr_count,
            needed_names=stats.name_count,
            needed_levels=stats.level_count,
            target_theorem=", ".join(targets),
            log_event=f"Kernel results for {stats.slice_name}: con-ron={cr}, con-leche={cl}, leanchecker={lc}",
        )
        if args.receipt:
            receipt = build_verification_receipt(stats.__dict__, vres, submitter=args.submitter)
            rp = Path(args.receipt)
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            print(f"Receipt saved -> {rp}")
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run(
        "rhexas_gln.web.app:app",
        host=args.host,
        port=args.port,
        reload=False,
    )
    return 0


def cmd_grind(args: argparse.Namespace) -> int:
    from rhexas_gln.grinder import run_continuous_grinder

    only = [t.strip() for t in args.targets.split(",") if t.strip()] if args.targets else None
    summary = run_continuous_grinder(
        source_export=Path(args.source),
        db_path=Path(args.db),
        submitter=args.submitter,
        skip_leanchecker=not args.with_leanchecker,
        cleanup_slices=not args.keep_slices,
        min_free_gb=args.min_free_gb,
        auto_publish=not args.no_publish,
        max_units=args.max_units,
        retry_failed=args.retry_failed,
        wait_for_pid=args.wait_for_pid,
        only_targets=only,
    )
    print(json.dumps(summary, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rhexas-gln", description="Mega Rhexas Formal Math Observatory for constantterm/gln")
    sub = p.add_subparsers(dest="cmd", required=True)

    s_stat = sub.add_parser("status", help="Show provenance and audit database status")
    s_stat.set_defaults(func=cmd_status)

    s_idx = sub.add_parser("index", help="Parse Challenge.lean & comparator.json into SQLite WAL")
    s_idx.add_argument("--challenge-dir", default=str(LEAN_CHALLENGE_DIR))
    s_idx.add_argument("--db", default=str(DEFAULT_DB_PATH))
    s_idx.set_defaults(func=cmd_index)

    s_aud = sub.add_parser("audit", help="Run calibrated spec-smell audit over indexed Challenge.lean")
    s_aud.add_argument("--challenge-dir", default=str(LEAN_CHALLENGE_DIR))
    s_aud.add_argument("--db", default=str(DEFAULT_DB_PATH))
    s_aud.set_defaults(func=cmd_audit)

    s_br = sub.add_parser("verify-bridges", help="Compile & axiom-check Lean 4 Bridge Theorems against Challenge.lean")
    s_br.add_argument("--lean-file", default=str(LEAN_CHALLENGE_DIR / "Audit" / "Bridges.lean"))
    s_br.add_argument("--challenge-dir", default=str(LEAN_CHALLENGE_DIR))
    s_br.add_argument("--db", default=str(DEFAULT_DB_PATH))
    s_br.set_defaults(func=cmd_verify_bridges)

    s_rep = sub.add_parser("report", help="Export Markdown and JSON audit dossier")
    s_rep.add_argument("--db", default=str(DEFAULT_DB_PATH))
    s_rep.add_argument("--out-dir", default=str(REPORTS_DIR))
    s_rep.set_defaults(func=cmd_report)

    s_wu = sub.add_parser("work-units", help="Generate 29-theorem distributed verification manifest for Mega Rhexas")
    s_wu.add_argument("--db", default=str(DEFAULT_DB_PATH))
    s_wu.add_argument("--output", default=str(REPORTS_DIR / "distributed_work_units.json"))
    s_wu.set_defaults(func=cmd_work_units)

    s_dec = sub.add_parser("decompress-export", help="Stream-decompress Results-solution.ndjson.zst with SHA-256 verification")
    s_dec.add_argument("--source", required=True)
    s_dec.add_argument("--output", required=True)
    s_dec.set_defaults(func=cmd_decompress)

    s_sl = sub.add_parser("slice-ndjson", help="Slice minimal per-theorem NDJSON sub-export for con-ron")
    s_sl.add_argument("--source", required=True, help="Path to uncompressed Lean 4 NDJSON export")
    s_sl.add_argument("--output", required=True, help="Output path for densely renumbered NDJSON slice")
    s_sl.add_argument("--targets", required=True, help="Comma-separated fully-qualified theorem names")
    s_sl.add_argument("--name", default=None, help="Human-readable slice identifier")
    s_sl.add_argument("--no-renumber", action="store_true", help="Keep original sparse IDs (not recommended for con-ron)")
    s_sl.add_argument("--engine", choices=["fast", "python"], default="fast", help="Slicer engine (default: LLVM @njit fast)")
    s_sl.add_argument("--verify", action="store_true", help="Immediately verify slice with con-ron, con-leche, leanchecker")
    s_sl.add_argument("--skip-leanchecker", action="store_true", help="Skip slow single-threaded leanchecker (run multi-threaded con-ron & con-leche only)")
    s_sl.add_argument("--compare-challenge", default=None, help="Optional Challenge NDJSON slice for `con-ron --compare` and `con-leche --compare`")
    s_sl.add_argument("--receipt", default=None, help="Optional JSON path to save signed verification receipt")
    s_sl.add_argument("--submitter", default="Esteban MoraLomonte")
    s_sl.add_argument("--db", default=str(DEFAULT_DB_PATH))
    s_sl.set_defaults(func=cmd_slice)

    s_ui = sub.add_parser("ui", help="Launch FastAPI Audit Workbench UI")
    s_ui.add_argument("--host", default="127.0.0.1")
    s_ui.add_argument("--port", type=int, default=8765)
    s_ui.set_defaults(func=cmd_ui)

    s_gr = sub.add_parser("grind", help="Continuously slice, verify, clean up, and auto-publish all remaining headline theorems")
    s_gr.add_argument("--source", default=str(Path(r"C:\rhexas-gln\data\exports\Results-solution.ndjson")))
    s_gr.add_argument("--submitter", default="Esteban MoraLomonte")
    s_gr.add_argument("--db", default=str(DEFAULT_DB_PATH))
    s_gr.add_argument("--with-leanchecker", action="store_true", help="Also run slow single-threaded leanchecker on every slice")
    s_gr.add_argument("--keep-slices", action="store_true", help="Keep multi-GB solution_*.ndjson files after verification (default deletes them to protect disk space)")
    s_gr.add_argument("--min-free-gb", type=float, default=20.0, help="Minimum free disk space (GB) required before starting a new slice")
    s_gr.add_argument("--no-publish", action="store_true", help="Do not auto-commit/push to GitHub or deploy megarhexas.com/gln after each pass")
    s_gr.add_argument("--max-units", type=int, default=0, help="Stop after N theorems (0 = grind all remaining)")
    s_gr.add_argument("--retry-failed", action="store_true", help="Retry theorems previously saved in receipts/diagnostics/")
    s_gr.add_argument("--wait-for-pid", type=int, default=None, help="Wait for an existing slice PID to finish before starting the queue")
    s_gr.add_argument("--targets", default=None, help="Optional comma-separated subset of Results.* theorems to grind")
    s_gr.set_defaults(func=cmd_grind)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())

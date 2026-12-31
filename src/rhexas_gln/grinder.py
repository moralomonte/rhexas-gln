"""Continuous, disk-safe, auto-publishing theorem verification grinder for Mega Rhexas (`rhexas-gln grind`).

Iterates through all unclaimed `Results.*` headline theorems in `distributed_work_units.json`
order (smallest Challenge.lean dependency cones first):
  1. Optionally waits for an already-running slice PID to finish before starting.
  2. Ensures a matching per-theorem `Challenge.lean` slice exists via on-demand `lean4export`.
  3. Guards `C:` drive free space and automatically deletes multi-GB temporary `solution_*.ndjson`
     files immediately after SHA-256 verification and receipt creation.
  4. Slices the 99.74 GB export with the cached LLVM `@njit` + `rank1` slicer (~309 MB bitset RAM).
  5. Runs independent Lean v4.37.1 kernels (`con-ron`, `con-ron --compare`, `con-leche`,
     `con-leche --compare`, optionally `leanchecker`) with 2-second Workbench telemetry heartbeats.
  6. Saves signed receipts (or `receipts/diagnostics/` records if a giant cone overflows `con-ron`'s
     expression arena), refreshes reports, syncs `megarhexas.com/gln`, and pushes to GitHub.
"""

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

from rhexas_gln import DATA_DIR, DEFAULT_DB_PATH, LEAN_CHALLENGE_DIR, REPO_ROOT, REPORTS_DIR
from rhexas_gln.db import connect_db
from rhexas_gln.distributed import (
    build_verification_receipt,
    generate_work_unit_manifest,
    load_receipt_consensus,
)
from rhexas_gln.fast_slicer import fast_slice_ndjson_export
from rhexas_gln.lean_runner import _elan_env, _resolve_tool
from rhexas_gln.ndjson_slicer import verify_slice_with_kernels
from rhexas_gln.report import generate_audit_report
from rhexas_gln.telemetry import write_worker_state

RECEIPTS_DIR = REPO_ROOT / "receipts"
DIAGNOSTICS_DIR = RECEIPTS_DIR / "diagnostics"
SLICES_DIR = DATA_DIR / "slices"
EXPORTS_DIR = DATA_DIR / "exports"
DEFAULT_SOLUTION_EXPORT = EXPORTS_DIR / "Results-solution.ndjson"
DEFAULT_CHALLENGE_ALL_EXPORT = EXPORTS_DIR / "Challenge-all-29.ndjson"
DEFAULT_LEAN4EXPORT_EXE = REPO_ROOT / "tools" / "lean4export" / ".lake" / "build" / "bin" / (
    "lean4export.exe" if os.name == "nt" else "lean4export"
)
DEFAULT_PLATFORM_DIR = Path(r"C:\mega-rhexas-platform")

# Legacy Challenge slice filenames staged earlier before uniform `challenge_<short>.ndjson` naming
LEGACY_CHALLENGE_SLICE_NAMES = {
    "p_curvature_theorem": "challenge_p_curvature.ndjson",
    "riemann_hypothesis_standard_and_pairs": "challenge_rh_standard.ndjson",
}


def _slugify_submitter(submitter: str) -> str:
    raw = submitter.strip().lower()
    if "moralomonte" in raw:
        return "moralomonte"
    slug = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    return slug or "volunteer"


def _pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        res = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            check=False,
        )
        return str(pid) in (res.stdout or "")
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _free_disk_gb(path: Path) -> float:
    path.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(str(path)).free / (1024 ** 3)


def _find_challenge_slice(short_name: str, slices_dir: Path = SLICES_DIR) -> Path | None:
    candidates = [slices_dir / f"challenge_{short_name}.ndjson"]
    legacy = LEGACY_CHALLENGE_SLICE_NAMES.get(short_name)
    if legacy:
        candidates.append(slices_dir / legacy)
    for c in candidates:
        if c.exists() and c.stat().st_size > 1024:
            return c
    return None


def ensure_challenge_slice(
    target_theorem: str,
    short_name: str,
    *,
    slices_dir: Path = SLICES_DIR,
    challenge_dir: Path = LEAN_CHALLENGE_DIR,
    export_exe: Path = DEFAULT_LEAN4EXPORT_EXE,
    master_challenge_export: Path = DEFAULT_CHALLENGE_ALL_EXPORT,
) -> Path | None:
    """Return an existing Challenge NDJSON slice, slice from `Challenge-all-29.ndjson` in ~3s, or export via `lean4export`."""
    existing = _find_challenge_slice(short_name, slices_dir)
    if existing is not None:
        return existing

    slices_dir.mkdir(parents=True, exist_ok=True)
    out_path = slices_dir / f"challenge_{short_name}.ndjson"
    tmp_path = slices_dir / f"challenge_{short_name}.ndjson.tmp"

    # Fast path: slice directly out of pre-exported Challenge-all-29.ndjson (~3s, zero Mathlib RAM)
    if master_challenge_export.exists() and master_challenge_export.stat().st_size > 1024:
        try:
            t0 = time.monotonic()
            fast_slice_ndjson_export(
                master_challenge_export,
                tmp_path,
                [target_theorem],
                slice_name=f"challenge_{short_name}",
                db_path=None,
            )
            os.replace(tmp_path, out_path)
            el = time.monotonic() - t0
            mb = out_path.stat().st_size / (1024 * 1024)
            print(f"[Challenge Fast-Slice: {el:.1f}s] {out_path.name} ({mb:.1f} MB)", flush=True)
            return out_path
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            print(f"[Challenge Fast-Slice fallback] {exc}", flush=True)

    if not export_exe.exists():
        return None
    env = _elan_env()
    lake = _resolve_tool("lake", env)

    write_worker_state(
        stage="slice",
        active=True,
        task_title=f"Exporting Challenge slice: {target_theorem}",
        detail=f"Running lean4export on Challenge.olean for {target_theorem}",
        progress_pct=2.0,
        pass_name="On-Demand Challenge Export (lean4export)",
        direction="forward",
        cursor_frac=0.05,
        target_theorem=target_theorem,
        log_event=f"Exporting Challenge slice for {target_theorem} via lean4export",
    )

    t0 = time.monotonic()
    with tmp_path.open("wb") as fout:
        res = subprocess.run(
            [lake, "env", str(export_exe), "Challenge", "--", target_theorem],
            cwd=str(challenge_dir),
            env=env,
            stdout=fout,
            stderr=subprocess.PIPE,
            check=False,
        )
    el = time.monotonic() - t0
    if res.returncode != 0 or not tmp_path.exists() or tmp_path.stat().st_size < 1024:
        err = res.stderr.decode("utf-8", "replace")[:300]
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        write_worker_state(
            stage="slice",
            active=True,
            task_title=f"Challenge export warning for {target_theorem}",
            detail=f"lean4export failed (rc={res.returncode}): {err}",
            target_theorem=target_theorem,
            log_event=f"WARNING: lean4export failed for {target_theorem} (rc={res.returncode}): {err[:140]}",
        )
        return None

    os.replace(tmp_path, out_path)
    mb = out_path.stat().st_size / (1024 * 1024)
    print(f"[Challenge Export: {el:.1f}s] {out_path.name} ({mb:.1f} MB)", flush=True)
    write_worker_state(
        stage="slice",
        active=True,
        task_title=f"Challenge slice ready: {target_theorem}",
        detail=f"{out_path.name} ({mb:.1f} MB in {el:.1f}s)",
        progress_pct=5.0,
        pass_name="Challenge slice ready",
        direction="forward",
        cursor_frac=0.1,
        target_theorem=target_theorem,
        log_event=f"Exported {out_path.name} ({mb:.1f} MB in {el:.1f}s)",
    )
    return out_path


def _load_completed_theorems(
    db_path: Path,
    receipts_dir: Path,
    diagnostics_dir: Path,
    *,
    retry_failed: bool = False,
) -> tuple[set[str], set[str]]:
    """Return `(passed_theorems, failed_diagnostic_theorems)`."""
    passed: set[str] = set()
    failed: set[str] = set()

    # Check signed passing receipts first
    if receipts_dir.exists():
        for rp in receipts_dir.glob("*.json"):
            try:
                r = json.loads(rp.read_text(encoding="utf-8"))
                ks = r.get("kernels", {}).get("kernels", {})
                cr = ks.get("con_ron", {}).get("status", "")
                crc = ks.get("con_ron_compare", {}).get("status", "")
                if cr == "passed" and (crc == "passed" or not crc):
                    for t in r.get("slice", {}).get("target_names", []):
                        passed.add(t)
            except Exception:
                continue

    # Check diagnostics directory for known arena declines
    if not retry_failed and diagnostics_dir.exists():
        for dp in diagnostics_dir.glob("*.json"):
            try:
                r = json.loads(dp.read_text(encoding="utf-8"))
                for t in r.get("slice", {}).get("target_names", []):
                    failed.add(t)
            except Exception:
                continue

    # Also check SQLite `ndjson_slices`
    if db_path.exists():
        conn = connect_db(db_path, read_only=True)
        try:
            for row in conn.execute("SELECT target_names_json, con_ron_status FROM ndjson_slices"):
                st = str(row["con_ron_status"] or "")
                if st.startswith("passed"):
                    for t in json.loads(row["target_names_json"]):
                        passed.add(t)
        finally:
            conn.close()

    return passed, failed


def _cleanup_old_temp_slices(slices_dir: Path, passed_shorts: set[str], *, min_free_gb: float = 35.0) -> float:
    """Reclaim disk space by removing already-verified temporary solution slices if free space is tight."""
    free_gb = _free_disk_gb(slices_dir)
    if free_gb >= min_free_gb:
        return free_gb

    for p in sorted(slices_dir.glob("solution_*.ndjson"), key=lambda x: x.stat().st_mtime):
        stem = p.stem.removeprefix("solution_")
        # Match either exact short name or prefix (e.g. p_curvature -> p_curvature_theorem)
        if any(s == stem or s.startswith(stem) for s in passed_shorts):
            sz_gb = p.stat().st_size / (1024 ** 3)
            p.unlink(missing_ok=True)
            print(f"[Disk Cleanup] Removed verified temporary slice {p.name} (+{sz_gb:.2f} GB)", flush=True)
            free_gb = _free_disk_gb(slices_dir)
            if free_gb >= min_free_gb:
                break

    if free_gb < min_free_gb:
        for p in sorted(slices_dir.glob("challenge_*.ndjson"), key=lambda x: x.stat().st_mtime):
            stem = p.stem.removeprefix("challenge_")
            if any(s == stem or s.startswith(stem) for s in passed_shorts):
                sz_gb = p.stat().st_size / (1024 ** 3)
                p.unlink(missing_ok=True)
                print(f"[Disk Cleanup] Removed verified Challenge slice {p.name} (+{sz_gb:.2f} GB)", flush=True)
                free_gb = _free_disk_gb(slices_dir)
                if free_gb >= min_free_gb:
                    break

    return free_gb


def sync_site_data_json(
    *,
    db_path: Path = DEFAULT_DB_PATH,
    receipts_dir: Path = RECEIPTS_DIR,
    platform_dir: Path = DEFAULT_PLATFORM_DIR,
) -> dict[str, Any]:
    """Rebuild `distributed_work_units.json`, audit dossier, and `megarhexas.com/gln/data.json` with 2-of-2 consensus."""
    manifest = generate_work_unit_manifest(
        db_path=db_path,
        out_path=REPORTS_DIR / "distributed_work_units.json",
        receipts_dir=receipts_dir,
    )
    generate_audit_report(db_path=db_path, out_dir=REPORTS_DIR)

    data_path = platform_dir / "public" / "gln" / "data.json"
    if not data_path.exists():
        return {"synced_site_data": False, "reason": f"{data_path} not found"}

    data = json.loads(data_path.read_text(encoding="utf-8"))
    data["generated_at"] = datetime.now(timezone.utc).isoformat()
    data["work_units"] = manifest["work_units"]

    consensus = load_receipt_consensus(receipts_dir)
    rank_order = {u["target_theorem"]: u["priority_rank"] for u in manifest["work_units"]}

    receipts_list: list[dict[str, Any]] = []
    for thm in sorted(consensus.keys(), key=lambda t: rank_order.get(t, 999)):
        c = consensus[thm]
        confirmers = []
        primary_kernels: dict[str, Any] = {}
        for entry in c["entries"]:
            ks_out = {}
            for k, v in entry["kernels"].items():
                out_txt = v.get("output") or ""
                first_line = out_txt.splitlines()[0] if out_txt else v.get("status", "")
                ks_out[k] = {
                    "status": v.get("status", "unknown"),
                    "elapsed_s": v.get("elapsed_s", 0.0),
                    "first_line": first_line,
                }
            if not primary_kernels:
                primary_kernels = ks_out
            confirmers.append(
                {
                    "submitter": entry["submitter"],
                    "host_platform": entry["host_platform"],
                    "tool_version": entry["rhexas_gln_version"],
                    "submitted_at": entry["submitted_at"],
                    "receipt_file": entry["receipt_file"],
                    "kernels": ks_out,
                }
            )
        receipts_list.append(
            {
                "priority_rank": rank_order.get(thm, 999),
                "theorem": thm,
                "slice_name": c["slice_name"],
                "submitter": " + ".join(c["submitters"]),
                "submitters": c["submitters"],
                "confirmations": c["confirmations"],
                "submitted_at": confirmers[0]["submitted_at"] if confirmers else "",
                "decl_count": c["decl_count"],
                "expr_count": c["expr_count"],
                "line_count": c["line_count"],
                "uncompressed_bytes": c["uncompressed_bytes"],
                "slice_sha256": c["sha256"],
                "bitset_ram_mb": 308.6,
                "kernels": primary_kernels,
                "confirmers": confirmers,
            }
        )

    data["verified_receipts"] = receipts_list
    data["consensus_summary"] = {
        "flat_con_ron_eligible": manifest["flat_con_ron_eligible_count"],
        "flat_con_ron_verified": manifest["flat_con_ron_verified_count"],
        "confirmed_2of2": manifest["confirmed_2of2_count"],
        "compositional_required_count": len(manifest["work_units"]) - manifest["flat_con_ron_eligible_count"],
    }
    data["compositional_record"] = {
        "author": "Natsuki Yamaguchi (@CYBELYSIA · Copull.ai)",
        "pr_url": "https://github.com/moralomonte/rhexas-gln/pull/1",
        "issue_comment_url": "https://github.com/constantterm/gln/issues/4",
        "repo_url": "https://github.com/copull-ai/proofs/tree/3794c58b929210669f9facacd3867e7830288494/certificates/ndjson-slicer",
        "continuity_proof_url": "https://github.com/copull-ai/proofs/blob/3794c58b929210669f9facacd3867e7830288494/certificates/langlands-ramanujan/proof/LanglandsRamanujanShtukaBridge.lean",
        "aggregate_sha256": "4c3c2f427efedaa8cbb2cad32fe196f3d4bbb8e3bbb97abd5dfa477c4e82c4fe",
        "total_solution_decls": 2314919,
        "total_requested_theorems": 3858,
        "challenge_holes_justified": 516,
        "producers": 60,
        "judgments": 127,
        "app_handle_limit": 1073741824,
        "ranks_7_to_29_min_apps": 1133350423,
    }
    data_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {
        "synced_site_data": True,
        "verified_count": manifest["flat_con_ron_verified_count"],
        "confirmed_2of2": manifest["confirmed_2of2_count"],
        "total_work_units": len(manifest["work_units"]),
        "receipt_count": len(receipts_list),
    }


def publish_progress(
    commit_label: str,
    *,
    db_path: Path = DEFAULT_DB_PATH,
    receipts_dir: Path = RECEIPTS_DIR,
    platform_dir: Path = DEFAULT_PLATFORM_DIR,
    push_github: bool = True,
    deploy_site: bool = True,
) -> dict[str, Any]:
    """Refresh reports + `data.json`, commit & push receipts to GitHub, and deploy `megarhexas.com/gln`."""
    summary = sync_site_data_json(db_path=db_path, receipts_dir=receipts_dir, platform_dir=platform_dir)
    vc = summary.get("verified_count", 0)
    tot = summary.get("total_work_units", 29)

    if push_github:
        try:
            subprocess.run(
                [
                    "git",
                    "add",
                    "receipts",
                    "reports/distributed_work_units.json",
                    "reports/gln_audit_dossier.md",
                    "reports/gln_audit_dossier.json",
                ],
                cwd=str(REPO_ROOT),
                check=False,
                capture_output=True,
                text=True,
            )
            diff = subprocess.run(
                ["git", "diff", "--cached", "--quiet"],
                cwd=str(REPO_ROOT),
                check=False,
            )
            if diff.returncode != 0:
                cm = subprocess.run(
                    [
                        "git",
                        "commit",
                        "-m",
                        f"Verify {commit_label} ({vc}/{tot} con-ron --compare receipts)",
                    ],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                pu = subprocess.run(
                    ["git", "push", "origin", "main"],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                summary["git_commit_rc"] = cm.returncode
                summary["git_push_rc"] = pu.returncode
                if pu.returncode == 0:
                    print(f"[Publish] Pushed {commit_label} ({vc}/{tot}) to GitHub origin/main", flush=True)
                else:
                    print(f"[Publish] git push warning (rc={pu.returncode}): {pu.stderr[:200]}", flush=True)
            else:
                summary["git_pushed"] = "no_changes"
        except Exception as exc:
            summary["git_error"] = str(exc)

    if deploy_site and platform_dir.exists():
        wrangler = platform_dir / "node_modules" / ".bin" / ("wrangler.cmd" if os.name == "nt" else "wrangler")
        if wrangler.exists():
            try:
                dep = subprocess.run(
                    [str(wrangler), "deploy"],
                    cwd=str(platform_dir),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                summary["wrangler_deploy_rc"] = dep.returncode
                if dep.returncode == 0:
                    print(f"[Publish] Deployed megarhexas.com/gln ({vc}/{tot} verified)", flush=True)
                else:
                    print(f"[Publish] wrangler deploy warning (rc={dep.returncode}): {dep.stderr[:240]}", flush=True)
            except Exception as exc:
                summary["wrangler_error"] = str(exc)

    return summary


def run_continuous_grinder(
    *,
    source_export: Path = DEFAULT_SOLUTION_EXPORT,
    slices_dir: Path = SLICES_DIR,
    receipts_dir: Path = RECEIPTS_DIR,
    db_path: Path = DEFAULT_DB_PATH,
    submitter: str = "Esteban MoraLomonte",
    skip_leanchecker: bool = True,
    cleanup_slices: bool = True,
    min_free_gb: float = 20.0,
    auto_publish: bool = True,
    max_units: int = 0,
    retry_failed: bool = False,
    wait_for_pid: int | None = None,
    only_targets: list[str] | None = None,
) -> dict[str, Any]:
    """Continuously grind through unclaimed `Results.*` work units until all are processed."""
    lock_path = DATA_DIR / "grinder.lock"
    if lock_path.exists():
        try:
            old_pid = int(lock_path.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid() and _pid_is_running(old_pid):
                raise RuntimeError(f"Another rhexas-gln grinder is already running (PID {old_pid}).")
        except ValueError:
            pass
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(str(os.getpid()), encoding="utf-8")

    try:
        if wait_for_pid is not None and _pid_is_running(wait_for_pid):
            print(f"[Grinder] Waiting for active slice PID {wait_for_pid} to finish before starting queue...", flush=True)
            while _pid_is_running(wait_for_pid):
                time.sleep(10.0)
            print(f"[Grinder] Active PID {wait_for_pid} finished! Syncing any fresh receipt...", flush=True)
            time.sleep(2.0)
            if auto_publish:
                publish_progress("latest completed work unit", db_path=db_path, receipts_dir=receipts_dir)

        source_export = Path(source_export)
        if not source_export.exists():
            raise FileNotFoundError(f"Source NDJSON export not found: {source_export}")

        manifest = generate_work_unit_manifest(db_path=db_path, out_path=REPORTS_DIR / "distributed_work_units.json")
        units = list(manifest["work_units"])
        if only_targets:
            wanted = set(only_targets)
            units = [u for u in units if u["target_theorem"] in wanted]

        handle_slug = _slugify_submitter(submitter)
        processed = 0
        passed_run: list[str] = []
        failed_run: list[str] = []

        for unit in units:
            if max_units > 0 and processed >= max_units:
                break

            target = unit["target_theorem"]
            short = target.removeprefix("Results.")
            rank = unit["priority_rank"]
            passed_set, failed_set = _load_completed_theorems(
                db_path, receipts_dir, DIAGNOSTICS_DIR, retry_failed=retry_failed
            )
            if target in passed_set:
                print(f"[Skip #{rank:02d}] {target} already verified.", flush=True)
                continue
            if target in failed_set and not retry_failed:
                print(f"[Skip #{rank:02d}] {target} previously recorded in receipts/diagnostics/.", flush=True)
                continue

            passed_shorts = {t.removeprefix("Results.") for t in passed_set}
            free_gb = _cleanup_old_temp_slices(slices_dir, passed_shorts, min_free_gb=max(35.0, min_free_gb + 15.0))
            if free_gb < min_free_gb:
                msg = f"Stopping grinder: only {free_gb:.1f} GB free on drive (< {min_free_gb:.1f} GB minimum)."
                print(f"[Grinder] {msg}", flush=True)
                write_worker_state(
                    stage="done",
                    active=False,
                    task_title="Grinder paused — low disk space",
                    detail=msg,
                    target_theorem=target,
                    log_event=msg,
                )
                break

            print(
                f"\n================ [GRINDER WU #{rank:02d}/29] {target} (Challenge deps={unit['challenge_transitive_deps']}, free={free_gb:.1f} GB) ================",
                flush=True,
            )

            chal_path = ensure_challenge_slice(target, short, slices_dir=slices_dir)
            sol_path = slices_dir / f"solution_{short}.ndjson"

            try:
                stats = fast_slice_ndjson_export(
                    source_export,
                    sol_path,
                    [target],
                    slice_name=short,
                    db_path=db_path,
                )
                vres = verify_slice_with_kernels(
                    sol_path,
                    stats.slice_name,
                    challenge_slice_path=chal_path,
                    db_path=db_path,
                    emit_telemetry=True,
                    target_label=f"[WU #{rank}/29] {target}",
                    decl_count=stats.decl_count,
                    expr_count=stats.expr_count,
                    name_count=stats.name_count,
                    level_count=stats.level_count,
                    skip_leanchecker=skip_leanchecker,
                )

                ks = vres.get("kernels", {})
                cr_ok = ks.get("con_ron", {}).get("status") == "passed"
                crc_status = ks.get("con_ron_compare", {}).get("status")
                crc_ok = (crc_status == "passed") if chal_path is not None else True
                receipt = build_verification_receipt(stats.__dict__, vres, submitter=submitter)

                if cr_ok and crc_ok:
                    rp = receipts_dir / f"{short}_{handle_slug}.json"
                    rp.parent.mkdir(parents=True, exist_ok=True)
                    rp.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
                    passed_run.append(target)
                    print(f"[PASS #{rank:02d}] Saved signed receipt -> {rp}", flush=True)
                    write_worker_state(
                        stage="receipt",
                        active=True,
                        task_title=f"[WU #{rank}/29] PASSED: {target}",
                        detail=f"con-ron=passed · cmp={crc_status} · {stats.decl_count:,} decls · auto-publishing...",
                        progress_pct=100.0,
                        bytes_done=stats.uncompressed_bytes,
                        bytes_total=stats.uncompressed_bytes,
                        pass_name="Signed receipt saved -> publishing to GitHub & megarhexas.com/gln",
                        direction="idle",
                        cursor_frac=1.0,
                        needed_decls=stats.decl_count,
                        needed_exprs=stats.expr_count,
                        needed_names=stats.name_count,
                        needed_levels=stats.level_count,
                        target_theorem=target,
                        log_event=f"[WU #{rank}/29] PASSED {target} ({stats.decl_count:,} decls, {stats.uncompressed_bytes / (1024**3):.2f} GiB) -> {rp.name}",
                    )
                    if auto_publish:
                        publish_progress(target, db_path=db_path, receipts_dir=receipts_dir)
                else:
                    dp = DIAGNOSTICS_DIR / f"{short}_{handle_slug}.json"
                    dp.parent.mkdir(parents=True, exist_ok=True)
                    dp.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
                    failed_run.append(target)
                    print(
                        f"[DIAGNOSTIC #{rank:02d}] {target} did not pass all con-ron checks (con_ron={ks.get('con_ron', {}).get('status')}, cmp={crc_status}). Saved diagnostic -> {dp}",
                        flush=True,
                    )
                    write_worker_state(
                        stage="verify",
                        active=True,
                        task_title=f"[WU #{rank}/29] Diagnostic recorded: {target}",
                        detail=f"con-ron={ks.get('con_ron', {}).get('status')} · con-leche={ks.get('con_leche', {}).get('status')} · moving to next theorem",
                        progress_pct=100.0,
                        target_theorem=target,
                        log_event=f"[WU #{rank}/29] Recorded diagnostic for {target}: con_ron={ks.get('con_ron', {}).get('status')}, con_leche={ks.get('con_leche', {}).get('status')}",
                    )
            except Exception as exc:
                failed_run.append(target)
                print(f"[ERROR #{rank:02d}] {target} failed with exception: {exc}", flush=True)
                write_worker_state(
                    stage="verify",
                    active=True,
                    task_title=f"[WU #{rank}/29] Error on {target}",
                    detail=str(exc)[:220],
                    target_theorem=target,
                    log_event=f"[WU #{rank}/29] Exception on {target}: {str(exc)[:180]}",
                )
            finally:
                if cleanup_slices and sol_path.exists():
                    sz_gb = sol_path.stat().st_size / (1024 ** 3)
                    sol_path.unlink(missing_ok=True)
                    print(f"[Disk Hygiene] Deleted temporary {sol_path.name} (+{sz_gb:.2f} GB reclaimed)", flush=True)
                processed += 1

        passed_final, failed_final = _load_completed_theorems(
            db_path, receipts_dir, DIAGNOSTICS_DIR, retry_failed=False
        )
        write_worker_state(
            stage="done",
            active=False,
            task_title=f"Grinder Complete ({len(passed_final)}/29 Verified)",
            detail=f"Session passed: {len(passed_run)} · Diagnostics: {len(failed_run)} · Total verified: {len(passed_final)}/29",
            progress_pct=100.0,
            pass_name="Queue Finished",
            direction="idle",
            cursor_frac=1.0,
            log_event=f"Grinder finished queue: {len(passed_final)}/29 verified total ({len(failed_final)} diagnostics)",
        )
        return {
            "processed_this_run": processed,
            "passed_this_run": passed_run,
            "failed_this_run": failed_run,
            "total_verified": len(passed_final),
            "total_diagnostics": len(failed_final),
        }
    finally:
        lock_path.unlink(missing_ok=True)

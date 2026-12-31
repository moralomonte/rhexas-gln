"""Phase 2 Distributed Verification Manifest, Zstd Streamer & Signed Receipt Builder for Mega Rhexas."""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import zstandard as zstd

from rhexas_gln import DEFAULT_DB_PATH, EXPECTED_SHA256, GLN_COMMIT, GLN_REPO, REPO_ROOT, REPORTS_DIR, SUTHERLAND_URL, __version__
from rhexas_gln.db import connect_db

SUTHERLAND_EXPORT_URL = f"{SUTHERLAND_URL}exports/Results-solution.ndjson.zst"
SUTHERLAND_EXPORT_SHA256_ZST = "257599ce1ff67123c6f83d8e811325f8a4a8e78fc0b979e37ea6f631adcb9594"
SUTHERLAND_EXPORT_SHA256_RAW = "c3072ccce91fe4e6e9cd4019a5508ec39d721cca6058f24f0f20f2fb586dc5c7"

# Ranks 1-6 are the complete set of headline cones fitting unmodified con-ron v4.37.1's
# 2^30 (1,073,741,824) persistent App-handle limit; ranks 7-29 share >= 1,133,350,423 distinct
# App nodes and require compositional cut-discharged checking (proved by @CYBELYSIA / Copull.ai).
FLAT_CON_RON_MAX_RANK = 6
COMPOSITIONAL_ARENA_NOTE = (
    "Exceeds con-ron v4.37.1 single-file 2^30 App-handle limit (>=1,133,350,423 distinct App nodes); "
    "checked compositionally via 60-producer cut discharge (copull-ai/proofs)."
)


def load_receipt_consensus(receipts_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Aggregate all passing signed receipts by theorem and compute 2-of-2 SHA-256 consensus."""
    rdir = receipts_dir if receipts_dir is not None else (REPO_ROOT / "receipts")
    by_thm_sha: dict[str, dict[str, list[dict[str, Any]]]] = {}
    if not rdir.exists():
        return {}

    for rp in sorted(rdir.glob("*.json")):
        try:
            r = json.loads(rp.read_text(encoding="utf-8"))
        except Exception:
            continue
        sl = r.get("slice") or {}
        ks = (r.get("kernels") or {}).get("kernels") or {}
        if ks.get("con_ron", {}).get("status") != "passed":
            continue
        crc = ks.get("con_ron_compare", {}).get("status")
        if crc is not None and crc != "passed":
            continue
        sha = str(sl.get("sha256") or "").lower()
        targets = sl.get("target_names") or []
        if not sha or not targets:
            continue
        thm = str(targets[0])
        by_thm_sha.setdefault(thm, {}).setdefault(sha, []).append(
            {
                "receipt_file": rp.name,
                "submitter": str(r.get("submitter") or "unknown"),
                "host_platform": str(r.get("host_platform") or ""),
                "rhexas_gln_version": str(r.get("rhexas_gln_version") or ""),
                "submitted_at": str(r.get("submitted_at") or ""),
                "slice": sl,
                "kernels": ks,
            }
        )

    consensus: dict[str, dict[str, Any]] = {}
    for thm, sha_groups in by_thm_sha.items():
        # Pick the SHA-256 with the most distinct submitters (tie-break by earliest submission)
        best_sha = ""
        best_entries: list[dict[str, Any]] = []
        best_key: tuple[int, str] = (-1, "")
        for sha, entries in sha_groups.items():
            dedup: dict[str, dict[str, Any]] = {}
            for e in sorted(entries, key=lambda x: x["submitted_at"]):
                sub_key = e["submitter"].strip().lower()
                if sub_key not in dedup:
                    dedup[sub_key] = e
            uniq = list(dedup.values())
            earliest = uniq[0]["submitted_at"] if uniq else ""
            key = (len(uniq), "" if not earliest else earliest)
            if len(uniq) > best_key[0] or (len(uniq) == best_key[0] and (not best_key[1] or earliest < best_key[1])):
                best_key = (len(uniq), earliest)
                best_sha = sha
                best_entries = uniq

        if not best_entries:
            continue
        canonical_sl = best_entries[0]["slice"]
        consensus[thm] = {
            "theorem": thm,
            "slice_name": canonical_sl.get("slice_name", thm.removeprefix("Results.")),
            "sha256": best_sha,
            "confirmations": len(best_entries),
            "submitters": [e["submitter"] for e in best_entries],
            "decl_count": canonical_sl.get("decl_count", 0),
            "expr_count": canonical_sl.get("expr_count", 0),
            "line_count": canonical_sl.get("line_count", 0),
            "uncompressed_bytes": canonical_sl.get("uncompressed_bytes", 0),
            "entries": best_entries,
        }
    return consensus


def generate_work_unit_manifest(
    db_path: Path = DEFAULT_DB_PATH,
    out_path: Path = REPORTS_DIR / "distributed_work_units.json",
    receipts_dir: Path | None = None,
) -> dict[str, Any]:
    """Build a 29-unit per-theorem distributed verification manifest for Mega Rhexas volunteers.

    Each work unit corresponds to one headline theorem in `Results.*`, ordered from smallest
    transitive Challenge.lean dependency cone to largest. Incorporates 2-of-2 independent
    receipt consensus and marks ranks 7-29 as requiring compositional cut-discharged checks
    due to con-ron v4.37.1's 2^30 persistent App-handle limit.
    """
    conn = connect_db(db_path, read_only=True)
    try:
        rows = conn.execute(
            """
            SELECT full_name, line_start, line_end, clause_count, transitive_deps_count,
                   custom_defs_count, custom_structures_count, comparator_deps_count, mathlib_hooks_json
            FROM headline_theorems
            ORDER BY transitive_deps_count ASC, line_start ASC
            """
        ).fetchall()

        slices_by_target: dict[str, dict[str, Any]] = {}
        for sr in conn.execute("SELECT * FROM ndjson_slices"):
            for t in json.loads(sr["target_names_json"]):
                slices_by_target[t] = dict(sr)
    finally:
        conn.close()

    consensus = load_receipt_consensus(receipts_dir)
    units: list[dict[str, Any]] = []
    for idx, r in enumerate(rows, 1):
        fn = r["full_name"]
        short = fn.removeprefix("Results.")
        sl = slices_by_target.get(fn)
        cons = consensus.get(fn)
        flat_eligible = idx <= FLAT_CON_RON_MAX_RANK

        confirmations = int(cons["confirmations"]) if cons else 0
        submitters = list(cons["submitters"]) if cons else []
        sha = cons["sha256"] if cons else (sl["sha256"] if sl else None)

        if confirmations >= 2:
            status = "2-of-2 confirmed"
        elif confirmations == 1:
            status = "1-of-2 verified"
        elif sl and str(sl.get("con_ron_status", "")).startswith("passed"):
            status = str(sl["con_ron_status"])
            confirmations = max(1, confirmations)
        elif not flat_eligible:
            status = "compositional_required"
        else:
            status = "unclaimed"

        units.append(
            {
                "unit_id": f"gln-wu-{idx:02d}-{short}",
                "priority_rank": idx,
                "target_theorem": fn,
                "challenge_lines": [r["line_start"], r["line_end"]],
                "clause_count": r["clause_count"],
                "challenge_transitive_deps": r["transitive_deps_count"],
                "challenge_custom_defs": r["custom_defs_count"],
                "challenge_custom_structs": r["custom_structures_count"],
                "mathlib_hooks": json.loads(r["mathlib_hooks_json"]),
                "flat_con_ron_eligible": flat_eligible,
                "arena_note": None if flat_eligible else COMPOSITIONAL_ARENA_NOTE,
                "confirmations": confirmations,
                "submitters": submitters,
                "slice_status": status,
                "slice_sha256": sha,
                "volunteer_command": (
                    f"rhexas-gln slice-ndjson --source Results-solution.ndjson "
                    f"--output slices/{short}.ndjson --targets {fn} --name {short} --verify --skip-leanchecker"
                    if flat_eligible
                    else "Requires compositional cut-discharged verification (see copull-ai/proofs)"
                ),
            }
        )

    confirmed_2of2 = sum(1 for u in units if u["confirmations"] >= 2)
    flat_verified = sum(1 for u in units if u["flat_con_ron_eligible"] and u["confirmations"] >= 1)

    manifest = {
        "schema_version": "mega-rhexas-math-wu/1.1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generator": f"rhexas-gln/{__version__}",
        "target_repo": GLN_REPO,
        "target_commit": GLN_COMMIT,
        "challenge_sha256": EXPECTED_SHA256["Challenge.lean"],
        "comparator_sha256": EXPECTED_SHA256["comparator.json"],
        "source_export": {
            "url": SUTHERLAND_EXPORT_URL,
            "compressed_sha256": SUTHERLAND_EXPORT_SHA256_ZST,
            "uncompressed_sha256": SUTHERLAND_EXPORT_SHA256_RAW,
            "compressed_gb": 12.2,
            "uncompressed_gb": 99.7,
            "why_split": (
                "Andrew V. Sutherland's MIT check machine reported that con-ron (Lean v4.37.0-rc2) "
                "declined the monolithic 99.7 GB export at 69% due to expression arena capacity. "
                "Ranks 1-6 fit cleanly in standalone flat con-ron slices (<=75.6M exprs) on 16-32 GB PCs; "
                "ranks 7-29 share >=1.133B distinct App nodes (>2^30 handle limit) and were verified "
                "compositionally via 60-producer cut discharge by Natsuki Yamaguchi (@CYBELYSIA / Copull.ai)."
            ),
        },
        "total_work_units": len(units),
        "flat_con_ron_eligible_count": FLAT_CON_RON_MAX_RANK,
        "flat_con_ron_verified_count": flat_verified,
        "confirmed_2of2_count": confirmed_2of2,
        "work_units": units,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def decompress_export_with_sha256(
    zst_path: Path,
    out_ndjson_path: Path,
    *,
    verify_sutherland_hash: bool = True,
) -> dict[str, Any]:
    """Stream-decompress a `.ndjson.zst` archive in constant RAM while computing SHA-256 and emitting live telemetry."""
    import time
    from rhexas_gln.telemetry import SUTHERLAND_RAW_BYTES, write_worker_state

    zst_path = Path(zst_path)
    out_ndjson_path = Path(out_ndjson_path)
    out_ndjson_path.parent.mkdir(parents=True, exist_ok=True)

    dctx = zstd.ZstdDecompressor()
    h_raw = hashlib.sha256()
    total_out = 0
    t0 = time.monotonic()
    last_emit = 0.0

    write_worker_state(
        stage="decompress",
        active=True,
        task_title="Decompressing Results-solution.ndjson.zst -> 99.7 GB NDJSON",
        detail="Streaming zstd decompression + live SHA-256 hashing",
        progress_pct=0.0,
        bytes_done=0,
        bytes_total=SUTHERLAND_RAW_BYTES,
        pass_name="Zstd Stream Decompress",
        direction="forward",
        cursor_frac=0.0,
        log_event=f"Started streaming decompression of {zst_path.name}",
    )

    with zst_path.open("rb") as fin, out_ndjson_path.open("wb") as fout:
        with dctx.stream_reader(fin) as reader:
            while True:
                chunk = reader.read(8 << 20)
                if not chunk:
                    break
                fout.write(chunk)
                h_raw.update(chunk)
                total_out += len(chunk)
                now = time.monotonic()
                if now - last_emit >= 0.75:
                    elapsed = max(0.01, now - t0)
                    rate = (total_out / (1024 * 1024)) / elapsed
                    pct = min(99.9, 100.0 * total_out / SUTHERLAND_RAW_BYTES)
                    eta = ((SUTHERLAND_RAW_BYTES - total_out) / (1024 * 1024) / rate) if rate > 1.0 else None
                    write_worker_state(
                        stage="decompress",
                        active=True,
                        task_title="Decompressing Results-solution.ndjson.zst -> 99.7 GB NDJSON",
                        detail=f"{total_out / 1e9:.2f} GB written ({rate:.0f} MB/s)",
                        progress_pct=pct,
                        bytes_done=total_out,
                        bytes_total=SUTHERLAND_RAW_BYTES,
                        rate_mb_s=rate,
                        eta_s=eta,
                        pass_name="Zstd Stream Decompress + SHA-256",
                        direction="forward",
                        cursor_frac=pct / 100.0,
                    )
                    last_emit = now

    raw_sha = h_raw.hexdigest().lower()
    match = (raw_sha == SUTHERLAND_EXPORT_SHA256_RAW) if verify_sutherland_hash else None
    write_worker_state(
        stage="decompress",
        active=False,
        task_title="Decompression complete",
        detail=f"{total_out / 1e9:.2f} GB | SHA-256 match={match}",
        progress_pct=100.0,
        bytes_done=total_out,
        bytes_total=total_out,
        pass_name="Complete",
        direction="idle",
        cursor_frac=1.0,
        log_event=f"Decompressed {total_out / 1e9:.2f} GB | sha256={raw_sha[:16]}... match={match}",
    )
    return {
        "source_zst": str(zst_path),
        "output_ndjson": str(out_ndjson_path),
        "uncompressed_bytes": total_out,
        "uncompressed_sha256": raw_sha,
        "matches_sutherland_raw_sha256": match,
    }


def build_verification_receipt(
    slice_stats: dict[str, Any],
    kernel_results: dict[str, Any],
    *,
    submitter: str = "Esteban MoraLomonte",
) -> dict[str, Any]:
    """Create a self-contained JSON verification receipt suitable for Mega Rhexas coordinator submission."""
    return {
        "schema_version": "mega-rhexas-math-receipt/1.0",
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "submitter": submitter,
        "host_platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "rhexas_gln_version": __version__,
        "target_repo": GLN_REPO,
        "target_commit": GLN_COMMIT,
        "challenge_sha256": EXPECTED_SHA256["Challenge.lean"],
        "slice": slice_stats,
        "kernels": kernel_results,
    }

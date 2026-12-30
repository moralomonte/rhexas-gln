"""Phase 2 Distributed Verification Manifest, Zstd Streamer & Signed Receipt Builder for Mega Rhexas."""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import zstandard as zstd

from rhexas_gln import DEFAULT_DB_PATH, EXPECTED_SHA256, GLN_COMMIT, GLN_REPO, REPORTS_DIR, SUTHERLAND_URL, __version__
from rhexas_gln.db import connect_db

SUTHERLAND_EXPORT_URL = f"{SUTHERLAND_URL}exports/Results-solution.ndjson.zst"
SUTHERLAND_EXPORT_SHA256_ZST = "257599ce1ff67123c6f83d8e811325f8a4a8e78fc0b979e37ea6f631adcb9594"
SUTHERLAND_EXPORT_SHA256_RAW = "c3072ccce91fe4e6e9cd4019a5508ec39d721cca6058f24f0f20f2fb586dc5c7"


def generate_work_unit_manifest(
    db_path: Path = DEFAULT_DB_PATH,
    out_path: Path = REPORTS_DIR / "distributed_work_units.json",
) -> dict[str, Any]:
    """Build a 29-unit per-theorem distributed verification manifest for Mega Rhexas volunteers.

    Each work unit corresponds to one headline theorem in `Results.*`, ordered from smallest
    transitive Challenge.lean dependency cone to largest so volunteers with 16–32 GB RAM
    can immediately claim and `con-ron`-verify the smallest cones first.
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

    units: list[dict[str, Any]] = []
    for idx, r in enumerate(rows, 1):
        fn = r["full_name"]
        short = fn.removeprefix("Results.")
        sl = slices_by_target.get(fn)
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
                "slice_status": sl["con_ron_status"] if sl else "unclaimed",
                "slice_sha256": sl["sha256"] if sl else None,
                "volunteer_command": (
                    f"rhexas-gln slice-ndjson --source Results-solution.ndjson "
                    f"--output slices/{short}.ndjson --targets {fn} --name {short} --verify"
                ),
            }
        )

    manifest = {
        "schema_version": "mega-rhexas-math-wu/1.0",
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
                "Slicing per-theorem cones with dense ID renumbering allows con-ron and 16-32 GB "
                "volunteer PCs to check each theorem independently."
            ),
        },
        "total_work_units": len(units),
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

# Contributing to Distributed `con-ron` Verification of `constantterm/gln`

Mega Rhexas uses a **2-of-2 Independent Confirmation** rule: a headline theorem in [`reports/distributed_work_units.json`](reports/distributed_work_units.json) is marked **Independently Confirmed (2/2)** once two independent contributors submit matching SHA-256 slice hashes and `exit 0` verdicts from `con-ron` and `con-ron --compare`.

## Requirements
- **RAM**: 16–32 GB (slicing uses ~310–360 MB RAM via LLVM bitsets + succinct `rank1` renumbering; `con-ron` uses ~2–8 GB depending on theorem cone size).
- **Lean Toolchain**: `elan` with `leanprover/lean4:v4.37.1` (bundles `con-ron`, `con-leche`, and `leanchecker`).
- **Python**: 3.11+ (`pip install -e .`).
- **Disk**: ~120 GB temporary space if decompressing Sutherland's full `Results-solution.ndjson.zst` locally (you can delete the 99.7 GB uncompressed file right after slicing).

## Step-by-Step Volunteer Workflow

1. **Pick a work unit** from [`reports/distributed_work_units.json`](reports/distributed_work_units.json) (e.g. `Results.genericTempered`, `Results.arthurForm`, `Results.p_curvature_theorem` for 2-of-2 confirmation, `Results.ramanujan_selberg`, `Results.riemann_hypothesis_standard_and_pairs`).
2. **Download & verify Sutherland's export**:
   ```bash
   curl -C - -L https://math.mit.edu/~drew/gln/exports/Results-solution.ndjson.zst -o Results-solution.ndjson.zst
   rhexas-gln decompress-export --source Results-solution.ndjson.zst --output Results-solution.ndjson
   ```
   Confirm `matches_sutherland_raw_sha256: true` (`c3072ccce91fe4e6e9cd4019a5508ec39d721cca6058f24f0f20f2fb586dc5c7`).
3. **Slice & verify with `con-ron` + `con-leche`** (add `--skip-leanchecker` if you want to skip the slower single-threaded C++ `leanchecker` and run the fast multi-threaded `con-ron` / `con-leche` checks in ~3–5 minutes):
   ```bash
   rhexas-gln slice-ndjson \
     --source Results-solution.ndjson \
     --output slices/<short_name>.ndjson \
     --targets Results.<short_name> \
     --name <short_name> \
     --verify \
     --compare-challenge data/slices/challenge_<short_name>.ndjson \
     --receipt receipts/<short_name>_<your_handle>.json \
     --submitter "<your_handle>"
   ```
4. **Submit a Pull Request** adding only your small JSON file under `receipts/<short_name>_<your_handle>.json`.

## Contributing Additional Lean 4 Bridge Theorems
You can also contribute pure-Mathlib implication or non-vacuity proofs in [`lean_challenge/Audit/Bridges.lean`](lean_challenge/Audit/Bridges.lean) without downloading the 99.7 GB export at all — just build `Challenge.lean` (`lake exe cache get && lake build Challenge`) and verify with `rhexas-gln verify-bridges` confirming zero local `sorry` warnings and strictly standard axioms.

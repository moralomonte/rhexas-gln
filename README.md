# Mega Rhexas Formal Math Observatory (`rhexas-gln`)

Independent statement-fidelity auditor, Lean 4 bridge-theorem workbench, and streaming LLVM NDJSON export slicer for [`constantterm/gln`](https://github.com/constantterm/gln) (`commit 2e2c0bfdd88e`), pinned directly against Andrew V. Sutherland's MIT verification record ([`math.mit.edu/~drew/gln/`](https://math.mit.edu/~drew/gln/)).

- **Author**: Esteban MoraLomonte (Independent Researcher, ORCID `0009-0006-8838-7140`, `mora@moralomonte.com`)
- **Live Status & Volunteer Board**: https://megarhexas.com/gln
- **License**: AGPL-3.0-or-later

---

## Headline Verified Results: Independent `con-ron` + `con-ron --compare` Verdicts (`2 / 29` Headlines)

On Andrew V. Sutherland's MIT check server, `con-ron` and `con-ron --compare` returned **`no verdict`** on the monolithic 99.74 GB (`1,714,615,667`-line, `2,314,919`-declaration) export because it exceeded `con-ron`'s expression arena at 69% (`declined: arena: expr constructor at capacity`). Sutherland noted that *"Checking the whole export with con-ron needs it to be split into smaller exports, which has not been done."*

Using **`rhexas-gln`** on a **32 GB RAM consumer Windows PC**, we streamed Sutherland's SHA-256-verified 99.74 GB `Results-solution.ndjson` (`c3072ccc...`) using only **308.6 MB** of bitset + `rank1` succinct-index RAM, sliced minimal self-contained dependency cones, and verified **2 headline theorems** end-to-end across independent Lean 4 kernels:

### 1. `Results.p_curvature_theorem` (Grothendieck–Katz $p$-curvature conjecture — 5/5 kernels)
- **Slice**: `214,116` declarations, `65,990,471` expressions, `3,720,081,366` bytes (`3.46 GiB` — 3.7% of full export)
- **Slice SHA-256**: `f2bb701e316a12e978038f022d702f3cf25f9950ee391c6c84ed88fc8197b8da`
- **Receipt**: [`receipts/p_curvature_theorem_moralomonte.json`](receipts/p_curvature_theorem_moralomonte.json)

| Check (Lean `v4.37.1`) | Verdict | Wall Time | Output |
| --- | --- | ---: | --- |
| `con-ron` | **PASS (`exit 0`)** | 106.5 s | `con-ron: accepted 214116 declarations (--verified)` |
| `con-ron --compare` | **PASS (`exit 0`)** | 111.7 s | `con-ron: accepted 29033 declarations, 1 axioms justified by the solution ... theorem Results.p_curvature_theorem justified by the solution` |
| `con-leche` | **PASS (`exit 0`)** | 53.8 s | `con-leche: accepted 214116 declarations (--verified)` |
| `con-leche --compare` | **PASS (`exit 0`)** | 58.9 s | `con-leche: theorem Results.p_curvature_theorem justified by the solution` |
| `leanchecker` | **PASS (`exit 0`)** | 1465.3 s | `Lean default kernel accepts the solution` |

### 2. `Results.arthurForm` (Arthur's Endoscopic Classification / Global Arthur Packets — 4/4 fast kernels)
- **Slice**: `197,008` declarations, `65,941,173` expressions, `3,690,948,180` bytes (`3.44 GiB` — 3.7% of full export)
- **Slice SHA-256**: `690732fe833ec3c686752e8aed928f3a486966d786394cb8abbb7ffe80dbc4ed`
- **Receipt**: [`receipts/arthurForm_moralomonte.json`](receipts/arthurForm_moralomonte.json)

| Check (Lean `v4.37.1`) | Verdict | Wall Time | Output |
| --- | --- | ---: | --- |
| `con-ron` | **PASS (`exit 0`)** | 118.8 s | `con-ron: accepted 197008 declarations (--verified)` |
| `con-ron --compare` | **PASS (`exit 0`)** | 121.0 s | `con-ron: accepted 37662 declarations, 3 axioms justified by the solution` (`ArthurParameters.Chevalley.matrixAt_exp`, `ArthurParameters.Split.matrixAt_torus`, `Results.arthurForm`) |
| `con-leche` | **PASS (`exit 0`)** | 73.7 s | `con-leche: accepted 197008 declarations (--verified)` |
| `con-leche --compare` | **PASS (`exit 0`)** | 78.6 s | `con-leche: accepted 37662 declarations, 3 axioms justified by the solution` |

---

## Statement-Fidelity Audit & Lean 4 Bridge Theorems (`Challenge.lean`)

1. **Full Index & Zero Soundness Smells**: Parsed all **37,779 lines**, **644 `new_file` sections**, **5,230 declarations**, **22,793 internal edges**, and **29 `Results.*` headline theorems** (exact SHA-256 match with Sutherland's `Challenge.lean` and `comparator.json`):
   - **0** custom `axiom`s
   - **0** unlisted `sorry`s (100% matched against `comparator.json`)
   - **0** unused top-level explicit binders
2. **8/8 Machine-Checked Lean 4 Bridge & Non-Vacuity Proofs** ([`lean_challenge/Audit/Bridges.lean`](lean_challenge/Audit/Bridges.lean), compiled against `Challenge.olean` under pinned Lean `v4.34.1` + Mathlib `v4.34.1`, zero `sorry` in our proofs):
   - **Pure-axiom (`[propext, Classical.choice, Quot.sound]`, zero `sorryAx`)**:
     - `RhexasAudit.bridge_grothendieck_p_curvature_over_Q` — directly from `type_of% @Results.p_curvature_theorem` into pure Mathlib `Polynomial`, `Matrix`, `PowerSeries`, and `IsAlgebraic`.
     - `RhexasAudit.bridge_rh_critical_strip_nonvanishing` — `_root_.RiemannHypothesis` → `riemannZeta s ≠ 0` off `Re(s) = 1/2` in `0 < Re(s) < 1`.
     - `RhexasAudit.bridge_selberg_isolated_clean` — isolated Γ₀(N) Maass cusp-form Selberg 1/4 bound.
   - **Direct `type_of% @Results.*` bridges & non-vacuity**:
     - `bridge_riemann_hypothesis_mathlib` (`Results.riemann_hypothesis_standard_and_pairs` → Mathlib `_root_.RiemannHypothesis`)
     - `bridge_grand_riemann_strip_nonvanishing` (`Results.grandRiemann` → critical-strip non-vanishing)
     - `nonvacuity_local_langlands_data` (`Results.words` → `∃ a ε rec, IsLocalLanglandsData a ε rec`, discharging vacuity for all 11 universally quantified Langlands/GRH/Ramanujan/Hasse–Weil headline theorems)
     - `bridge_selberg_eigenvalue_quarter` (`Results.ramanujan_selberg` → classical Selberg 1/4 bound for arbitrary complex $\mu$ without Hecke hypothesis)
     - `bridge_nonvacuous_grand_riemann_over_Q` (`Results.words ∧ Results.riemann_hypothesis_standard_and_pairs` → concrete inhabited `(a, ε, rec)` satisfying both `IsLocalLanglandsData` and `GrandRiemann ε rec ℚ`)
3. **Calibrated Spec-Smell Findings** ([`reports/gln_audit_dossier.md`](reports/gln_audit_dossier.md)):
   - Reproduced all 3 items from Issue #118 (`IsExact.summands` L19515, `Field.IsPure` L24165, `HasLocalLAndEpsilonFactors` L8226).
   - Identified **2 additional spec points**:
     - **`MainClauses.ArithmeticGeometry.Purity.IsIntegralSummand` (L31715)**: existentially quantifies complement `U' : Gal(AlgebraicClosure F/F) →* GL (Fin d) (PadicAlgCl ℓ)` as a bare monoid homomorphism rather than `Rep F ℓ d` / `Continuous U'` (unlike `U` and `V`; note the trace relation with continuous `V` and `U` keeps the reverse direction unaffected while the forward direction omits explicit continuity on `U'`).
     - **`MainClauses.ArithmeticGeometry.IsPure` (L22316)**: sibling purity predicate also defined with `∃ᶠ ... in cofinite`.

---

## Join the Distributed `con-ron` Verification (27 Remaining Work Units)

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`reports/distributed_work_units.json`](reports/distributed_work_units.json). Any machine with **16–32 GB RAM** (plus ~120 GB temporary scratch disk if slicing from Sutherland's `.zst`, or <10 GB if verifying a pre-sliced bundle) can independently verify one of the remaining 27 `Results.*` headline theorems with **`con-ron` + `con-ron --compare`** and submit a 2 KB JSON receipt via Pull Request. Two independent matching SHA-256 receipts promote a theorem to **2-of-2 Independently Confirmed**.

```bash
# 1. Install rhexas-gln (Python 3.11+)
python -m venv .venv
.venv/bin/pip install -e .        # Windows: .venv\Scripts\pip.exe install -e .

# 2. Verify SHA-256 provenance, index Challenge.lean, run calibrated spec audit, launch Workbench UI
rhexas-gln status
rhexas-gln index
rhexas-gln audit
rhexas-gln ui                     # Opens http://127.0.0.1:8765 (Live Worker + 5 Audit Tabs)

# 3. Decompress Sutherland's Results-solution.ndjson.zst (verifying raw SHA-256)
rhexas-gln decompress-export --source Results-solution.ndjson.zst --output Results-solution.ndjson

# 4. Slice & verify any unclaimed theorem from reports/distributed_work_units.json
#    (use --skip-leanchecker for a fast ~3-5 minute con-ron + con-leche run!)
rhexas-gln slice-ndjson \
  --source Results-solution.ndjson \
  --output slices/genericTempered.ndjson \
  --targets Results.genericTempered \
  --name genericTempered \
  --verify \
  --skip-leanchecker \
  --compare-challenge data/slices/challenge_genericTempered.ndjson \
  --receipt receipts/genericTempered_<your_handle>.json \
  --submitter "<your_handle>"
```

# Mega Rhexas Formal Math Observatory (`rhexas-gln`)

Independent statement-fidelity auditor, Lean 4 bridge-theorem workbench, and streaming LLVM NDJSON export slicer for [`constantterm/gln`](https://github.com/constantterm/gln) (`commit 2e2c0bfdd88e`), pinned directly against Andrew V. Sutherland's MIT verification record ([`math.mit.edu/~drew/gln/`](https://math.mit.edu/~drew/gln/)).

- **Author**: Esteban MoraLomonte (Independent Researcher, ORCID `0009-0006-8838-7140`, `mora@moralomonte.com`)
- **Live Status & Volunteer Board**: https://megarhexas.com/gln
- **License**: AGPL-3.0-or-later

---

## Headline Verified Results: Independent `con-ron` + `con-ron --compare` Consensus

On Andrew V. Sutherland's MIT check server, `con-ron` and `con-ron --compare` returned **`no verdict`** on the monolithic 99.74 GB (`1,714,615,667`-line, `2,314,919`-declaration) export because it exceeded `con-ron`'s expression arena at 69% (`declined: arena: expr constructor at capacity`).

Using **`rhexas-gln`** on a **32 GB RAM consumer Windows PC** (Python / Numba LLVM bitset + succinct `rank1` slicer, ~308.6 MB bitset RAM), alongside an **independent Linux / C99 streaming implementation** contributed by **Natsuki Yamaguchi (`@CYBELYSIA` · Copull.ai)** in [PR #1](https://github.com/moralomonte/rhexas-gln/pull/1), we achieved **byte-for-byte SHA-256 identical independent confirmations** across all flat-`con-ron`-eligible headline cones (**Ranks 1–6**, all passing standalone & `--compare` in both `con-ron` and `con-leche` from Lean `v4.37.1`):

| Rank | Headline Theorem (`Results.*`) | Decls | Exprs | Uncompressed Bytes | Canonical Slice SHA-256 | Independent Confirmers |
| ---: | --- | ---: | ---: | ---: | --- | --- |
| 1 | `Results.genericTempered` | 196,844 | 66,502,843 | 3,720,585,242 | `0c29ee0327d54c6f…` | **2-of-2** (`Esteban MoraLomonte` + `CYBELYSIA`) |
| 2 | `Results.arthurForm` | 197,008 | 65,941,173 | 3,690,948,180 | `690732fe833ec3c6…` | **2-of-2** (`Esteban MoraLomonte` + `CYBELYSIA`) |
| 3 | `Results.p_curvature_theorem` *(+ `leanchecker`)* | 214,116 | 65,990,471 | 3,720,081,366 | `f2bb701e316a12e9…` | **2-of-2** (`Esteban MoraLomonte` + `CYBELYSIA`) |
| 4 | `Results.points_are_zeros_definition` | 163,270 | 51,865,006 | 2,919,102,431 | `3fa40eaf02b6bb25…` | **2-of-2** (`Esteban MoraLomonte` + `CYBELYSIA`) |
| 5 | `Results.shtukas_definition` | 221,906 | 75,613,898 | 4,260,165,332 | `79336b76e37e8af4…` | **2-of-2** (`Esteban MoraLomonte` + `CYBELYSIA`) |
| 6 | `Results.periodRings` | 67,206 | 12,956,049 | 716,980,304 | `9011c4872147e782…` | **2-of-2** (`Esteban MoraLomonte` + `CYBELYSIA`) |

All signed receipts live under [`receipts/`](receipts/).

### Why Ranks 7–29 Exceed Single-File `con-ron` (Full Compositional Verification)
In [PR #1](https://github.com/moralomonte/rhexas-gln/pull/1) and [`constantterm/gln#4`](https://github.com/constantterm/gln/issues/4), `@CYBELYSIA` proved that **Ranks 1–6 are the complete set of headline cones that fit inside unmodified `con-ron` v4.37.1's flat single-file arena**:
- Every cone in **Ranks 7–29** (`section_conjecture_theorem`, `riemann_hypothesis_standard_and_pairs`, `ramanujan_selberg`, `grandRiemann`, etc.) shares a dependency core requiring at least **`1,133,350,423` distinct `App` nodes** — exceeding `con-ron`'s hard 32-bit handle limit (`2^30 = 1,073,741,824`) by **`59,608,599` slots** regardless of available RAM.
- Using a **60-producer compositional cut-discharged partition** (127 unmodified `con-ron` judgments, all returning exit 0), `@CYBELYSIA` checked all **2,314,919 solution declarations** and all **3,858 requested theorems** (justifying all **516** direct Challenge holes; aggregate SHA-256 `4c3c2f427efedaa8…`; see [`copull-ai/proofs`](https://github.com/copull-ai/proofs/tree/3794c58b929210669f9facacd3867e7830288494/certificates/ndjson-slicer)).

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
     - **`MainClauses.ArithmeticGeometry.Purity.IsIntegralSummand` (L31715)**: existentially quantifies complement `U' : Gal(AlgebraicClosure F/F) →* GL (Fin d) (PadicAlgCl ℓ)` as a bare monoid homomorphism rather than `Rep F ℓ d` / `Continuous U'` (unlike `U` and `V`). Follow-up Lean 4.36.0 + $\ell=5$ analysis by `@CYBELYSIA` ([`LanglandsRamanujanShtukaBridge.lean`](https://github.com/copull-ai/proofs/blob/3794c58b929210669f9facacd3867e7830288494/certificates/langlands-ramanujan/proof/LanglandsRamanujanShtukaBridge.lean)) confirmed that a continuous semisimple replacement of the same dimension always exists, while a specific extension witness `U'` can still be discontinuous.
     - **`MainClauses.ArithmeticGeometry.IsPure` (L22316)**: sibling purity predicate also defined with `∃ᶠ ... in cofinite`.

---

## Independent Replication & Distributed Verification (`rhexas-gln`)

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`reports/distributed_work_units.json`](reports/distributed_work_units.json). Any machine with **16–32 GB RAM** can independently replicate any of the 6 flat-`con-ron` headline cones (or run `rhexas-gln grind` / inspect the 8/8 Lean 4 bridge proofs and compositional verification guide) and submit a signed JSON receipt via Pull Request.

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

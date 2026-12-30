# Public Launch Drafts — Mega Rhexas Formal Math Observatory (`rhexas-gln`)

Author: Esteban MoraLomonte (ORCID `0009-0006-8838-7140`)
Pinned target: `constantterm/gln@2e2c0bfdd88e` | MIT reference: https://math.mit.edu/~drew/gln/

---

## 1. Technical Comment for `constantterm/gln` Issue #4 ("Verification files")

> Independent per-theorem `con-ron` / `con-ron --compare` verification + statement audit on `2e2c0bfdd88e` (using Sutherland's SHA-256-verified export `c3072ccc...` and `Challenge.lean` `7192667d...`, run on a 32 GB RAM consumer PC):
>
> ### 1. Splitting the 99.74 GB export to unblock `con-ron` and `con-ron --compare`
> On `math.mit.edu/~drew/gln/`, `con-ron` declined the monolithic 99.74 GB export at 69% (`arena: expr constructor at capacity`) and noted splitting into smaller exports had not yet been done.
>
> We built a streaming reverse-topological bitset slicer with succinct `rank1` dense ID renumbering (`~308.6 MB` bitset+rank RAM on the full 99.74 GB / 1.71B-line export) and sliced the minimal transitive cone for **`Results.p_curvature_theorem`**:
> - **Sliced export**: `214,116` declarations, `65,990,471` expressions, `67,818,896` lines (`3.55 GB`, `sha256: f2bb701e316a12e978038f022d702f3cf25f9950ee391c6c84ed88fc8197b8da`)
> - **`con-ron` (Lean `v4.37.1`)**: **PASS** (`106.5 s`) — `accepted 214116 declarations (--verified)`
> - **`con-ron --compare` (Lean `v4.37.1`)**: **PASS** (`111.7 s`) — `accepted 29033 declarations, 1 axioms justified by the solution ... theorem Results.p_curvature_theorem justified by the solution`
> - **`con-leche` / `con-leche --compare`**: **PASS** (`53.8 s` / `58.9 s`)
> - **`leanchecker`**: **PASS** (`1465.3 s`) — `Lean default kernel accepts the solution`
>
> ### 2. Statement-Fidelity Bridges & Spec Notes (`Challenge.lean`, Lean `v4.34.1` + pinned Mathlib `v4.34.1`)
> - Verified `0` custom axioms, `0` unlisted `sorry`s (100% matched to `comparator.json`), and `0` unused top-level explicit binders across all 37,779 lines.
> - Compiled 8 bridge & non-vacuity proofs against `Challenge.olean` (`Audit/Bridges.lean`), including:
>   - `bridge_grothendieck_p_curvature_over_Q`: directly bridges `type_of% @Results.p_curvature_theorem` into Mathlib `Polynomial`/`Matrix`/`PowerSeries`/`IsAlgebraic` with strictly `[propext, Classical.choice, Quot.sound]` (zero `sorryAx` even against `Challenge.lean`).
>   - `nonvacuity_local_langlands_data`: extracts `∃ a ε rec, LocalCorrespondence.IsLocalLanglandsData a ε rec` from `Results.words`, discharging vacuity for the 11 headline theorems universally quantifying over `IsLocalLanglandsData`.
>   - `bridge_riemann_hypothesis_mathlib` / `bridge_rh_critical_strip_nonvanishing` and `bridge_selberg_isolated_clean` (extending `@titoreinaldo`'s `selbergTest`).
> - One minor continuity looseness similar to #118's `IsExact.summands` (L19515): `MainClauses.ArithmeticGeometry.Purity.IsIntegralSummand` (L31715) existentially quantifies `U' : Gal(AlgebraicClosure F/F) →* GL (Fin d) (PadicAlgCl ℓ)` as a bare monoid hom instead of `Rep F ℓ d` / `Continuous U'` (unlike `U` and `V`; the trace identity with continuous `V` and `U` preserves the reverse direction, while the forward direction omits explicit continuity on `U'`). `MainClauses.ArithmeticGeometry.IsPure` (L22316) is also a sibling of `Field.IsPure` (L24165) using `∃ᶠ ... in cofinite`.
>
> Tooling, receipts, and the 28 remaining per-theorem `con-ron` work units (open for independent 2-of-2 verification): https://github.com/moralomonte/rhexas-gln | https://megarhexas.com/gln

---

## 2. Lean Zulip Verification Post

> **Per-theorem `con-ron` / `con-ron --compare` verification of `constantterm/gln` on 32 GB consumer hardware (`2 / 29` headline theorems verified)**
>
> On Andrew Sutherland's MIT verification page (`math.mit.edu/~drew/gln/`), `con-ron` and `con-ron --compare` hit `arena: expr constructor at capacity` at 69% of the 99.74 GB export (`1.71B` lines) and needed smaller split exports.
>
> We wrote a streaming reverse-topological bitset slicer with succinct `rank1` dense ID renumbering (`~309 MB` bitset+rank RAM on the full 99.74 GB file) and have now independently verified our first two headline slices against locally exported `Challenge.lean` cones (all `con-ron` / `con-leche` checks `exit 0`):
> 1. **`Results.p_curvature_theorem`** (`214,116` decls, `65.99M` exprs, `3.46 GiB`): `con-ron` (`106.5 s`), `con-ron --compare` (`111.7 s`), `con-leche`, `con-leche --compare`, `leanchecker` — **5/5 PASS**, plus a zero-`sorryAx` Lean `v4.34.1` bridge proof into Mathlib `Polynomial`/`PowerSeries`/`IsAlgebraic`.
> 2. **`Results.arthurForm`** (`197,008` decls, `65.94M` exprs, `3.44 GiB`): `con-ron` (`118.8 s`), `con-ron --compare` (`121.0 s`, justifying `Results.arthurForm` + `ArthurParameters.Chevalley.matrixAt_exp` + `ArthurParameters.Split.matrixAt_torus`), `con-leche` (`73.7 s`), `con-leche --compare` (`78.6 s`) — **4/4 PASS**.
>
> If anyone with 16–32 GB RAM wants to help close the remaining 27 `Results.*` theorems with `con-ron --compare` (2-of-2 independent receipts), the slicer, receipts, and work-unit board are live at https://github.com/moralomonte/rhexas-gln and https://megarhexas.com/gln.

---

## 3. X Premium Single Long-Form Post (Recommended — paste directly into X)

```text
We just independently verified the first TWO headline theorems of the viral 18.2M-line constantterm/gln Lean 4 proof drop using con-ron and con-ron --compare — on a single 32 GB consumer Windows PC.

✅ Results.p_curvature_theorem (Grothendieck–Katz p-curvature conjecture) — 5/5 independent kernels PASSED
✅ Results.arthurForm (Arthur's global packets) — 4/4 fast kernels PASSED (justifying all 3 Challenge axioms in its cone)

Here is why con-ron was still open, how we unblocked it on home hardware, and how you can help verify the remaining 27 theorems:

1. THE BOTTLENECK ON MIT'S CHECK SERVER
On Andrew V. Sutherland's MIT verification record (math.mit.edu/~drew/gln/), con-ron and con-ron --compare declined the monolithic 99.74 GB (1.71 billion line, 2.31M declaration) proof export at 69% because it overflowed con-ron's expression arena. Splitting it into smaller valid exports hadn't been done yet.

2. HOW WE SOLVED IT (308.6 MB BITSET RAM)
Using Mega Rhexas (rhexas-gln), we built a streaming LLVM reverse-topological bitset slicer with succinct rank1 dense ID renumbering:
• Streams the entire 99.74 GB export using only ~308.6 MB of bitset + rank RAM
• Extracts the minimal self-contained dependency cone for a single headline theorem (~3.45 GiB, ~200K declarations — 3.7% of the full file)
• Renumbers all Name/Level/Expr IDs densely so con-ron and con-ron --compare check each slice cleanly in ~2 minutes on consumer hardware

Verified receipts so far (pinned to Sutherland's exact SHA-256 export c3072ccc... and Challenge.lean 7192667d..., Lean v4.37.1):

• Results.p_curvature_theorem (3.46 GiB · 214,116 decls · 65.99M exprs):
  - con-ron: PASS (106.5 s)
  - con-ron --compare: PASS (111.7 s)
  - con-leche: PASS (53.8 s)
  - con-leche --compare: PASS (58.9 s)
  - leanchecker: PASS (1465.3 s)

• Results.arthurForm (3.44 GiB · 197,008 decls · 65.94M exprs):
  - con-ron: PASS (118.8 s)
  - con-ron --compare: PASS (121.0 s — justified Results.arthurForm + ArthurParameters.Chevalley.matrixAt_exp + ArthurParameters.Split.matrixAt_torus)
  - con-leche: PASS (73.7 s)
  - con-leche --compare: PASS (78.6 s)

3. STATEMENT-FIDELITY AUDIT OF CHALLENGE.LEAN (37,779 LINES)
Kernel acceptance proves logical validity relative to Challenge.lean, so auditing the problem statements matters just as much as checking the proofs:
• Indexed all 5,230 declarations and 22,793 internal edges: 0 custom axioms, 0 unlisted sorrys (100% matched to comparator.json), 0 unused top-level binders.
• Compiled 8/8 Lean 4 bridge & non-vacuity proofs against Challenge.olean (pinned Lean v4.34.1 + Mathlib v4.34.1, zero local sorrys), including:
  - A strictly pure-axiom ([propext, Classical.choice, Quot.sound], zero sorryAx) bridge from Results.p_curvature_theorem straight into textbook Mathlib Polynomial / Matrix / PowerSeries / IsAlgebraic.
  - A non-vacuity proof discharging IsLocalLanglandsData across all 11 universally quantified Langlands/GRH/Ramanujan/Hasse–Weil headlines.
• Reproduced Issue #118 and spotted 1 additional minor continuity looseness: MainClauses.ArithmeticGeometry.Purity.IsIntegralSummand (L31715) existentially quantifies U' as a bare monoid hom instead of Rep F ℓ d / Continuous U' (plus sibling IsPure at L22316).

4. WANT TO HELP VERIFY THE REMAINING 27 HEADLINE THEOREMS?
We turned all 29 headline theorems (Grand RH, Ramanujan–Selberg, genericTempered, Weight–Monodromy, Section Conjecture, etc.) into an open volunteer verification board using 2-of-2 independent SHA-256 receipt agreement.

If you have a 16–32 GB RAM PC (Windows/Linux/macOS), you can claim any unclaimed theorem, slice & verify it locally with con-ron --compare, and open a 1-file PR with your 4 KB JSON receipt.

Live verification board: https://megarhexas.com/gln
Open-source tool & receipts: https://github.com/moralomonte/rhexas-gln
Technical note on constantterm/gln #4: https://github.com/constantterm/gln/issues/4#issuecomment-8218434308
```

## 4. X Thread Draft (5 tweets, strictly ≤ 280 chars each, plain text)

**Tweet 1 (277/280 — attach screenshot of `https://megarhexas.com/gln` Verified Milestones table!):**
```text
We just ran independent con-ron + con-ron --compare verification on the first TWO headline theorems of the viral 18.2M-line constantterm/gln Lean 4 drop — on a 32 GB consumer Windows PC.

✅ Results.p_curvature_theorem (5/5 kernels)
✅ Results.arthurForm (4/4 fast kernels)

🧵👇
```

**Tweet 2 (223/280):**
```text
Why con-ron was still open:

On MIT's 1.5 TB check machine, con-ron overflowed its expression arena at 69% of the monolithic 99.74 GB (1.71B-line) proof export. Splitting it into smaller valid exports had not been done yet.
```

**Tweet 3 (251/280):**
```text
So we built a streaming LLVM bitset + rank1 slicer in Mega Rhexas:

• Uses only 308.6 MB of bitset RAM on the 99.74 GB file
• Shrinks each headline theorem to ~3.45 GiB (~200K decls)
• con-ron + con-ron --compare then pass in ~2 min on a home desktop!
```

**Tweet 4 (271/280):**
```text
We also audited all 37,779 lines of Challenge.lean:

• 0 custom axioms, 0 unlisted sorrys, 0 unused binders
• 8/8 Lean 4 bridge & non-vacuity proofs compiled (incl. a zero-sorryAx bridge from p_curvature_theorem into Mathlib)
• Found 1 extra continuity looseness (L31715)
```

**Tweet 5 (265/280):**
```text
Want to help verify the remaining 27 headline theorems (Grand RH, Ramanujan-Selberg, genericTempered, etc.)?

Any 16–32 GB PC can claim a work unit & PR a 4 KB SHA-256 receipt (2-of-2 confirmation).

Live board: https://megarhexas.com/gln
Repo: https://github.com/moralomonte/rhexas-gln
```

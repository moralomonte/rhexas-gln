# Mega Rhexas Formal Math Observatory — `constantterm/gln` Audit Dossier

- **Author**: Esteban MoraLomonte (Independent Researcher, ORCID `0009-0006-8838-7140`)
- **Target**: [`constantterm/gln@2e2c0bfdd88e`](https://github.com/constantterm/gln/tree/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474)
- **MIT Independent Verification Reference**: https://math.mit.edu/~drew/gln/
- **Generated (UTC)**: `2026-12-31T06:32:37.054090+00:00`

## 1. Cryptographic Provenance & Inventory

- **Provenance SHA-256 Match**: `True`
  - `Challenge.lean`: `7192667d9446d5714487fb3907e57df3184e74b949f0810ab0477fc7f0b54e1d` (1,927,468 bytes, match=`True`)
  - `comparator.json`: `ed38cb3f4b485b1110c11b77529d609d00f75b31283bc1e75ced2452e8e7b18e` (227,659 bytes, match=`True`)
- **Total Lines**: `37,779` across `644` `new_file` sections
- **Parsed Declarations**: `5,230` (`22,793` internal dependency edges)
- **Comparator Targets**: `3,858` (permitted axioms: `['propext', 'Quot.sound', 'Classical.choice']`)

## 2. Lean 4 Machine-Checked Bridge Theorems & Non-Vacuity Witnesses

| Check | Kind | Target Headline | Status | Axioms | Summary |
| --- | --- | --- | --- | --- | --- |
| `bridge_riemann_hypothesis_mathlib` | `mathlib_bridge` | `Results.riemann_hypothesis_standard_and_pairs` | **passed_challenge_placeholder** | `propext, sorryAx, Classical.choice, Quot.sound` | Extracts Mathlib's exact `_root_.RiemannHypothesis` directly from `Results.riemann_hypothesis_standard_and_pairs` with zero custom definitions in the conclusion (zero sorry in bridge; `sorryAx` solely from Challenge.lean definition-level `._proof_N` obligations discharged in `Results.All`). |
| `bridge_grand_riemann_strip_nonvanishing` | `mathlib_bridge` | `Results.grandRiemann` | **passed_challenge_placeholder** | `propext, sorryAx, Classical.choice, Quot.sound` | Proves `Results.grandRiemann` implies `riemannZeta s ≠ 0` everywhere in the critical strip `0 < Re(s) < 1` off `Re(s) = 1/2`. |
| `nonvacuity_local_langlands_data` | `non_vacuity` | `Results.words` | **passed_challenge_placeholder** | `propext, sorryAx, Classical.choice, Quot.sound` | Mechanically discharges vacuity for all 11 headline theorems quantifying over `IsLocalLanglandsData` by extracting an explicit inhabitant from `Results.words`. |
| `bridge_selberg_eigenvalue_quarter` | `mathlib_bridge` | `Results.ramanujan_selberg` | **passed_challenge_placeholder** | `propext, sorryAx, Classical.choice, Quot.sound` | Proves `Results.ramanujan_selberg` implies the classical Selberg eigenvalue lower bound `μ.im = 0 ∧ 1/4 ≤ μ.re` for arbitrary complex `μ` on nonzero Γ₀(N) Maass cusp forms without a Hecke hypothesis. |
| `bridge_grothendieck_p_curvature_over_Q` | `mathlib_bridge_pure` | `Results.p_curvature_theorem` | **passed** | `propext, Classical.choice, Quot.sound` | Zero-`sorryAx` direct bridge: `Results.p_curvature_theorem` directly implies the classical Grothendieck–Katz p-curvature conjecture over `ℚ[X]` into Mathlib `Polynomial`, `Matrix`, `PowerSeries`, and `IsAlgebraic` with strictly `[propext, Classical.choice, Quot.sound]`. |
| `bridge_nonvacuous_grand_riemann_over_Q` | `non_vacuity` | `Results.riemann_hypothesis_standard_and_pairs` | **passed_challenge_placeholder** | `propext, sorryAx, Classical.choice, Quot.sound` | Combines `Results.words` and `Results.riemann_hypothesis_standard_and_pairs` to exhibit an inhabited `(a, ε, rec)` triple satisfying `IsLocalLanglandsData` AND `GrandRiemann ε rec ℚ`. |
| `bridge_rh_critical_strip_nonvanishing` | `mathlib_bridge_pure` | `Results.riemann_hypothesis_standard_and_pairs` | **passed** | `propext, Classical.choice, Quot.sound` | Pure-Mathlib zero-`sorryAx` theorem: `_root_.RiemannHypothesis` implies `riemannZeta s ≠ 0` for all `0 < Re(s) < 1` with `Re(s) ≠ 1/2`. |
| `bridge_selberg_isolated_clean` | `mathlib_bridge_pure` | `Results.ramanujan_selberg` | **passed** | `propext, Classical.choice, Quot.sound` | Zero-`sorryAx` isolated Selberg implication for Γ₀(N) Maass cusp forms (reproducing & extending Issue #4 `selbergTest` under pinned Lean v4.34.1 + Mathlib v4.34.1). |

## 3. Headline Theorems Dependency & Mathlib Grounding Matrix (29 `Results.*`)

| Theorem | Line | Clauses | Transitive Deps | Custom Defs/Structs | High / Med Findings | Mathlib Hooks |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| [`Results.words`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37621-L37625) | L37621 | 15 | 1025 | 861 / 86 | 1 / 2 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.cusp_forms_are_covers`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37627-L37628) | L37627 | 3 | 627 | 510 / 93 | 0 / 0 | Mathlib.UpperHalfPlane, Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.ramanujan_selberg`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37630-L37632) | L37630 | 6 | 414 | 368 / 42 | 0 / 1 | Mathlib.DirichletCharacter, Mathlib.UpperHalfPlane, Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.riemann_hypothesis_standard_and_pairs`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37634-L37637) | L37634 | 5 | 337 | 306 / 29 | 0 / 1 | Mathlib._root_.RiemannHypothesis, Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.base_change_induction_strong_artin`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37639-L37641) | L37639 | 7 | 610 | 520 / 45 | 1 / 1 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.purity_and_riemann_hypothesis`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37643-L37645) | L37643 | 5 | 572 | 463 / 64 | 2 / 3 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.eigenvalue_one_quarter_implies_artin`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37647-L37648) | L37647 | 8 | 479 | 417 / 58 | 0 / 1 | Mathlib.DirichletCharacter, Mathlib.UpperHalfPlane, Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.cusp_forms_equiv_irreducible_representations`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37650-L37656) | L37650 | 13 | 897 | 714 / 163 | 0 / 1 | Mathlib.DirichletCharacter, Mathlib.UpperHalfPlane, Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.functoriality_all_representations`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37658-L37659) | L37658 | 5 | 1138 | 959 / 116 | 1 / 2 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.galois_to_automorphic`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37661-L37662) | L37661 | 3 | 654 | 539 / 47 | 1 / 2 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.riemann_hypothesis_automorphic_and_sato_tate`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37664-L37670) | L37664 | 4 | 691 | 609 / 75 | 0 / 1 | Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.automorphic_to_galois`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37672-L37675) | L37672 | 7 | 722 | 588 / 54 | 1 / 2 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.arithmetic_representations_de_rham`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37677-L37679) | L37677 | 3 | 452 | 374 / 33 | 1 / 3 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.weight_monodromy_theorem`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37681-L37682) | L37681 | 4 | 560 | 458 / 31 | 1 / 2 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.artin_type_implies_artin`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37684) | L37684 | 4 | 536 | 447 / 33 | 1 / 1 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.weights_zero_one_iff_abelian_varieties`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37686-L37690) | L37686 | 6 | 645 | 529 / 66 | 1 / 2 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.hasse_weil_smooth_proper`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37692-L37697) | L37692 | 5 | 914 | 753 / 102 | 1 / 2 | Mathlib.AlgebraicGeometry.Scheme, Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.section_conjecture_theorem`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37699-L37723) | L37699 | 20 | 307 | 259 / 44 | 0 / 1 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.p_curvature_theorem`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37725-L37728) | L37725 | 8 | 24 | 21 / 3 | 0 / 0 | — |
| [`Results.ramanujan`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37730) | L37730 | 1 | 415 | 368 / 42 | 0 / 1 | Mathlib.DirichletCharacter, Mathlib.UpperHalfPlane, Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.riemannForMotives`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37732) | L37732 | 3 | 1146 | 938 / 125 | 2 / 3 | Mathlib.AlgebraicGeometry.Scheme, Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.automorphyOfMotives`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37734) | L37734 | 2 | 1073 | 883 / 109 | 1 / 2 | Mathlib.AlgebraicGeometry.Scheme, Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.grandRiemann`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37736) | L37736 | 2 | 758 | 666 / 83 | 0 / 1 | Mathlib._root_.RiemannHypothesis, Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.eigenvalueOneQuarter`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37738) | L37738 | 2 | 756 | 625 / 71 | 1 / 1 | Mathlib.DirichletCharacter, Mathlib.UpperHalfPlane, Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.points_are_zeros_definition`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37753) | L37753 | 4 | 117 | 58 / 51 | 0 / 0 | Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.shtukas_definition`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37755) | L37755 | 3 | 257 | 123 / 122 | 0 / 0 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.periodRings`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37757) | L37757 | 2 | 288 | 240 / 17 | 0 / 0 | Mathlib.NumberField, Mathlib.HeightOneSpectrum, Mathlib.Padic |
| [`Results.arthurForm`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37770-L37773) | L37770 | 5 | 11 | 6 / 4 | 0 / 0 | Mathlib.NumberField, Mathlib.HeightOneSpectrum |
| [`Results.genericTempered`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L37775) | L37775 | 1 | 5 | 1 / 4 | 0 / 0 | — |

## 4. Automated Spec-Smell Audit Findings (High & Medium)

Summary by rule: `{"META_COMMAND": 4, "CLASSICAL_CHOICE_IN_DEF": 36, "ASYMMETRIC_RANK_GUARD": 1, "EXISTENTIAL_GALOIS_MISSING_CONTINUITY": 2, "FREQUENTLY_COFINITE": 6, "NON_VACUITY_OBLIGATION": 15}`

### [HIGH] `EXISTENTIAL_GALOIS_MISSING_CONTINUITY` — Existential profinite Galois hom without `Continuous` / `IsGeometric` in `MainClauses.ArithmeticGeometry.IsExact`
- **Location**: [`Challenge.lean#L19515`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L19515-L19517) (`MainClauses.ArithmeticGeometry.IsExact`)
- **Affected Headlines**: `Results.arithmetic_representations_de_rham, Results.artin_type_implies_artin, Results.automorphic_to_galois, Results.automorphyOfMotives (+10 more)`
- **Analysis**: Existentially quantifies a homomorphism out of an infinite Galois group `Gal(Q̄/F) →* GL (Fin n) (PadicAlgCl ℓ)` without asserting `Continuous`, `IsGeometric`, or a predicate that implies continuity in the local clause. Without continuity, characteristic-polynomial matching does not determine representations up to semisimplification.
```lean
19512:       π.f.parameterAtEmbedding (σ.toRingHom.comp (e.comp (algebraMap F CharactersWithLocalConditions.Qb))) = (a π).map fun b => (wt π - 2 * b, -(wt π : ℂ) / 2)
19513:   sign : ∀ (v : AutomorphicRepresentationsGL.RP F) (e : CharactersWithLocalConditions.Qb →+* ℂ) (c : Gal(CharactersWithLocalConditions.Qb/F)), InfinitePlace.mk (e.comp (algebraMap F CharactersWithLocalConditions.Qb)) = v.1 →
19514:     ComplexEmbedding.IsConj e c → σ (R c).val.trace = (A.map fun π => Complex.I ^ wt π * ((π.f.parR v).map traceOfJ).sum).sum
19515:   summands : ∃ τ : ∀ π : AutomorphicTensorProduct.CF F, Gal(CharactersWithLocalConditions.Qb/F) →* GL (Fin π.rk) (PadicAlgCl ℓ),
19516:     (∀ π ∈ A, IsIrreducible (τ π) ∧ ReciprocityAllWeights.LocalGlobalCompatibility.IsExact σ (τ π) π.f (wt π) ∧ ReciprocityAllWeights.LocalGlobalCompatibility.UnramifiedAway σ (τ π) π.f ∧ ReciprocityAllWeights.LocalGlobalCompatibility.CrystallineAbove σ (τ π) π.f) ∧
19517:     ∀ g, (R g).val.charpoly = (A.map fun π => (τ π g).val.charpoly).prod
19518: 
```

### [HIGH] `EXISTENTIAL_GALOIS_MISSING_CONTINUITY` — Existential profinite Galois hom without `Continuous` / `IsGeometric` in `MainClauses.ArithmeticGeometry.Purity.IsIntegralSummand`
- **Location**: [`Challenge.lean#L31715`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L31715-L31716) (`MainClauses.ArithmeticGeometry.Purity.IsIntegralSummand`)
- **Affected Headlines**: `Results.purity_and_riemann_hypothesis, Results.riemannForMotives`
- **Analysis**: Existentially quantifies a homomorphism out of an infinite Galois group `Gal(Q̄/F) →* GL (Fin n) (PadicAlgCl ℓ)` without asserting `Continuous`, `IsGeometric`, or a predicate that implies continuity in the local clause. Without continuity, characteristic-polynomial matching does not determine representations up to semisimplification. Note: in `Purity.IsIntegralSummand`, the trace of `U'` equals `χ^m · tr(U)` subtracted from continuous `tr(V)`, so `IsIntegralSummand U → Geometric` is not weakened; however, the forward direction leaves `U'` as a bare monoid hom instead of `Rep F ℓ d`.
```lean
31712:       ReciprocityAllWeights.FrobeniusSemisimplicity₂.IsWeilDeligne (ρ₂.comp θ.toMonoidHom) v V₂ → (V₁.map ι₁.toRingHom).Iso (V₂.map ι₂.toRingHom)
31713: 
31714: def IsIntegralSummand (U : Rep F ℓ r) : Prop :=
31715:   ∃ (m e d : ℕ) (V : Rep F ℓ e) (U' : Gal(AlgebraicClosure F/F) →* GL (Fin d) (PadicAlgCl ℓ)), V.IsIntegral ∧
31716:     ∀ g, (V.mat g).trace = cyclotomic ℓ g ^ m * (U.mat g).trace + (U' g).val.trace
31717: 
31718: end
```

### [MEDIUM] `ASYMMETRIC_RANK_GUARD` — One-sided rank guard `(m < n → ...)` in `LocalCorrespondence.HasLocalLAndEpsilonFactors`
- **Location**: [`Challenge.lean#L8226`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L8226) (`LocalCorrespondence.HasLocalLAndEpsilonFactors`)
- **Affected Headlines**: `Results.arithmetic_representations_de_rham, Results.artin_type_implies_artin, Results.automorphic_to_galois, Results.automorphyOfMotives (+16 more)`
- **Analysis**: Imposes local-factor conditions only when `m < n` (or `m = n`); when `m > n` the branch holds vacuously. Verify callers quantify over both orders `(n, m)` and `(m, n)` or restrict `m ≤ n`.
```lean
 8223:   ∀ Ψ ∈ 𝓘, ∃ e e', Quot x P Ψ.1 e ∧ Quot x Pd Ψ.2 e' ∧ ∀ s, e' (1 - s) = ε s * e s
 8224: 
 8225: def HasLocalLAndEpsilonFactors (σ : Irr x n) (τ : Irr x m) (P Pd ε : ℂ → ℂ) : Prop := ∀ ω, τ.IsCentralCharacter ω →
 8226:   (m < n → HasLocalFactors x {Ψ | ∃ W ∈ σ.Wh D.ψ, ∃ W' ∈ τ.Wh D.ψ⁻¹,
 8227:     Ψ = (RankinSelbergIntegralLowerRank D 0 W W', RankinSelbergIntegralLowerRank D (n - m - 1) (partialLongWeylTranslate m (tilde W)) (tilde W'))} P Pd fun s => ω (-1) ^ (n - 1) * ε s) ∧
 8228:   ∀ k (h : n = k + 1) (h' : m = k + 1), HasLocalFactors x {Ψ | ∃ W ∈ (h ▸ σ : Irr x (k + 1)).Wh D.ψ,
 8229:     ∃ W' ∈ (h' ▸ τ : Irr x (k + 1)).Wh D.ψ⁻¹, ∃ φ, IsLocallyConstant φ ∧ HasCompactSupport φ ∧
```

### [MEDIUM] `FREQUENTLY_COFINITE` — `∃ᶠ ... in cofinite` in `MainClauses.ArithmeticGeometry.IsPure`
- **Location**: [`Challenge.lean#L22316`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L22316) (`MainClauses.ArithmeticGeometry.IsPure`)
- **Affected Headlines**: `Results.arithmetic_representations_de_rham, Results.functoriality_all_representations, Results.purity_and_riemann_hypothesis, Results.riemannForMotives (+2 more)`
- **Analysis**: `MainClauses.ArithmeticGeometry.IsPure` defines purity with `∃ᶠ ... in cofinite` (infinitely many places) rather than `∀ᶠ ... in cofinite` (all but finitely many places). When used as a hypothesis this strengthens the theorem; when read in isolation as a conclusion it is weaker than standard purity unless accompanied by an `AtEveryPrime` / `PureAtAllPlaces` clause.
```lean
22314: 
22315: def IsPure (σ : PadicAlgCl ℓ ≃+* ℂ) (R : Gal(CharactersWithLocalConditions.Qb/F) →* GL (Fin r) (PadicAlgCl ℓ)) (w : ℤ) : Prop :=
22316:   ∃ᶠ 𝔭 : HeightOneSpectrum (𝓞 F) in cofinite, ∀ 𝔓 : Ideal (𝓞 CharactersWithLocalConditions.Qb), 𝔓.IsMaximal → 𝔓.LiesOver 𝔭.asIdeal →
22317:     ∀ g : Gal(CharactersWithLocalConditions.Qb/F), (∀ x : 𝓞 CharactersWithLocalConditions.Qb, g • x - x ^ Ideal.absNorm 𝔭.asIdeal ∈ 𝔓) →
22318:       ∀ α, (R g⁻¹).val.charpoly.IsRoot α → ‖σ α‖ ^ 2 = (Ideal.absNorm 𝔭.asIdeal : ℝ) ^ w
```

### [MEDIUM] `FREQUENTLY_COFINITE` — `∃ᶠ ... in cofinite` in `MainClauses.ArithmeticGeometry.Field.IsPure`
- **Location**: [`Challenge.lean#L24165`](https://github.com/constantterm/gln/blob/2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474/Challenge.lean#L24165) (`MainClauses.ArithmeticGeometry.Field.IsPure`)
- **Affected Headlines**: `Results.arithmetic_representations_de_rham, Results.automorphic_to_galois, Results.automorphyOfMotives, Results.galois_to_automorphic (+6 more)`
- **Analysis**: `MainClauses.ArithmeticGeometry.Field.IsPure` defines purity with `∃ᶠ ... in cofinite` (infinitely many places) rather than `∀ᶠ ... in cofinite` (all but finitely many places). When used as a hypothesis this strengthens the theorem; when read in isolation as a conclusion it is weaker than standard purity unless accompanied by an `AtEveryPrime` / `PureAtAllPlaces` clause.
```lean
24163: 
24164: def IsPure : Prop :=
24165:   ∃ᶠ 𝔭 : HeightOneSpectrum (𝓞 F) in cofinite, ∀ 𝔓 : Ideal (𝓞 (AlgebraicClosure F)), 𝔓.IsMaximal → 𝔓.LiesOver 𝔭.asIdeal →
24166:     ∀ g : Gal(AlgebraicClosure F/F), (∀ x : 𝓞 (AlgebraicClosure F), g • x - x ^ Ideal.absNorm 𝔭.asIdeal ∈ 𝔓) →
24167:       ∀ α, (ρ g⁻¹).val.charpoly.IsRoot α → ‖ι α‖ ^ 2 = (Ideal.absNorm 𝔭.asIdeal : ℝ) ^ w
```

## 5. NDJSON Export Slices (`con-ron` Unblocking & Distributed Verification)

| Slice | Targets | Decls | Exprs | Lines | Size (MB) | `con-ron` Fits | `con-ron` Status |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| `p_curvature_theorem` | `["Results.p_curvature_theorem"]` | 214,116 | 65,990,471 | 67,818,896 | 3,547.7 | True | `passed (cmp: passed)` |
| `arthurForm` | `["Results.arthurForm"]` | 197,008 | 65,941,173 | 67,608,956 | 3,520.0 | True | `passed (cmp: passed)` |
| `genericTempered` | `["Results.genericTempered"]` | 196,844 | 66,502,843 | 68,169,718 | 3,548.2 | True | `passed (cmp: passed)` |
| `points_are_zeros_definition` | `["Results.points_are_zeros_definition"]` | 163,270 | 51,865,006 | 53,301,195 | 2,783.9 | True | `passed (cmp: passed)` |
| `shtukas_definition` | `["Results.shtukas_definition"]` | 221,906 | 75,613,898 | 77,556,714 | 4,062.8 | True | `passed (cmp: passed)` |
| `periodRings` | `["Results.periodRings"]` | 67,206 | 12,956,049 | 13,466,098 | 683.8 | True | `passed (cmp: passed)` |

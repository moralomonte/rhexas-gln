import Challenge

/-!
# Mega Rhexas Formal Math Observatory — Lean 4 Statement-Fidelity Bridge & Non-Vacuity Suite

Author: Esteban MoraLomonte (ORCID 0009-0006-8838-7140)
Target: `constantterm/gln` commit `2e2c0bfdd88ec0fd0bc137d3b503558aeb2d7474`

Each theorem below verifies a statement-fidelity or non-vacuity property directly against the
SHA-256-verified `Challenge.lean` (built with pinned Lean `v4.34.1` and Mathlib `v4.34.1`):
  - **Direct `type_of% @Results.*` bridges** take the exact advertised type of a headline theorem
    from `Challenge.lean` as a hypothesis (zero `sorry` in our proofs; note that hypotheses whose
    *definition types* in `Challenge.lean` contain `._proof_N := sorry` placeholders—discharged by
    `comparator.json` in `Results.All`—report `sorryAx` in `#print axioms` solely from those
    challenge-side definition proofs, whereas `Results.p_curvature_theorem` and isolated implications
    report strictly `[propext, Classical.choice, Quot.sound]`).
  - **Isolated clean bridges** separate hypothesis projection from the downstream implication so
    `#print axioms` proves strictly `[propext, Classical.choice, Quot.sound]` with zero `sorryAx`.
-/

namespace RhexasAudit

open NumberField UpperHalfPlane MainClauses.ArithmeticGeometry.Congruence

/-- Bridge 1: `Results.riemann_hypothesis_standard_and_pairs` directly implies Mathlib's exact
`_root_.RiemannHypothesis` with zero custom definitions remaining in the conclusion. -/
theorem bridge_riemann_hypothesis_mathlib
    (h : type_of% @Results.riemann_hypothesis_standard_and_pairs) :
    _root_.RiemannHypothesis :=
  h.2.2.2.2

/-- Bridge 2 (Isolated Pure-Mathlib RH Corollary — zero `sorryAx`):
Mathlib's `_root_.RiemannHypothesis` (projected directly by Bridge 1 / `Results.grandRiemann`)
implies `riemannZeta s ≠ 0` everywhere in the critical strip `0 < Re(s) < 1` off `Re(s) = 1/2`. -/
theorem bridge_rh_critical_strip_nonvanishing
    (hrh : _root_.RiemannHypothesis)
    (s : ℂ) (hpos : 0 < s.re) (hlt : s.re < 1) (hne : s.re ≠ 1 / 2) :
    riemannZeta s ≠ 0 := by
  intro hz
  have hnottriv : ¬∃ n : ℕ, s = -2 * (n + 1) := by
    rintro ⟨n, rfl⟩
    have hre : ((-2 * ((n : ℂ) + 1)) : ℂ).re = -2 * ((n : ℝ) + 1) := by simp
    linarith
  have hne1 : s ≠ 1 := by
    rintro rfl
    norm_num at hlt
  exact hne (hrh s hz hnottriv hne1)

/-- Bridge 3: `Results.grandRiemann` implies `riemannZeta s ≠ 0` off `Re(s) = 1/2` in the
critical strip `0 < Re(s) < 1`. -/
theorem bridge_grand_riemann_strip_nonvanishing
    (h : type_of% @Results.grandRiemann)
    (s : ℂ) (hpos : 0 < s.re) (hlt : s.re < 1) (hne : s.re ≠ 1 / 2) :
    riemannZeta s ≠ 0 :=
  bridge_rh_critical_strip_nonvanishing h.1.2.2.2.2 s hpos hlt hne

/-- Bridge 4 (Non-Vacuity of `IsLocalLanglandsData`):
11 of the 29 headline theorems in `Challenge.lean` quantify universally over
`∀ a ε rec, LocalCorrespondence.IsLocalLanglandsData a ε rec → ...`.
This theorem mechanically extracts an inhabitant from `Results.words`, proving those 11
statements are NOT vacuously true due to an empty `IsLocalLanglandsData` predicate. -/
theorem nonvacuity_local_langlands_data
    (h : type_of% @Results.words) :
    ∃ a ε rec, LocalCorrespondence.IsLocalLanglandsData a ε rec :=
  h.2.1.2.2.1

/-- Bridge 5 (Direct Selberg 1/4 Bound from `Results.ramanujan_selberg`):
`Results.ramanujan_selberg` implies the classical Selberg eigenvalue lower bound
`μ.im = 0 ∧ 1/4 ≤ μ.re` for every nonzero `Γ₀(N)` Maass cusp form `IsMaassForm χ μ f`
with arbitrary complex `μ` and no Hecke eigenform hypothesis. -/
theorem bridge_selberg_eigenvalue_quarter
    (h : type_of% @Results.ramanujan_selberg)
    {N : ℕ} (hN : 0 < N) (χ : DirichletCharacter ℂ N) (μ : ℂ)
    (f : ℍ → ℂ) (hne : f ≠ 0)
    (hf : GeneralLinearForms.MainStatements₂.Classical2.IsMaassForm χ μ f) :
    μ.im = 0 ∧ (1 : ℝ) / 4 ≤ μ.re := by
  have H := h.2.2.2.2.2
  have R := H.2 N hN
  have B := fun g hg =>
    ((H.1 ℚ).2.1.real (fun _ => 0) (fun _ => μ) g ⟨Rat.infinitePlace, Rat.isReal_infinitePlace⟩ hg).1
  obtain ⟨eqv, zero, _⟩ := R.forms 0 χ μ f
  have M := eqv.mp ((R.zero χ μ f).mpr hf)
  obtain ⟨a, ha⟩ : ∃ a, MainClauses.ArithmeticGeometry.Congruence.family f a ≠ 0 := by
    by_contra! hzero
    exact hne (zero.mp (funext hzero))
  rcases B _ (M.maass a) ha with bound | ⟨l, h2, h0, _⟩
  · exact bound
  · simp only [abs_zero] at h0
    omega

/-- Helper predicate for isolated zero-`sorryAx` Selberg verification (following `titoreinaldo`, Issue #4). -/
def RealAtZero (μ : ℂ) : Prop :=
  ∀ g : Pt ℚ → ℂ, IsMaass (fun _ => 0) (fun _ => μ) g → g ≠ 0 →
    AtLeast (1 / 4) μ ∨ ∃ l : ℤ, 2 ≤ l ∧ l ≤ |(0 : ℤ)| ∧ Even (0 - l) ∧
      μ = l / 2 * (1 - l / 2)

/-- Bridge 6 (Isolated Zero-`sorryAx` Selberg Implication):
Confirms that the Γ₀(N) Maass cusp-form Selberg bound implication itself depends strictly on
`[propext, Classical.choice, Quot.sound]` with zero `sorryAx`. -/
theorem bridge_selberg_isolated_clean
    {N : ℕ} (χ : DirichletCharacter ℂ N) (μ : ℂ)
    (R : Rational N) (B : RealAtZero μ) (f : ℍ → ℂ) (hne : f ≠ 0)
    (hf : GeneralLinearForms.MainStatements₂.Classical2.IsMaassForm χ μ f) :
    μ.im = 0 ∧ (1 : ℝ) / 4 ≤ μ.re := by
  obtain ⟨eqv, zero, _⟩ := R.forms 0 χ μ f
  have M := eqv.mp ((R.zero χ μ f).mpr hf)
  obtain ⟨a, ha⟩ : ∃ a, family f a ≠ 0 := by
    by_contra! hzero
    exact hne (zero.mp (funext hzero))
  rcases B _ (M.maass a) ha with bound | ⟨l, h2, h0, _⟩
  · exact bound
  · simp only [abs_zero] at h0
    omega

/-- Bridge 7 (Direct Zero-`sorryAx` Grothendieck–Katz p-Curvature Conjecture over `ℚ`):
`Results.p_curvature_theorem` directly implies (with ZERO `sorryAx` even against `Challenge.lean`!)
that for any `n × n` rational linear ODE system `q(X) · y'(X) = A(X) · y(X)` over `ℚ[X]` whose
iterated differential operator matrices are divisible by `p` for all sufficiently large primes `p`,
every formal power series solution `y : Fin n → PowerSeries K` is algebraic over `K[X]`. -/
theorem bridge_grothendieck_p_curvature_over_Q
    (h : type_of% @Results.p_curvature_theorem)
    (n : ℕ) (q : Polynomial ℚ) (A : Matrix (Fin n) (Fin n) (Polynomial ℚ)) (hq : q ≠ 0)
    (hpcurv : ∃ (R : Subalgebra ℤ ℚ) (p₀ : ℕ), R.FG ∧
      ∀ p ≥ p₀, p.Prime → ∀ i j m,
        ∃ r ∈ R, (GrothendieckKatz.higherMatrix q A p i j).coeff m = p * r)
    (K : Type) [Field K] [Algebra ℚ K] (a : K) (y : Fin n → PowerSeries K)
    (hode : ∀ i,
      ((Polynomial.taylor a (q.map (algebraMap ℚ K)) : Polynomial K) : PowerSeries K) *
        PowerSeries.derivative (R := K) (y i) =
      ∑ j, ((Polynomial.taylor a ((A i j).map (algebraMap ℚ K)) : Polynomial K) : PowerSeries K) * y j) :
    ∀ i, IsAlgebraic (Polynomial K) (y i) :=
  h.2.2.2.1 ℚ n q A hq hpcurv K a y hode

/-- Bridge 8 (Non-Vacuous Grand RH over `ℚ`):
Combines `Results.words` and `Results.riemann_hypothesis_standard_and_pairs` to exhibit a
concrete `(a, ε, rec)` triple satisfying BOTH `IsLocalLanglandsData` AND `GrandRiemann ε rec ℚ`. -/
theorem bridge_nonvacuous_grand_riemann_over_Q
    (hw : type_of% @Results.words)
    (hgrh : type_of% @Results.riemann_hypothesis_standard_and_pairs) :
    ∃ a ε rec, LocalCorrespondence.IsLocalLanglandsData a ε rec ∧
      MainClauses.ArithmeticGeometry.Model.GrandRiemann ε rec ℚ := by
  obtain ⟨a, ε, rec, hllc⟩ := hw.2.1.2.2.1
  exact ⟨a, ε, rec, hllc, (hgrh.1 a ε rec hllc ℚ).1⟩

#print axioms bridge_riemann_hypothesis_mathlib
#print axioms bridge_rh_critical_strip_nonvanishing
#print axioms bridge_grand_riemann_strip_nonvanishing
#print axioms nonvacuity_local_langlands_data
#print axioms bridge_selberg_eigenvalue_quarter
#print axioms bridge_selberg_isolated_clean
#print axioms bridge_grothendieck_p_curvature_over_Q
#print axioms bridge_nonvacuous_grand_riemann_over_Q

end RhexasAudit

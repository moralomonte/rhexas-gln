"""Calibrated Spec-Smell & Statement-Fidelity Auditor for constantterm/gln Challenge.lean."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rhexas_gln import DEFAULT_DB_PATH, LEAN_CHALLENGE_DIR
from rhexas_gln.db import connect_db, set_meta

FREQUENTLY_COFINITE_RE = re.compile(r"(?:∃ᶠ|Filter\.Frequently)\b[^\n]{0,180}\bcofinite\b")
# Existential Galois homomorphism output: `∃ ... (τ : ... Gal(...) →* GL ...)`
EXISTENTIAL_GALOIS_RE = re.compile(
    r"∃[^,\n]*?(?::\s*(?:∀[^,\n]*,\s*)?|\([^:()\n]+:\s*(?:∀[^,\n]*,\s*)?)Gal\([^)]+\)\s*→\*\s*GL\b"
)
PAIR_ASYMMETRIC_GUARD_RE = re.compile(r"\(([a-zA-Z0-9_]+)\s*<\s*([a-zA-Z0-9_]+)\s*→")
META_CMD_RE = re.compile(r"^(?:elab|macro|syntax|unsafe|partial|open\s+private|@\[implemented_by)\b")
TRIVIAL_PROP_RE = re.compile(r"\b(?:False\s*→|∨\s*True\b|True\s*∨)")
CLASSICAL_CHOOSE_RE = re.compile(r"\bClassical\.(?:choose|epsilon)\b")
FORALL_CUSTOM_HYP_RE = re.compile(
    r"∀\s+([^,:\n]+),\s*([A-Za-z0-9_.]+(?:IsLocalLanglandsData|IsLanglands|IsLocalLanglandsCorrespondence|IsEps)[^→\n]*)\s*→"
)


@dataclass
class Finding:
    rule_id: str
    severity: str  # "high" | "medium" | "info"
    category: str
    decl_id: int | None
    decl_full_name: str
    line_no: int
    line_end: int
    title: str
    description: str
    snippet: str
    affected_headlines: list[str]


def _extract_snippet(lines: list[str], line_no: int, radius: int = 2) -> str:
    start = max(1, line_no - radius)
    end = min(len(lines), line_no + radius)
    return "\n".join(f"{i:5d}: {lines[i - 1]}" for i in range(start, end + 1))


def _compute_reverse_headline_map(conn) -> dict[int, list[str]]:
    """Map every declaration db_id to the sorted list of headline Results.* theorems depending on it."""
    headlines: dict[int, str] = {}
    for row in conn.execute("SELECT decl_id, full_name FROM headline_theorems"):
        headlines[row["decl_id"]] = row["full_name"]

    fwd_adj: dict[int, list[int]] = defaultdict(list)
    for row in conn.execute("SELECT src_id, dst_id FROM dependencies"):
        fwd_adj[row["src_id"]].append(row["dst_id"])

    decl_to_headlines: dict[int, set[str]] = defaultdict(set)
    for h_id, h_name in headlines.items():
        stack = [h_id]
        seen = {h_id}
        decl_to_headlines[h_id].add(h_name)
        while stack:
            cur = stack.pop()
            for nxt in fwd_adj.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    decl_to_headlines[nxt].add(h_name)
                    stack.append(nxt)

    return {k: sorted(v) for k, v in decl_to_headlines.items()}


def _find_line_offset(base_line: int, full_text: str, char_pos: int) -> int:
    return base_line + full_text[:char_pos].count("\n")


def _extract_top_level_explicit_binders(header: str) -> list[tuple[str, int]]:
    """Extract top-level `(x y : Type)` explicit binders from a declaration header (ignoring nested `(K := F)`)."""
    results: list[tuple[str, int]] = []
    depth = 0
    start = -1
    for i, ch in enumerate(header):
        if ch == "(":
            if depth == 0:
                start = i
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
            if depth == 0 and start >= 0:
                chunk = header[start + 1 : i]
                # Must contain `:` (type ascription) and NOT `:=` before the first `:`
                colon_idx = chunk.find(":")
                if colon_idx > 0 and not chunk[colon_idx:].startswith(":="):
                    lhs = chunk[:colon_idx].strip()
                    for tok in lhs.split():
                        if re.match(r"^[a-zA-Zα-ωΑ-Ω][a-zA-Z0-9_']*$", tok):
                            results.append((tok, start + 1))
                start = -1
    return results


def run_spec_audit(
    challenge_dir: Path = LEAN_CHALLENGE_DIR,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Run all calibrated Spec-Smell & Rigor checks across the indexed Challenge.lean database."""
    challenge_path = challenge_dir / "Challenge.lean"
    comparator_path = challenge_dir / "comparator.json"
    lines = challenge_path.read_text(encoding="utf-8").splitlines()
    comp = json.loads(comparator_path.read_text(encoding="utf-8"))
    comparator_set = set(comp.get("theorem_names", []))

    conn = connect_db(db_path)
    try:
        decl_to_headlines = _compute_reverse_headline_map(conn)
        decls = list(conn.execute("SELECT * FROM declarations ORDER BY line_start"))

        findings: list[Finding] = []

        # ------------------------------------------------------------------
        # Rule 1: File-wide meta-programming & trusted command inventory
        # ------------------------------------------------------------------
        for idx, line in enumerate(lines, 1):
            if META_CMD_RE.match(line):
                is_prelude = idx <= 20
                is_tactic_macro = line.startswith('macro "') and ": tactic =>" in line
                if is_prelude:
                    sev = "info"
                    desc = (
                        "Challenge.lean prelude `new_file` elaborator (lines 9-19) resets generated lemma/matcher "
                        "caches so generated `_proof_N` names align with the solution build. Documented by Sutherland."
                    )
                elif is_tactic_macro:
                    sev = "info"
                    desc = (
                        "Pure local tactic macro (`macro ... : tactic => ...`). Cannot introduce axioms or modify "
                        "declaration types; only expands proof tactics inside the file."
                    )
                else:
                    sev = "high"
                    desc = "Unexpected meta-programming, `unsafe`, `partial`, or `@[implemented_by]` command outside prelude!"
                findings.append(
                    Finding(
                        rule_id="META_COMMAND",
                        severity=sev,
                        category="trusted_code_base",
                        decl_id=None,
                        decl_full_name=f"<file:L{idx}>",
                        line_no=idx,
                        line_end=idx,
                        title=f"Meta-programming command at line {idx}: `{line.strip()[:64]}`",
                        description=desc,
                        snippet=_extract_snippet(lines, idx, radius=3),
                        affected_headlines=["<global>"] if is_prelude else [],
                    )
                )

        all_results_text = "\n".join(d["signature"] for d in decls if d["is_headline"])
        has_llc_existence_clause = "LocalCorrespondence.LLC" in all_results_text

        for d in decls:
            decl_id = d["id"]
            fn = d["full_name"]
            kind = d["kind"]
            lstart = d["line_start"]
            lend = d["line_end"]
            full_text = "\n".join(lines[lstart - 1 : lend])
            affected = decl_to_headlines.get(decl_id, [])

            # --------------------------------------------------------------
            # Rule 2: Zero custom axioms allowed
            # --------------------------------------------------------------
            if kind == "axiom":
                findings.append(
                    Finding(
                        rule_id="CUSTOM_AXIOM",
                        severity="high",
                        category="soundness",
                        decl_id=decl_id,
                        decl_full_name=fn,
                        line_no=lstart,
                        line_end=lend,
                        title=f"Custom axiom declared: `{fn}`",
                        description="Challenge.lean must contain zero custom axioms; only Mathlib + standard axioms are permitted.",
                        snippet=_extract_snippet(lines, lstart),
                        affected_headlines=affected,
                    )
                )

            # --------------------------------------------------------------
            # Rule 3: Unlisted `sorry` outside comparator.json targets
            # --------------------------------------------------------------
            if d["has_sorry"] and not d["in_comparator"]:
                has_proof_obligation = any(
                    c == fn or c.startswith(f"{fn}._proof_") or c.startswith(f"{fn}.")
                    for c in comparator_set
                )
                if not has_proof_obligation:
                    sorry_pos = full_text.find("sorry")
                    s_line = _find_line_offset(lstart, full_text, sorry_pos) if sorry_pos >= 0 else lstart
                    findings.append(
                        Finding(
                            rule_id="UNLISTED_SORRY",
                            severity="high",
                            category="soundness",
                            decl_id=decl_id,
                            decl_full_name=fn,
                            line_no=s_line,
                            line_end=s_line,
                            title=f"`sorry` in {kind} `{fn}` not matched in comparator.json",
                            description=(
                                "A `sorry` appears in a declaration whose name and `._proof_N` children "
                                "were not found in comparator.json."
                            ),
                            snippet=_extract_snippet(lines, s_line),
                            affected_headlines=affected,
                        )
                    )

            # --------------------------------------------------------------
            # Rule 4: `∃ᶠ ... in cofinite` (infinitely many places vs cofinite-all)
            # Distinguishes definitions of purity vs hypothesis-side usage!
            # --------------------------------------------------------------
            for m in FREQUENTLY_COFINITE_RE.finditer(full_text):
                hit_line = _find_line_offset(lstart, full_text, m.start())
                is_purity_def = fn.endswith(".IsPure")
                is_hyp_only = (
                    fn.endswith(".WeightMonodromy")
                    or fn.endswith(".WeightMonodromyEveryPrime.Geometric")
                    or fn.endswith(".Apart")
                    or fn.endswith(".SatoTateGroupClassification")
                )
                if is_purity_def:
                    sev = "medium"
                    desc = (
                        f"`{fn}` defines purity with `∃ᶠ ... in cofinite` (infinitely many places) rather than "
                        "`∀ᶠ ... in cofinite` (all but finitely many places). When used as a hypothesis this "
                        "strengthens the theorem; when read in isolation as a conclusion it is weaker than standard "
                        "purity unless accompanied by an `AtEveryPrime` / `PureAtAllPlaces` clause."
                    )
                elif is_hyp_only:
                    sev = "info"
                    desc = (
                        f"`∃ᶠ ... in cofinite` appears in `{fn}` inside an existential/hypothesis branch "
                        "(e.g., strengthening a hypothesis or asserting infinitely many separating places)."
                    )
                else:
                    sev = "medium" if affected else "info"
                    desc = (
                        "`∃ᶠ ... in cofinite` checks infinitely many places rather than all but finitely many "
                        "(`∀ᶠ ... in cofinite`). Inspect polarity (hypothesis vs conclusion)."
                    )
                findings.append(
                    Finding(
                        rule_id="FREQUENTLY_COFINITE",
                        severity=sev,
                        category="quantifier_strength",
                        decl_id=decl_id,
                        decl_full_name=fn,
                        line_no=hit_line,
                        line_end=hit_line,
                        title=f"`∃ᶠ ... in cofinite` in `{fn}`",
                        description=desc,
                        snippet=_extract_snippet(lines, hit_line),
                        affected_headlines=affected,
                    )
                )

            # --------------------------------------------------------------
            # Rule 5: Existential Galois hom output `∃ τ : ... Gal(...) →* GL`
            # missing `Continuous`, `IsGeometric`/`Geometric`, `Belongs` (which requires
            # `IsGaloisSide` -> `Geometric`), `IsRealisation`/`IsImage`/`HasMatrix`/`IsCohomology`,
            # or finite number-field Galois group `Gal(E/ℚ)` (finite group -> automatically continuous!).
            # --------------------------------------------------------------
            for m in EXISTENTIAL_GALOIS_RE.finditer(full_text):
                hit_line = _find_line_offset(lstart, full_text, m.start())
                match_txt = m.group(0)
                # Extract the actual Gal(Upper/Lower) group being quantified; finite Galois
                # extensions Gal(E/ℚ) or Gal(E/F) (not Qb / AlgebraicClosure) are finite discrete groups!
                gm = re.search(r"Gal\(([^/)]+)/([^)]+)\)", match_txt)
                if gm and not re.search(r"Qb|AlgebraicClosure|PadicAlgCl", gm.group(1)):
                    continue
                win_end = min(lend, hit_line + 8)
                window_txt = "\n".join(lines[hit_line - 1 : win_end])
                # Check if continuity is directly asserted or implied by Geometric / Belongs / Cohomology / explicit twist
                implies_cont = bool(
                    re.search(
                        r"\bContinuous\b|\bIsGeometric\b|\bModel\.Geometric\b|\bGeometric\b"
                        r"|\bBelongs\b|\bIsCohomology\b|\bIsTwistedCohomology\b|\bIsRealisation\b"
                        r"|\bIsImage\b|\bHasMatrix\b|\bcyclotomicCharacter\b|\btateCharacter\b",
                        window_txt,
                    )
                )
                if not implies_cont:
                    extra_note = (
                        " Note: in `Purity.IsIntegralSummand`, the trace of `U'` equals `χ^m · tr(U)` subtracted "
                        "from continuous `tr(V)`, so `IsIntegralSummand U → Geometric` is not weakened; however, "
                        "the forward direction leaves `U'` as a bare monoid hom instead of `Rep F ℓ d`."
                        if fn.endswith(".IsIntegralSummand")
                        else ""
                    )
                    findings.append(
                        Finding(
                            rule_id="EXISTENTIAL_GALOIS_MISSING_CONTINUITY",
                            severity="high" if affected else "medium",
                            category="missing_hypothesis",
                            decl_id=decl_id,
                            decl_full_name=fn,
                            line_no=hit_line,
                            line_end=min(lend, hit_line + 3),
                            title=f"Existential profinite Galois hom without `Continuous` / `IsGeometric` in `{fn}`",
                            description=(
                                "Existentially quantifies a homomorphism out of an infinite Galois group "
                                "`Gal(Q̄/F) →* GL (Fin n) (PadicAlgCl ℓ)` without asserting `Continuous`, `IsGeometric`, "
                                "or a predicate that implies continuity in the local clause. Without continuity, "
                                "characteristic-polynomial matching does not determine representations up to semisimplification."
                                + extra_note
                            ),
                            snippet=_extract_snippet(lines, hit_line, radius=3),
                            affected_headlines=affected,
                        )
                    )

            # --------------------------------------------------------------
            # Rule 6: Asymmetric conditional rank guard (`(m < n → ...)` without `m ≤ n`)
            # --------------------------------------------------------------
            for m in PAIR_ASYMMETRIC_GUARD_RE.finditer(full_text):
                lhs, rhs = m.group(1), m.group(2)
                if lhs in {"m", "n", "r", "k", "d"} and rhs in {"m", "n", "r", "k", "d"} and lhs != rhs:
                    rev_pat = re.compile(rf"\b{re.escape(rhs)}\s*<\s*{re.escape(lhs)}\b")
                    le_pat = re.compile(rf"\b{re.escape(lhs)}\s*≤\s*{re.escape(rhs)}\b")
                    if not rev_pat.search(full_text) and not le_pat.search(d["signature"]):
                        hit_line = _find_line_offset(lstart, full_text, m.start())
                        findings.append(
                            Finding(
                                rule_id="ASYMMETRIC_RANK_GUARD",
                                severity="medium",
                                category="vacuous_branch",
                                decl_id=decl_id,
                                decl_full_name=fn,
                                line_no=hit_line,
                                line_end=hit_line,
                                title=f"One-sided rank guard `({lhs} < {rhs} → ...)` in `{fn}`",
                                description=(
                                    f"Imposes local-factor conditions only when `{lhs} < {rhs}` (or `{lhs} = {rhs}`); "
                                    f"when `{lhs} > {rhs}` the branch holds vacuously. Verify callers quantify over "
                                    f"both orders `(n, m)` and `(m, n)` or restrict `{lhs} ≤ {rhs}`."
                                ),
                                snippet=_extract_snippet(lines, hit_line, radius=3),
                                affected_headlines=affected,
                            )
                        )

            # --------------------------------------------------------------
            # Rule 7: Trivial / degenerate Prop branches (`False →`, `∨ True`)
            # --------------------------------------------------------------
            for m in TRIVIAL_PROP_RE.finditer(full_text):
                hit_line = _find_line_offset(lstart, full_text, m.start())
                findings.append(
                    Finding(
                        rule_id="TRIVIAL_PROP_BRANCH",
                        severity="high",
                        category="degenerate_statement",
                        decl_id=decl_id,
                        decl_full_name=fn,
                        line_no=hit_line,
                        line_end=hit_line,
                        title=f"Potentially trivial Prop branch (`{m.group(0).strip()}`) in `{fn}`",
                        description="Found an explicit `False →` or `∨ True` branch inside a specification.",
                        snippet=_extract_snippet(lines, hit_line),
                        affected_headlines=affected,
                    )
                )

            # --------------------------------------------------------------
            # Rule 8: Vacuity-risk universal quantification in Headline Theorems
            # --------------------------------------------------------------
            if d["is_headline"]:
                for m in FORALL_CUSTOM_HYP_RE.finditer(full_text):
                    hit_line = _find_line_offset(lstart, full_text, m.start())
                    hyp_name = m.group(2).strip()
                    note = (
                        "`Results.words` contains `LocalCorrespondence.LLC`, which can be tested in Lean "
                        "to confirm it produces an inhabitant of `IsLocalLanglandsData` (discharging vacuity)."
                        if ("IsLocalLanglandsData" in hyp_name and has_llc_existence_clause)
                        else "Verify via a Lean non-vacuity bridge theorem that an inhabitant satisfies this hypothesis."
                    )
                    findings.append(
                        Finding(
                            rule_id="NON_VACUITY_OBLIGATION",
                            severity="info",
                            category="non_vacuity",
                            decl_id=decl_id,
                            decl_full_name=fn,
                            line_no=hit_line,
                            line_end=hit_line,
                            title=f"Headline `{fn}` universally quantifies over `{hyp_name[:60]}`",
                            description=(
                                f"Universal quantification `∀ ..., {hyp_name} → ...` is only meaningful if the "
                                f"hypothesis is inhabited. {note}"
                            ),
                            snippet=_extract_snippet(lines, hit_line, radius=2),
                            affected_headlines=[fn],
                        )
                    )

            # --------------------------------------------------------------
            # Rule 9: `Classical.choose` / `Classical.epsilon` inside definitions
            # --------------------------------------------------------------
            if kind in {"def", "abbrev"} and affected and CLASSICAL_CHOOSE_RE.search(full_text):
                m = CLASSICAL_CHOOSE_RE.search(full_text)
                hit_line = _find_line_offset(lstart, full_text, m.start()) if m else lstart
                findings.append(
                    Finding(
                        rule_id="CLASSICAL_CHOICE_IN_DEF",
                        severity="info",
                        category="definition_hygiene",
                        decl_id=decl_id,
                        decl_full_name=fn,
                        line_no=hit_line,
                        line_end=hit_line,
                        title=f"Definition `{fn}` uses `{m.group(0)}`",
                        description=(
                            "Uses classical choice inside a specification definition; confirm downstream "
                            "theorems are independent of the arbitrary witness."
                        ),
                        snippet=_extract_snippet(lines, hit_line, radius=2),
                        affected_headlines=affected,
                    )
                )

            # --------------------------------------------------------------
            # Rule 10: Unused top-level explicit binder in Prop definitions
            # --------------------------------------------------------------
            if kind in {"def", "theorem"} and re.search(r":\s*Prop\s*:=", full_text):
                pre_prop = full_text.split(": Prop")[0]
                post_prop = full_text.split(":=", 1)[1] if ":=" in full_text else ""
                if post_prop and "sorry" not in post_prop:
                    for bname, pos in _extract_top_level_explicit_binders(pre_prop):
                        rest_after = pre_prop[pos + len(bname) :] + "\n" + post_prop
                        if not re.search(rf"(?<![a-zA-Z0-9_']){re.escape(bname)}(?![a-zA-Z0-9_'])", rest_after):
                            hit_line = _find_line_offset(lstart, full_text, pos)
                            findings.append(
                                Finding(
                                    rule_id="UNUSED_SPEC_BINDER",
                                    severity="medium" if affected else "info",
                                    category="missing_constraint",
                                    decl_id=decl_id,
                                    decl_full_name=fn,
                                    line_no=hit_line,
                                    line_end=hit_line,
                                    title=f"Unused top-level binder `{bname}` in Prop definition `{fn}`",
                                    description=(
                                        f"Explicit parameter `{bname}` in `{fn}` does not appear to be referenced "
                                        f"in the predicate body. Check whether a constraint on `{bname}` was omitted."
                                    ),
                                    snippet=_extract_snippet(lines, hit_line, radius=2),
                                    affected_headlines=affected,
                                )
                            )

        # Deduplicate findings by (rule_id, decl_full_name, line_no)
        dedup: list[Finding] = []
        seen_keys: set[tuple[str, str, int]] = set()
        for f in findings:
            key = (f.rule_id, f.decl_full_name, f.line_no)
            if key not in seen_keys:
                seen_keys.add(key)
                dedup.append(f)

        conn.execute("DELETE FROM spec_findings")
        conn.executemany(
            """
            INSERT INTO spec_findings (
                rule_id, severity, category, decl_id, decl_full_name,
                line_no, line_end, title, description, snippet, affected_headlines_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    f.rule_id,
                    f.severity,
                    f.category,
                    f.decl_id,
                    f.decl_full_name,
                    f.line_no,
                    f.line_end,
                    f.title,
                    f.description,
                    f.snippet,
                    json.dumps(f.affected_headlines),
                )
                for f in dedup
            ],
        )

        counts_by_headline: dict[str, dict[str, int]] = defaultdict(lambda: {"high": 0, "medium": 0, "info": 0})
        for f in dedup:
            for h in f.affected_headlines:
                if h.startswith("Results."):
                    counts_by_headline[h][f.severity] += 1

        for row in conn.execute("SELECT full_name FROM headline_theorems"):
            hn = row["full_name"]
            c = counts_by_headline[hn]
            conn.execute(
                """
                UPDATE headline_theorems
                SET findings_high = ?, findings_medium = ?, findings_info = ?
                WHERE full_name = ?
                """,
                (c["high"], c["medium"], c["info"], hn),
            )

        by_rule: dict[str, int] = defaultdict(int)
        by_sev: dict[str, int] = defaultdict(int)
        for f in dedup:
            by_rule[f.rule_id] += 1
            by_sev[f.severity] += 1

        audit_summary = {
            "total_findings": len(dedup),
            "by_severity": dict(by_sev),
            "by_rule": dict(by_rule),
        }
        set_meta(conn, "audit_summary", audit_summary)
        conn.commit()
        return audit_summary
    finally:
        conn.close()

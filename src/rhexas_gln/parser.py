"""Exact structural parser & dependency-graph builder for constantterm/gln Challenge.lean."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rhexas_gln import EXPECTED_SHA256, GLN_COMMIT, GLN_REPO, LEAN_CHALLENGE_DIR
from rhexas_gln.db import clear_audit_tables, connect_db, set_meta

DECL_START_RE = re.compile(
    r"^(?:@\[[^\]]*\]\s*)*"
    r"(?:(?:private|protected|noncomputable|unsafe|partial|scoped|local)\s+)*"
    r"(def|theorem|lemma|structure|class|inductive|abbrev|instance|axiom|opaque)\b(.*)$"
)

SCOPE_RE = re.compile(
    r"^(?:noncomputable\s+)?(section|namespace|end|new_file|open|variable|set_option)\b(.*)$"
)

# Lean 4 identifier characters including Unicode letters, subscripts, superscripts, primes
IDENT_PART = r"[^\s()\[\]{}⟨⟩.,:;@\"`#\\+\-*/=<>≤≥≠∧∨↔→←∀∃¬∣∈∉⊆⊂∪∩×∘•^!|~?]+"
IDENT_CHAIN_RE = re.compile(rf"(?:_root_\.)?{IDENT_PART}(?:\.{IDENT_PART})*")

# Common Lean / Mathlib keywords that should never be resolved as custom declarations
STOP_TOKENS = frozenset(
    {
        "def", "theorem", "lemma", "structure", "class", "inductive", "abbrev", "instance",
        "axiom", "opaque", "where", "extends", "deriving", "fun", "match", "with", "let",
        "in", "if", "then", "else", "by", "have", "show", "from", "sorry", "Prop", "Type",
        "Sort", "True", "False", "Nat", "Int", "Real", "Complex", "Rat", "Fin", "Set",
        "List", "Option", "Unit", "Empty", "Bool", "String", "Char", "Prod", "Sum",
        "Function", "Equiv", "RingEquiv", "MulEquiv", "AddEquiv", "MonoidHom", "RingHom",
        "LinearMap", "Continuous", "Measurable", "Differentiable", "AnalyticAt", "Filter",
        "Tendsto", "Eventually", "Frequently", "cofinite", "atTop", "nhds", "Field",
        "CommRing", "Ring", "Group", "CommGroup", "AddCommGroup", "Module", "Algebra",
        "NumberField", "Fintype", "Finite", "DecidableEq", "Nonempty", "Fact", "Prime",
        "type_of%", "forall", "exists", "and", "or", "not", "true", "false", "val",
        "mk", "fst", "snd", "toFun", "map", "prod", "sum", "card", "re", "im", "inv",
        "one", "zero", "add", "mul", "neg", "sub", "div", "pow", "abs", "norm", "det",
        "charpoly", "IsRoot", "Ideal", "Submodule", "Subgroup", "IntermediateField",
        "AlgebraicClosure", "Matrix", "GL", "SL", "Polynomial", "MvPolynomial",
    }
)

MATHLIB_HOOK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Mathlib._root_.RiemannHypothesis", re.compile(r"\b_root_\.RiemannHypothesis\b")),
    ("Mathlib.completedRiemannZeta", re.compile(r"\bcompletedRiemannZeta\b")),
    ("Mathlib.riemannZeta", re.compile(r"\briemannZeta\b")),
    ("Mathlib.DirichletCharacter", re.compile(r"\bDirichletCharacter\b")),
    ("Mathlib.UpperHalfPlane", re.compile(r"\bUpperHalfPlane\b|\bℍ\b")),
    ("Mathlib.AlgebraicGeometry.Scheme", re.compile(r"\bAlgebraicGeometry\.Scheme\b")),
    ("Mathlib.NumberField", re.compile(r"\bNumberField\b")),
    ("Mathlib.HeightOneSpectrum", re.compile(r"\bHeightOneSpectrum\b")),
    ("Mathlib.Padic", re.compile(r"ℚ_\[|\bPadic\b")),
    ("Mathlib.ModularForm", re.compile(r"\bModularForm\b|\bCuspForm\b")),
]


@dataclass
class ScopeFrame:
    kind: str  # "section" | "namespace"
    names: list[str]
    saved_auto_implicit: bool
    saved_opens: list[str]
    saved_vars: list[str]


@dataclass
class ParsedDecl:
    full_name: str
    short_name: str
    kind: str
    namespace: str
    section_id: int
    line_start: int
    line_end: int
    in_comparator: bool
    is_headline: bool
    has_sorry: bool
    auto_implicit: bool
    signature: str
    body: str
    active_variables: str
    open_namespaces: list[str] = field(default_factory=list)
    db_id: int | None = None


@dataclass
class ParsedSection:
    section_id: int
    module_hint: str
    line_start: int
    line_end: int
    auto_implicit: bool
    open_namespaces: list[str]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def verify_provenance(challenge_dir: Path = LEAN_CHALLENGE_DIR) -> dict[str, Any]:
    """Verify SHA-256 digests of Challenge.lean and comparator.json against Sutherland's MIT record."""
    results: dict[str, Any] = {"ok": True, "files": {}}
    for fname, expected in EXPECTED_SHA256.items():
        p = challenge_dir / fname
        if not p.exists():
            results["ok"] = False
            results["files"][fname] = {"exists": False, "expected": expected, "actual": None, "match": False}
            continue
        actual = sha256_file(p)
        match = actual == expected
        if not match:
            results["ok"] = False
        results["files"][fname] = {
            "exists": True,
            "size_bytes": p.stat().st_size,
            "expected": expected,
            "actual": actual,
            "match": match,
        }
    return results


def split_top_level_conjuncts(expr: str) -> list[str]:
    """Split a Lean Prop expression on top-level `∧` outside parentheses/brackets."""
    parts: list[str] = []
    depth = 0
    buf: list[str] = []
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch in "([{⟨":
            depth += 1
            buf.append(ch)
        elif ch in ")]}⟩":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "∧" and depth == 0:
            part = "".join(buf).strip()
            if part:
                parts.append(part)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _extract_decl_name(kind: str, rest: str, line_no: int) -> str:
    rest_s = rest.strip()
    if kind == "instance":
        # Strip optional `(priority := ...)` before checking for named vs anonymous instance
        rest_s = re.sub(r"^\(\s*priority\s*:=\s*[^)]+\)\s*", "", rest_s).strip()
        if not rest_s or rest_s[0] in ":({[":
            return f"_inst_L{line_no}"
    m = re.match(rf"^({IDENT_PART}(?:\.{IDENT_PART})*)", rest_s)
    if not m:
        return f"_{kind}_L{line_no}"
    name = m.group(1)
    if name in {":", ":=", "where"} or name[0] in "({[:":
        return f"_{kind}_L{line_no}"
    return name


def _split_signature_body(kind: str, raw_text: str) -> tuple[str, str]:
    """Split a Lean declaration into (header/signature, body)."""
    if kind in {"structure", "class", "inductive"}:
        m = re.search(r"\bwhere\b", raw_text)
        if m:
            return raw_text[: m.end()].strip(), raw_text[m.end() :].strip()
        return raw_text.strip(), ""
    # Find first `:=` outside balanced delimiters at top level
    depth = 0
    i = 0
    n = len(raw_text)
    while i < n - 1:
        ch = raw_text[i]
        if ch in "([{⟨":
            depth += 1
        elif ch in ")]}⟩":
            depth = max(0, depth - 1)
        elif depth == 0 and raw_text[i : i + 2] == ":=":
            return raw_text[:i].strip(), raw_text[i + 2 :].strip()
        i += 1
    return raw_text.strip(), ""


def parse_challenge_file(
    challenge_path: Path,
    comparator_path: Path | None = None,
) -> tuple[list[ParsedDecl], list[ParsedSection], dict[str, Any]]:
    """Parse Challenge.lean into structured declarations, sections, and comparator metadata."""
    lines = challenge_path.read_text(encoding="utf-8").splitlines()
    comparator_set: set[str] = set()
    comparator_meta: dict[str, Any] = {}
    if comparator_path and comparator_path.exists():
        comp = json.loads(comparator_path.read_text(encoding="utf-8"))
        comparator_set = set(comp.get("theorem_names", []))
        comparator_meta = {
            "challenge_module": comp.get("challenge_module"),
            "solution_module": comp.get("solution_module"),
            "theorem_count": len(comparator_set),
            "permitted_axioms": comp.get("permitted_axioms", []),
            "enable_nanoda": comp.get("enable_nanoda"),
        }

    scope_stack: list[ScopeFrame] = []
    auto_implicit = False
    open_namespaces: list[str] = []
    active_vars: list[str] = []

    sections: list[ParsedSection] = []
    current_section_id = 0
    current_section_start = 1
    current_section_hint = "Prelude"

    raw_decls: list[dict[str, Any]] = []
    active_decl: dict[str, Any] | None = None

    def current_namespace_parts() -> list[str]:
        parts: list[str] = []
        for fr in scope_stack:
            if fr.kind == "namespace":
                parts.extend(fr.names)
        return parts

    def flush_decl(end_line: int) -> None:
        nonlocal active_decl
        if active_decl is not None:
            # Trim trailing blank lines from decl span
            decl_lines = active_decl["lines"]
            while decl_lines and not decl_lines[-1].strip():
                decl_lines.pop()
                end_line -= 1
            active_decl["line_end"] = max(active_decl["line_start"], end_line)
            raw_decls.append(active_decl)
            active_decl = None

    def close_section(end_line: int) -> None:
        sections.append(
            ParsedSection(
                section_id=current_section_id,
                module_hint=current_section_hint,
                line_start=current_section_start,
                line_end=max(current_section_start, end_line),
                auto_implicit=auto_implicit,
                open_namespaces=list(open_namespaces),
            )
        )

    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        is_col0 = len(line) > 0 and not line[0].isspace()

        # Comment-only line
        if stripped.startswith("--"):
            if active_decl is not None:
                active_decl["lines"].append(line)
            continue

        if is_col0:
            # Check scope / directive commands at column 0
            sm = SCOPE_RE.match(line)
            if sm:
                cmd = sm.group(1)
                arg = sm.group(2).strip()
                flush_decl(idx - 1)

                if cmd == "new_file":
                    close_section(idx - 1)
                    current_section_id += 1
                    current_section_start = idx
                    current_section_hint = arg.strip() if arg.strip() else f"section_{current_section_id}"
                    open_namespaces = []
                    active_vars = []
                elif cmd == "section":
                    name_parts = [arg.split()[0]] if arg else []
                    scope_stack.append(
                        ScopeFrame(
                            kind="section",
                            names=name_parts,
                            saved_auto_implicit=auto_implicit,
                            saved_opens=list(open_namespaces),
                            saved_vars=list(active_vars),
                        )
                    )
                elif cmd == "namespace":
                    ns_tok = arg.split()[0] if arg else ""
                    parts = [p for p in ns_tok.split(".") if p]
                    # In Lean 4, `namespace A.B.C` opens nested frames `A`, `B`, `C`
                    # so `end C` closes only `C`, leaving `A.B` open.
                    for p in parts:
                        scope_stack.append(
                            ScopeFrame(
                                kind="namespace",
                                names=[p],
                                saved_auto_implicit=auto_implicit,
                                saved_opens=list(open_namespaces),
                                saved_vars=list(active_vars),
                            )
                        )
                    if current_section_hint.startswith("section_") and ns_tok:
                        current_section_hint = ns_tok
                elif cmd == "end":
                    end_tok = arg.split()[0] if arg else ""
                    if not scope_stack:
                        pass
                    elif not end_tok:
                        fr = scope_stack.pop()
                        auto_implicit = fr.saved_auto_implicit
                        open_namespaces = fr.saved_opens
                        active_vars = fr.saved_vars
                    else:
                        end_parts = [p for p in end_tok.split(".") if p]
                        # Pop one frame per component of `end A.B` from right to left
                        remaining = list(end_parts)
                        while scope_stack and remaining:
                            fr = scope_stack.pop()
                            auto_implicit = fr.saved_auto_implicit
                            open_namespaces = fr.saved_opens
                            active_vars = fr.saved_vars
                            if fr.names == [remaining[-1]]:
                                remaining.pop()
                            elif fr.kind == "section" and not fr.names:
                                continue
                            else:
                                break
                elif cmd == "open":
                    # Ignore `open private ...` and `open scoped ...` modifiers safely
                    toks = arg.split()
                    if toks and toks[0] in {"scoped", "private"}:
                        toks = toks[1:]
                    for tok in toks:
                        if tok in {"in", "hiding", "renaming", "only"} or tok.startswith("("):
                            break
                        if tok not in open_namespaces:
                            open_namespaces.append(tok)
                elif cmd == "variable":
                    active_vars.append(line.strip())
                elif cmd == "set_option":
                    if arg.startswith("autoImplicit true"):
                        auto_implicit = True
                    elif arg.startswith("autoImplicit false"):
                        auto_implicit = False
                continue

            # Check declaration start at column 0
            dm = DECL_START_RE.match(line)
            if dm:
                flush_decl(idx - 1)
                kind = dm.group(1)
                rest = dm.group(2)
                raw_name = _extract_decl_name(kind, rest, idx)
                ns_parts = current_namespace_parts()
                if raw_name.startswith("_root_."):
                    full_name = raw_name[len("_root_.") :]
                    short_name = full_name.split(".")[-1]
                    ns_str = ".".join(full_name.split(".")[:-1])
                else:
                    ns_str = ".".join(ns_parts)
                    full_name = f"{ns_str}.{raw_name}" if ns_str else raw_name
                    short_name = raw_name.split(".")[-1]

                active_decl = {
                    "full_name": full_name,
                    "short_name": short_name,
                    "kind": kind,
                    "namespace": ns_str,
                    "section_id": current_section_id,
                    "line_start": idx,
                    "line_end": idx,
                    "auto_implicit": auto_implicit,
                    "active_variables": "\n".join(active_vars[-8:]),
                    "open_namespaces": list(open_namespaces),
                    "lines": [line],
                }
                continue

            # Other column-0 directives (`attribute`, `notation`, `macro`, `elab`, `import`, `scoped`, `infix`, ...)
            if re.match(r"^(attribute|notation|macro|syntax|elab|import|infix|prefix|postfix|scoped|local|universe|export|unif_hint|initialize)\b", line):
                flush_decl(idx - 1)
                continue

        if active_decl is not None:
            active_decl["lines"].append(line)

    flush_decl(len(lines))
    close_section(len(lines))

    decls: list[ParsedDecl] = []
    for rd in raw_decls:
        full_text = "\n".join(rd["lines"])
        sig, body = _split_signature_body(rd["kind"], full_text)
        has_sorry = bool(re.search(r"\bsorry\b", full_text))
        fn = rd["full_name"]
        is_headline = fn.startswith("Results.") and rd["kind"] == "theorem"
        decls.append(
            ParsedDecl(
                full_name=fn,
                short_name=rd["short_name"],
                kind=rd["kind"],
                namespace=rd["namespace"],
                section_id=rd["section_id"],
                line_start=rd["line_start"],
                line_end=rd["line_end"],
                in_comparator=(fn in comparator_set),
                is_headline=is_headline,
                has_sorry=has_sorry,
                auto_implicit=rd["auto_implicit"],
                signature=sig,
                body=body,
                active_variables=rd["active_variables"],
                open_namespaces=rd["open_namespaces"],
            )
        )

    return decls, sections, comparator_meta


def build_dependency_graph(decls: list[ParsedDecl]) -> list[tuple[int, int]]:
    """Build directed dependency edges (src_idx -> dst_idx) between parsed declarations."""
    by_full: dict[str, list[int]] = defaultdict(list)
    by_suffix: dict[str, list[int]] = defaultdict(list)

    for idx, d in enumerate(decls):
        by_full[d.full_name].append(idx)
        parts = d.full_name.split(".")
        # Index 1-part and 2-part suffixes for fast qualified lookup
        if len(parts) >= 2:
            by_suffix[".".join(parts[-2:])].append(idx)
        if len(parts) >= 3:
            by_suffix[".".join(parts[-3:])].append(idx)

    edges: set[tuple[int, int]] = set()

    for src_idx, d in enumerate(decls):
        text = d.signature + "\n" + d.body + "\n" + d.active_variables
        ns_parts = d.namespace.split(".") if d.namespace else []
        ns_prefixes = [".".join(ns_parts[:k]) for k in range(len(ns_parts), 0, -1)]

        seen_tokens = set(IDENT_CHAIN_RE.findall(text))
        for raw_tok in seen_tokens:
            tok = raw_tok[len("_root_.") :] if raw_tok.startswith("_root_.") else raw_tok
            if not tok or tok in STOP_TOKENS or tok == d.full_name or tok == d.short_name:
                continue

            target_idx: int | None = None

            # 1. Exact full_name match defined strictly prior to src_idx
            cands = by_full.get(tok)
            if cands:
                prior = [c for c in cands if c < src_idx]
                if prior:
                    target_idx = prior[-1]

            # 2. Namespace-prefix match (deepest enclosing namespace first)
            if target_idx is None:
                for pref in ns_prefixes:
                    cand_name = f"{pref}.{tok}"
                    cands = by_full.get(cand_name)
                    if cands:
                        prior = [c for c in cands if c < src_idx]
                        if prior:
                            target_idx = prior[-1]
                            break

            # 3. Open-namespace match (including relative opens within enclosing namespaces)
            if target_idx is None and d.open_namespaces:
                for opn in d.open_namespaces:
                    for cand_name in [f"{opn}.{tok}"] + [f"{pref}.{opn}.{tok}" for pref in ns_prefixes]:
                        cands = by_full.get(cand_name)
                        if cands:
                            prior = [c for c in cands if c < src_idx]
                            if prior:
                                target_idx = prior[-1]
                                break
                    if target_idx is not None:
                        break

            # 4. Dotted suffix match (only when unambiguous prior match exists)
            if target_idx is None and "." in tok:
                cands = by_suffix.get(tok)
                if cands:
                    prior = [c for c in cands if c < src_idx]
                    if len(prior) == 1:
                        target_idx = prior[0]

            if target_idx is not None and target_idx != src_idx:
                edges.add((src_idx, target_idx))

    return sorted(edges)


def compute_transitive_cones(
    num_decls: int,
    edges: list[tuple[int, int]],
    roots: list[int],
) -> tuple[dict[int, set[int]], dict[int, set[int]]]:
    """Compute forward dependency cone per root and reverse mapping (decl -> affected roots)."""
    adj: dict[int, list[int]] = defaultdict(list)
    for u, v in edges:
        adj[u].append(v)

    cones: dict[int, set[int]] = {}
    rev_roots: dict[int, set[int]] = defaultdict(set)

    for root in roots:
        visited: set[int] = set()
        q: deque[int] = deque([root])
        while q:
            cur = q.popleft()
            for nxt in adj.get(cur, ()):
                if nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        cones[root] = visited
        rev_roots[root].add(root)
        for node in visited:
            rev_roots[node].add(root)

    return cones, rev_roots


def detect_mathlib_hooks(text: str) -> list[str]:
    found: list[str] = []
    for label, pat in MATHLIB_HOOK_PATTERNS:
        if pat.search(text):
            found.append(label)
    return found


def index_challenge_to_db(
    challenge_dir: Path = LEAN_CHALLENGE_DIR,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Parse Challenge.lean, verify SHA-256 provenance, build dependency graph, and store in SQLite."""
    from rhexas_gln import DEFAULT_DB_PATH

    db_file = db_path or DEFAULT_DB_PATH
    challenge_path = challenge_dir / "Challenge.lean"
    comparator_path = challenge_dir / "comparator.json"

    prov = verify_provenance(challenge_dir)
    decls, sections, comp_meta = parse_challenge_file(challenge_path, comparator_path)
    edges = build_dependency_graph(decls)

    headline_indices = [i for i, d in enumerate(decls) if d.is_headline]
    cones, _ = compute_transitive_cones(len(decls), edges, headline_indices)

    conn = connect_db(db_file)
    try:
        clear_audit_tables(conn)

        conn.executemany(
            """
            INSERT INTO sections (section_id, module_hint, line_start, line_end, auto_implicit, open_namespaces)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (s.section_id, s.module_hint, s.line_start, s.line_end, int(s.auto_implicit), json.dumps(s.open_namespaces))
                for s in sections
            ],
        )

        cur = conn.cursor()
        for d in decls:
            cur.execute(
                """
                INSERT INTO declarations (
                    full_name, short_name, kind, namespace, section_id,
                    line_start, line_end, in_comparator, is_headline, has_sorry,
                    auto_implicit, signature, body, body_lines, active_variables
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    d.full_name,
                    d.short_name,
                    d.kind,
                    d.namespace,
                    d.section_id,
                    d.line_start,
                    d.line_end,
                    int(d.in_comparator),
                    int(d.is_headline),
                    int(d.has_sorry),
                    int(d.auto_implicit),
                    d.signature,
                    d.body,
                    d.line_end - d.line_start + 1,
                    d.active_variables,
                ),
            )
            d.db_id = cur.lastrowid

        conn.executemany(
            "INSERT OR IGNORE INTO dependencies (src_id, dst_id) VALUES (?, ?)",
            [(decls[u].db_id, decls[v].db_id) for u, v in edges],
        )

        adj_direct: dict[int, int] = defaultdict(int)
        for u, _ in edges:
            adj_direct[u] += 1

        for h_idx in headline_indices:
            hd = decls[h_idx]
            cone = cones[h_idx]
            # Extract type after `theorem <name> :`
            colon_pos = hd.signature.find(":")
            prop_expr = hd.signature[colon_pos + 1 :].strip() if colon_pos != -1 else hd.signature
            clauses = split_top_level_conjuncts(prop_expr)

            custom_defs = sum(1 for j in cone if decls[j].kind in {"def", "abbrev"})
            custom_structs = sum(1 for j in cone if decls[j].kind in {"structure", "class", "inductive"})
            comp_deps = sum(1 for j in cone if decls[j].in_comparator)

            cone_text = hd.signature + "\n" + "\n".join(decls[j].signature for j in cone)
            hooks = detect_mathlib_hooks(cone_text)

            conn.execute(
                """
                INSERT INTO headline_theorems (
                    full_name, decl_id, line_start, line_end, clause_count, clauses_json,
                    direct_deps_count, transitive_deps_count, custom_defs_count,
                    custom_structures_count, comparator_deps_count, mathlib_hooks_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hd.full_name,
                    hd.db_id,
                    hd.line_start,
                    hd.line_end,
                    len(clauses),
                    json.dumps(clauses),
                    adj_direct[h_idx],
                    len(cone),
                    custom_defs,
                    custom_structs,
                    comp_deps,
                    json.dumps(hooks),
                ),
            )

        kind_counts: dict[str, int] = defaultdict(int)
        for d in decls:
            kind_counts[d.kind] += 1

        summary = {
            "repo": GLN_REPO,
            "commit": GLN_COMMIT,
            "indexed_at": datetime.now(timezone.utc).isoformat(),
            "provenance_verified": prov["ok"],
            "provenance": prov,
            "comparator": comp_meta,
            "total_lines": len(challenge_path.read_text(encoding="utf-8").splitlines()),
            "total_sections": len(sections),
            "total_declarations": len(decls),
            "total_edges": len(edges),
            "headline_count": len(headline_indices),
            "kind_counts": dict(kind_counts),
        }
        for k, v in summary.items():
            set_meta(conn, k, v)
        conn.commit()
        return summary
    finally:
        conn.close()

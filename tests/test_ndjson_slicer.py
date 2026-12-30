"""Unit tests for the streaming Lean 4 NDJSON 3.1.0 dependency-cone slicer."""

from __future__ import annotations

import json
from pathlib import Path

from rhexas_gln.ndjson_slicer import DynamicBitset, slice_ndjson_export


def test_dynamic_bitset() -> None:
    bs = DynamicBitset(16)
    assert bs.add(0) is True
    assert 0 in bs
    assert bs.add(1000) is True
    assert bs.add(1000) is False
    assert 1000 in bs
    assert 999 not in bs
    assert bs.count() == 2


def test_ndjson_slicer_minimal_cone_and_dense_renumbering(tmp_path: Path) -> None:
    """Build a synthetic Lean 4 NDJSON 3.1.0 export with an unrelated declaration + target theorem
    and verify slicing drops dead declarations, keeps transitive deps, and densely renumbers IDs."""
    records = [
        {"meta": {"exporter": {"name": "test", "version": "3.1.0"}, "lean": {"githash": "abc", "version": "4.34.1"}, "format": {"version": "3.1.0"}}},
        # Names (1-based)
        {"str": {"pre": 0, "str": "Unused"}, "in": 1},
        {"str": {"pre": 0, "str": "BaseProp"}, "in": 2},
        {"str": {"pre": 0, "str": "Results"}, "in": 3},
        {"str": {"pre": 3, "str": "target_thm"}, "in": 4},
        {"str": {"pre": 0, "str": "u"}, "in": 5},
        # Levels (1-based)
        {"param": 5, "il": 1},
        {"succ": 0, "il": 2},
        # Expressions (0-based!)
        {"sort": 0, "ie": 0},                                # Prop (Sort 0)
        {"const": {"name": 1, "us": []}, "ie": 1},           # Unused (dead)
        {"const": {"name": 2, "us": []}, "ie": 2},           # BaseProp (live)
        {"bvar": 0, "ie": 3},                                # bvar 0
        {"forallE": {"name": 5, "type": 2, "body": 2, "binderInfo": "default"}, "ie": 4},  # BaseProp -> BaseProp
        {"lam": {"name": 5, "type": 2, "body": 3, "binderInfo": "default"}, "ie": 5},      # fun h : BaseProp => h
        # Declarations: Unused axiom (should be dropped!), BaseProp axiom (live), Results.target_thm (live)
        {"axiom": {"name": 1, "levelParams": [], "type": 0, "isUnsafe": False}},
        {"axiom": {"name": 2, "levelParams": [], "type": 0, "isUnsafe": False}},
        {"thm": {"name": 4, "levelParams": [], "type": 4, "value": 5, "all": [4]}},
    ]

    src = tmp_path / "full.ndjson"
    with src.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")

    out = tmp_path / "sliced.ndjson"
    stats = slice_ndjson_export(src, out, ["Results.target_thm"], slice_name="target_thm", renumber=True)

    assert stats.missing_targets == []
    assert stats.decl_count == 2  # BaseProp + Results.target_thm (Unused dropped!)
    assert stats.fits_con_ron is True

    out_objs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    # Verify dense renumbering: Name IDs are 1..K, Expr IDs are 0..M-1!
    in_ids = [o["in"] for o in out_objs if "in" in o]
    ie_ids = [o["ie"] for o in out_objs if "ie" in o]
    assert in_ids == list(range(1, len(in_ids) + 1))
    assert ie_ids == list(range(0, len(ie_ids)))
    # Verify Unused is completely absent
    assert all(o.get("str", {}).get("str") != "Unused" for o in out_objs)


def test_fast_llvm_slicer_matches_reference(tmp_path: Path) -> None:
    """Verify LLVM @njit + rank1 fast slicer matches pure-Python reference slicer exactly."""
    from rhexas_gln.fast_slicer import fast_slice_ndjson_export

    records = [
        {"meta": {"exporter": {"name": "test", "version": "3.1.0"}, "lean": {"githash": "abc", "version": "4.34.1"}, "format": {"version": "3.1.0"}}},
        {"in": 1, "str": {"pre": 0, "str": "Unused"}},
        {"in": 2, "str": {"pre": 0, "str": "BaseProp"}},
        {"in": 3, "str": {"pre": 0, "str": "Results"}},
        {"in": 4, "str": {"pre": 3, "str": "target_thm"}},
        {"in": 5, "str": {"pre": 0, "str": "u"}},
        {"il": 1, "param": 5},
        {"il": 2, "succ": 0},
        {"ie": 0, "sort": 0},
        {"const": {"name": 1, "us": []}, "ie": 1},
        {"const": {"name": 2, "us": []}, "ie": 2},
        {"bvar": 0, "ie": 3},
        {"forallE": {"binderInfo": "default", "body": 2, "name": 5, "type": 2}, "ie": 4},
        {"ie": 5, "lam": {"binderInfo": "default", "body": 3, "name": 5, "type": 2}},
        {"axiom": {"isUnsafe": False, "levelParams": [], "name": 1, "type": 0}},
        {"axiom": {"isUnsafe": False, "levelParams": [], "name": 2, "type": 0}},
        {"thm": {"all": [4], "levelParams": [], "name": 4, "type": 4, "value": 5}},
    ]
    src = tmp_path / "full.ndjson"
    src.write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in records) + "\n", encoding="utf-8")

    ref_out = tmp_path / "ref.ndjson"
    fast_out = tmp_path / "fast.ndjson"
    s_ref = slice_ndjson_export(src, ref_out, ["Results.target_thm"], renumber=True)
    s_fast = fast_slice_ndjson_export(src, fast_out, ["Results.target_thm"], verbose=False)

    assert s_fast.decl_count == s_ref.decl_count == 2
    assert s_fast.expr_count == s_ref.expr_count
    assert s_fast.name_count == s_ref.name_count
    assert s_fast.line_count == s_ref.line_count
    # Verify exact semantic JSON equality line-by-line
    ref_objs = [json.loads(l) for l in ref_out.read_text(encoding="utf-8").splitlines()]
    fast_objs = [json.loads(l) for l in fast_out.read_text(encoding="utf-8").splitlines()]
    assert fast_objs == ref_objs

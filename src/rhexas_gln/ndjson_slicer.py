"""Streaming, low-memory Lean 4 NDJSON (v3.1.0) dependency-cone slicer with dense ID renumbering.

Designed to slice multi-gigabyte Lean 4 exports (such as Andrew V. Sutherland's 99.7 GB
`Results-solution.ndjson` for `constantterm/gln`) into self-contained, densely renumbered
per-theorem sub-exports that fit comfortably inside `con-ron`'s expression arena and
volunteer 16–32 GB RAM machines.

Algorithm overview (O(N) streaming, bitset-only memory footprint):
  1. Name pass (or single pass for uncompressed files): resolve target fully-qualified Lean
     declaration names (`Results.ramanujan_selberg`, etc.) to their integer `in` Name IDs.
  2. Reverse-topological closure pass(es): read the uncompressed NDJSON file backwards in
     large sequential chunks (zero 100 GB RAM graph!). Because `lean4export` emits Names,
     Levels, Expressions, and Declarations in topological order, a single reverse sweep
     propagates `needed_decls`, `needed_ie`, `needed_il`, and `needed_in` using compact
     dynamic bitsets (~250 MB for 2 billion expressions!). If mutual declarations trigger
     a forward reference, repeat until fixed point (typically 1–2 passes).
  3. Forward emit + dense renumbering pass: stream forward, emit only kept lines, and
     densely renumber kept `in`, `il`, `ie` IDs to `1..K` so `con-ron`'s expression arena
     allocates only `K` slots rather than the original sparse maximum ID.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:
    import orjson  # type: ignore

    def _loads(raw: bytes) -> dict[str, Any]:
        return orjson.loads(raw)

    def _dumps_line(obj: dict[str, Any]) -> bytes:
        return orjson.dumps(obj) + b"\n"

except ImportError:

    def _loads(raw: bytes) -> dict[str, Any]:
        return json.loads(raw)

    def _dumps_line(obj: dict[str, Any]) -> bytes:
        return (json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")

from rhexas_gln import DEFAULT_DB_PATH
from rhexas_gln.db import connect_db

# Measured empirically on Sutherland's MIT check machine (`probe-vm.sh`):
# con-ron accepted 1,071,000,000 lines (61.3 GB) and declined at 1,285,000,000 lines.
CON_RON_SAFE_LINE_LIMIT = 1_000_000_000


class DynamicBitset:
    """Memory-efficient growable bitset (~125 MB per 1 billion IDs)."""

    __slots__ = ("_buf",)

    def __init__(self, initial_bits: int = 1 << 16) -> None:
        self._buf = bytearray((initial_bits + 7) >> 3)

    def _ensure(self, bit: int) -> None:
        byte_idx = bit >> 3
        if byte_idx >= len(self._buf):
            new_len = max(byte_idx + 1, len(self._buf) * 2)
            self._buf.extend(b"\x00" * (new_len - len(self._buf)))

    def add(self, bit: int) -> bool:
        """Set bit; return True if it was previously unset."""
        if bit < 0:
            return False
        self._ensure(bit)
        byte_idx = bit >> 3
        mask = 1 << (bit & 7)
        if self._buf[byte_idx] & mask:
            return False
        self._buf[byte_idx] |= mask
        return True

    def __contains__(self, bit: int) -> bool:
        if bit < 0:
            return False
        byte_idx = bit >> 3
        if byte_idx >= len(self._buf):
            return False
        return bool(self._buf[byte_idx] & (1 << (bit & 7)))

    def count(self) -> int:
        return sum(b.bit_count() for b in self._buf)


@dataclass
class SliceStats:
    slice_name: str
    target_names: list[str]
    resolved_target_ids: dict[str, int]
    missing_targets: list[str]
    source_file: str
    output_file: str
    decl_count: int
    expr_count: int
    name_count: int
    level_count: int
    line_count: int
    uncompressed_bytes: int
    sha256: str
    passes: int
    elapsed_s: float
    fits_con_ron: bool


def iter_lines_reverse(path: Path, chunk_size: int = 8 << 20) -> Iterator[bytes]:
    """Yield raw lines (without trailing newline) from EOF back to BOF in O(chunk_size) RAM."""
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        carry = b""
        while pos > 0:
            read_sz = min(chunk_size, pos)
            pos -= read_sz
            f.seek(pos)
            buf = f.read(read_sz) + carry
            parts = buf.split(b"\n")
            carry = parts[0]
            for line in reversed(parts[1:]):
                if line:
                    yield line.rstrip(b"\r")
        if carry:
            yield carry.rstrip(b"\r")


def _extract_decl_name_ids(obj: dict[str, Any]) -> list[int]:
    """Return all constant Name IDs defined by a declaration object (empty if not a declaration)."""
    if "thm" in obj:
        return [obj["thm"]["name"]]
    if "def" in obj:
        return [obj["def"]["name"]]
    if "axiom" in obj:
        return [obj["axiom"]["name"]]
    if "opaque" in obj:
        return [obj["opaque"]["name"]]
    if "quot" in obj:
        return [obj["quot"]["name"]]
    if "inductive" in obj:
        ind = obj["inductive"]
        ids = [t["name"] for t in ind.get("types", ())]
        ids.extend(c["name"] for c in ind.get("ctors", ()))
        ids.extend(r["name"] for r in ind.get("recs", ()))
        return ids
    return []


def _mark_decl_refs(
    obj: dict[str, Any],
    needed_in: DynamicBitset,
    needed_il: DynamicBitset,
    needed_ie: DynamicBitset,
    needed_decls: DynamicBitset,
) -> bool:
    """Mark all Name, Level, Expr, and mutual-decl references of a kept declaration."""
    added_decl = False

    def mark_common(d: dict[str, Any]) -> None:
        nonlocal added_decl
        needed_in.add(d["name"])
        for lp in d.get("levelParams", ()):
            needed_in.add(lp)
        if "type" in d:
            needed_ie.add(d["type"])
        if "value" in d:
            needed_ie.add(d["value"])
        for al in d.get("all", ()):
            needed_in.add(al)
            if needed_decls.add(al):
                added_decl = True

    if "thm" in obj:
        mark_common(obj["thm"])
    elif "def" in obj:
        mark_common(obj["def"])
    elif "axiom" in obj:
        mark_common(obj["axiom"])
    elif "opaque" in obj:
        mark_common(obj["opaque"])
    elif "quot" in obj:
        mark_common(obj["quot"])
    elif "inductive" in obj:
        ind = obj["inductive"]
        for t in ind.get("types", ()):
            mark_common(t)
            for c in t.get("ctors", ()):
                needed_in.add(c)
                if needed_decls.add(c):
                    added_decl = True
        for c in ind.get("ctors", ()):
            mark_common(c)
            needed_in.add(c["induct"])
            if needed_decls.add(c["induct"]):
                added_decl = True
        for r in ind.get("recs", ()):
            mark_common(r)
            for rule in r.get("rules", ()):
                needed_in.add(rule["ctor"])
                needed_ie.add(rule["rhs"])
                if needed_decls.add(rule["ctor"]):
                    added_decl = True
    return added_decl


def _resolve_target_name_ids(
    ndjson_path: Path,
    target_names: list[str],
) -> dict[str, int]:
    """Resolve target Lean constant names (`Foo.Bar.baz`) to their integer `in` Name IDs.

    Streams forward and keeps a compact reverse trie of ONLY prefixes of `target_names`
    (O(|target_names|) RAM!) so even 10M+ Name lines take almost zero memory.
    """
    # Build prefix map: (parent_str, child_component) -> full_prefix_str
    # Root is "" (id 0).
    wanted_edges: dict[tuple[str, str | int], str] = {}
    target_set = set(target_names)
    for full in target_names:
        parts = full.split(".")
        cur = ""
        for p in parts:
            nxt = f"{cur}.{p}" if cur else p
            wanted_edges[(cur, p)] = nxt
            # Also support numeric components if any target contains `.0` etc.
            if p.isdigit():
                wanted_edges[(cur, int(p))] = nxt
            cur = nxt

    id_to_prefix: dict[int, str] = {0: ""}
    resolved: dict[str, int] = {}

    with ndjson_path.open("rb") as f:
        for raw in f:
            # Fast byte filter: only parse Name lines (`"in":`)
            if b'"in":' not in raw and b'"in" :' not in raw:
                continue
            obj = _loads(raw)
            nid = obj.get("in")
            if nid is None:
                continue
            if "str" in obj:
                pre = obj["str"]["pre"]
                if pre in id_to_prefix:
                    key = (id_to_prefix[pre], obj["str"]["str"])
                    if key in wanted_edges:
                        full_p = wanted_edges[key]
                        id_to_prefix[nid] = full_p
                        if full_p in target_set:
                            resolved[full_p] = nid
            elif "num" in obj:
                pre = obj["num"]["pre"]
                if pre in id_to_prefix:
                    key = (id_to_prefix[pre], obj["num"]["i"])
                    if key in wanted_edges:
                        full_p = wanted_edges[key]
                        id_to_prefix[nid] = full_p
                        if full_p in target_set:
                            resolved[full_p] = nid
            if len(resolved) == len(target_set):
                break

    return resolved


def _remap_id(old: int, table: dict[int, int]) -> int:
    """Remap 1-based Name/Level IDs where 0 is implicit (Name.anonymous / Level.zero)."""
    if old == 0:
        return 0
    return table[old]


def _remap_expr(old: int, table: dict[int, int]) -> int:
    """Remap 0-based Expr IDs (`ie` starts at 0 in Lean 4 NDJSON 3.1.0)."""
    return table[old]


def _renumber_object(
    obj: dict[str, Any],
    in_map: dict[int, int],
    il_map: dict[int, int],
    ie_map: dict[int, int],
) -> dict[str, Any]:
    """Rewrite all `in` (1-based), `il` (1-based), and `ie` (0-based) IDs to dense IDs."""
    # Name lines (1-based; 0 = Name.anonymous)
    if "in" in obj:
        new_id = len(in_map) + 1
        in_map[obj["in"]] = new_id
        if "str" in obj:
            return {"str": {"pre": _remap_id(obj["str"]["pre"], in_map), "str": obj["str"]["str"]}, "in": new_id}
        if "num" in obj:
            return {"num": {"pre": _remap_id(obj["num"]["pre"], in_map), "i": obj["num"]["i"]}, "in": new_id}
        return obj

    # Level lines (1-based; 0 = Level.zero)
    if "il" in obj:
        new_id = len(il_map) + 1
        il_map[obj["il"]] = new_id
        if "succ" in obj:
            return {"succ": _remap_id(obj["succ"], il_map), "il": new_id}
        if "max" in obj:
            a, b = obj["max"]
            return {"max": [_remap_id(a, il_map), _remap_id(b, il_map)], "il": new_id}
        if "imax" in obj:
            a, b = obj["imax"]
            return {"imax": [_remap_id(a, il_map), _remap_id(b, il_map)], "il": new_id}
        if "param" in obj:
            return {"param": _remap_id(obj["param"], in_map), "il": new_id}
        return obj

    # Expr lines (0-based!)
    if "ie" in obj:
        new_id = len(ie_map)
        ie_map[obj["ie"]] = new_id
        if "bvar" in obj:
            return {"bvar": obj["bvar"], "ie": new_id}
        if "sort" in obj:
            return {"sort": _remap_id(obj["sort"], il_map), "ie": new_id}
        if "const" in obj:
            c = obj["const"]
            return {
                "const": {"name": _remap_id(c["name"], in_map), "us": [_remap_id(u, il_map) for u in c["us"]]},
                "ie": new_id,
            }
        if "app" in obj:
            a = obj["app"]
            return {"app": {"fn": _remap_expr(a["fn"], ie_map), "arg": _remap_expr(a["arg"], ie_map)}, "ie": new_id}
        if "lam" in obj:
            l = obj["lam"]
            return {
                "lam": {
                    "name": _remap_id(l["name"], in_map),
                    "type": _remap_expr(l["type"], ie_map),
                    "body": _remap_expr(l["body"], ie_map),
                    "binderInfo": l["binderInfo"],
                },
                "ie": new_id,
            }
        if "forallE" in obj:
            fe = obj["forallE"]
            return {
                "forallE": {
                    "name": _remap_id(fe["name"], in_map),
                    "type": _remap_expr(fe["type"], ie_map),
                    "body": _remap_expr(fe["body"], ie_map),
                    "binderInfo": fe["binderInfo"],
                },
                "ie": new_id,
            }
        if "letE" in obj:
            le = obj["letE"]
            return {
                "letE": {
                    "name": _remap_id(le["name"], in_map),
                    "type": _remap_expr(le["type"], ie_map),
                    "value": _remap_expr(le["value"], ie_map),
                    "body": _remap_expr(le["body"], ie_map),
                    "nondep": le["nondep"],
                },
                "ie": new_id,
            }
        if "proj" in obj:
            p = obj["proj"]
            return {
                "proj": {
                    "typeName": _remap_id(p["typeName"], in_map),
                    "idx": p["idx"],
                    "struct": _remap_expr(p["struct"], ie_map),
                },
                "ie": new_id,
            }
        if "natVal" in obj:
            return {"natVal": obj["natVal"], "ie": new_id}
        if "strVal" in obj:
            return {"strVal": obj["strVal"], "ie": new_id}
        if "mdata" in obj:
            md = obj["mdata"]
            return {"mdata": {"expr": _remap_expr(md["expr"], ie_map), "data": md["data"]}, "ie": new_id}
        return obj

    # Declarations
    def remap_common(d: dict[str, Any]) -> dict[str, Any]:
        out = dict(d)
        out["name"] = _remap_id(d["name"], in_map)
        out["levelParams"] = [_remap_id(lp, in_map) for lp in d.get("levelParams", ())]
        if "type" in d:
            out["type"] = _remap_expr(d["type"], ie_map)
        if "value" in d:
            out["value"] = _remap_expr(d["value"], ie_map)
        if "all" in d:
            out["all"] = [_remap_id(al, in_map) for al in d["all"]]
        return out

    for key in ("thm", "def", "axiom", "opaque", "quot"):
        if key in obj:
            return {key: remap_common(obj[key])}

    if "inductive" in obj:
        ind = obj["inductive"]
        types_out = []
        for t in ind.get("types", ()):
            nt = remap_common(t)
            nt["ctors"] = [_remap_id(c, in_map) for c in t.get("ctors", ())]
            types_out.append(nt)
        ctors_out = []
        for c in ind.get("ctors", ()):
            nc = remap_common(c)
            nc["induct"] = _remap_id(c["induct"], in_map)
            ctors_out.append(nc)
        recs_out = []
        for r in ind.get("recs", ()):
            nr = remap_common(r)
            nr["rules"] = [
                {"ctor": _remap_id(rule["ctor"], in_map), "nfields": rule["nfields"], "rhs": _remap_expr(rule["rhs"], ie_map)}
                for rule in r.get("rules", ())
            ]
            recs_out.append(nr)
        return {"inductive": {"types": types_out, "ctors": ctors_out, "recs": recs_out}}

    return obj


def slice_ndjson_export(
    source_path: Path,
    output_path: Path,
    target_names: list[str],
    *,
    slice_name: str | None = None,
    renumber: bool = True,
    db_path: Path | None = None,
) -> SliceStats:
    """Slice minimal self-contained dependency cone for `target_names` from an uncompressed Lean NDJSON export."""
    t0 = time.monotonic()
    source_path = Path(source_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    resolved = _resolve_target_name_ids(source_path, target_names)
    missing = [n for n in target_names if n not in resolved]

    needed_decls = DynamicBitset()
    needed_in = DynamicBitset()
    needed_il = DynamicBitset()
    needed_ie = DynamicBitset()

    for nid in resolved.values():
        needed_decls.add(nid)
        needed_in.add(nid)

    # Reverse-topological fixed-point closure pass(es)
    passes = 0
    while True:
        passes += 1
        changed = False
        for raw in iter_lines_reverse(source_path):
            obj = _loads(raw)
            if "meta" in obj:
                continue

            if "in" in obj:
                nid = obj["in"]
                if nid in needed_in:
                    if "str" in obj:
                        needed_in.add(obj["str"]["pre"])
                    elif "num" in obj:
                        needed_in.add(obj["num"]["pre"])
                continue

            if "il" in obj:
                lid = obj["il"]
                if lid in needed_il:
                    if "succ" in obj:
                        needed_il.add(obj["succ"])
                    elif "max" in obj:
                        needed_il.add(obj["max"][0])
                        needed_il.add(obj["max"][1])
                    elif "imax" in obj:
                        needed_il.add(obj["imax"][0])
                        needed_il.add(obj["imax"][1])
                    elif "param" in obj:
                        needed_in.add(obj["param"])
                continue

            if "ie" in obj:
                eid = obj["ie"]
                if eid in needed_ie:
                    if "sort" in obj:
                        needed_il.add(obj["sort"])
                    elif "const" in obj:
                        c = obj["const"]
                        needed_in.add(c["name"])
                        if needed_decls.add(c["name"]):
                            changed = True
                        for u in c["us"]:
                            needed_il.add(u)
                    elif "app" in obj:
                        needed_ie.add(obj["app"]["fn"])
                        needed_ie.add(obj["app"]["arg"])
                    elif "lam" in obj:
                        needed_in.add(obj["lam"]["name"])
                        needed_ie.add(obj["lam"]["type"])
                        needed_ie.add(obj["lam"]["body"])
                    elif "forallE" in obj:
                        needed_in.add(obj["forallE"]["name"])
                        needed_ie.add(obj["forallE"]["type"])
                        needed_ie.add(obj["forallE"]["body"])
                    elif "letE" in obj:
                        needed_in.add(obj["letE"]["name"])
                        needed_ie.add(obj["letE"]["type"])
                        needed_ie.add(obj["letE"]["value"])
                        needed_ie.add(obj["letE"]["body"])
                    elif "proj" in obj:
                        needed_in.add(obj["proj"]["typeName"])
                        if needed_decls.add(obj["proj"]["typeName"]):
                            changed = True
                        needed_ie.add(obj["proj"]["struct"])
                    elif "mdata" in obj:
                        needed_ie.add(obj["mdata"]["expr"])
                continue

            # Declaration line
            decl_ids = _extract_decl_name_ids(obj)
            if decl_ids and any(did in needed_decls for did in decl_ids):
                # Mark all sibling names in a mutual inductive group as needed
                for did in decl_ids:
                    needed_decls.add(did)
                    needed_in.add(did)
                if _mark_decl_refs(obj, needed_in, needed_il, needed_ie, needed_decls):
                    changed = True

        # Check if any newly added decl was passed earlier in reverse order;
        # after pass 1, if `changed` is False, closure is complete. Even if `changed`
        # was True during pass 1 (normal on pass 1 as we discover dependencies), we only
        # need a second pass if a *forward* dependency occurred. Track with prev_decl_count!
        if passes == 1:
            prev_decl_cnt = needed_decls.count()
            prev_ie_cnt = needed_ie.count()
            # Run a fast check pass only if mutual declarations might have forward refs
            if not changed:
                break
            continue
        cur_decl_cnt = needed_decls.count()
        cur_ie_cnt = needed_ie.count()
        if cur_decl_cnt == prev_decl_cnt and cur_ie_cnt == prev_ie_cnt:
            break
        prev_decl_cnt = cur_decl_cnt
        prev_ie_cnt = cur_ie_cnt

    # Forward emit + dense renumbering pass
    in_map: dict[int, int] = {}
    il_map: dict[int, int] = {}
    ie_map: dict[int, int] = {}

    decl_count = 0
    expr_count = 0
    name_count = 0
    level_count = 0
    line_count = 0
    hasher = hashlib.sha256()

    with source_path.open("rb") as fin, output_path.open("wb") as fout:
        for raw in fin:
            line = raw.strip()
            if not line:
                continue
            obj = _loads(line)
            keep = False
            if "meta" in obj:
                keep = True
            elif "in" in obj:
                if obj["in"] in needed_in:
                    keep = True
                    name_count += 1
            elif "il" in obj:
                if obj["il"] in needed_il:
                    keep = True
                    level_count += 1
            elif "ie" in obj:
                if obj["ie"] in needed_ie:
                    keep = True
                    expr_count += 1
            else:
                decl_ids = _extract_decl_name_ids(obj)
                if decl_ids and any(did in needed_decls for did in decl_ids):
                    keep = True
                    decl_count += 1

            if keep:
                out_obj = _renumber_object(obj, in_map, il_map, ie_map) if (renumber and "meta" not in obj) else obj
                encoded = _dumps_line(out_obj)
                fout.write(encoded)
                hasher.update(encoded)
                line_count += 1

    elapsed = round(time.monotonic() - t0, 2)
    out_bytes = output_path.stat().st_size
    fits = line_count < CON_RON_SAFE_LINE_LIMIT
    sname = slice_name or output_path.stem

    stats = SliceStats(
        slice_name=sname,
        target_names=target_names,
        resolved_target_ids=resolved,
        missing_targets=missing,
        source_file=str(source_path),
        output_file=str(output_path),
        decl_count=decl_count,
        expr_count=expr_count,
        name_count=name_count,
        level_count=level_count,
        line_count=line_count,
        uncompressed_bytes=out_bytes,
        sha256=hasher.hexdigest().lower(),
        passes=passes,
        elapsed_s=elapsed,
        fits_con_ron=fits,
    )

    if db_path is not None:
        conn = connect_db(db_path)
        try:
            conn.execute(
                """
                INSERT INTO ndjson_slices (
                    slice_name, target_names_json, source_file, output_file,
                    decl_count, expr_count, name_count, level_count, line_count,
                    uncompressed_bytes, sha256, fits_con_ron, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slice_name) DO UPDATE SET
                    target_names_json = excluded.target_names_json,
                    source_file = excluded.source_file,
                    output_file = excluded.output_file,
                    decl_count = excluded.decl_count,
                    expr_count = excluded.expr_count,
                    name_count = excluded.name_count,
                    level_count = excluded.level_count,
                    line_count = excluded.line_count,
                    uncompressed_bytes = excluded.uncompressed_bytes,
                    sha256 = excluded.sha256,
                    fits_con_ron = excluded.fits_con_ron,
                    created_at = excluded.created_at
                """,
                (
                    stats.slice_name,
                    json.dumps(stats.target_names),
                    stats.source_file,
                    stats.output_file,
                    stats.decl_count,
                    stats.expr_count,
                    stats.name_count,
                    stats.level_count,
                    stats.line_count,
                    stats.uncompressed_bytes,
                    stats.sha256,
                    int(stats.fits_con_ron),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    return stats


def verify_slice_with_kernels(
    slice_path: Path,
    slice_name: str | None = None,
    *,
    challenge_slice_path: Path | None = None,
    toolchain_dir: Path | None = None,
    db_path: Path | None = DEFAULT_DB_PATH,
    emit_telemetry: bool = True,
    target_label: str = "",
    decl_count: int = 0,
    expr_count: int = 0,
    name_count: int = 0,
    level_count: int = 0,
    skip_leanchecker: bool = False,
) -> dict[str, Any]:
    """Run independent Lean 4 kernels (fast multi-threaded con-ron/con-leche first, then leanchecker)
    with live per-kernel heartbeat telemetry so the Workbench never appears frozen."""
    if toolchain_dir is None:
        elan_tc = Path.home() / ".elan" / "toolchains"
        cands = sorted(elan_tc.glob("leanprover--lean4---v4.37*")) + sorted(elan_tc.glob("leanprover--lean4---v4.36*"))
        if not cands:
            raise FileNotFoundError(f"No Lean v4.36/v4.37 toolchain found under {elan_tc}")
        toolchain_dir = cands[-1] / "bin"

    slice_path = Path(slice_path)
    slice_bytes = slice_path.stat().st_size if slice_path.exists() else 0
    results: dict[str, Any] = {
        "toolchain_bin": str(toolchain_dir),
        "slice": str(slice_path),
        "challenge_slice": str(challenge_slice_path) if challenge_slice_path else None,
        "kernels": {},
    }
    ext = ".exe" if os.name == "nt" else ""

    # Run fast multi-threaded kernels first (con-ron, con-ron --compare, con-leche, con-leche --compare),
    # then single-threaded leanchecker last!
    kernel_cmds: list[tuple[str, list[str]]] = [
        ("con_ron", [str(toolchain_dir / f"con-ron{ext}"), str(slice_path)]),
    ]
    if challenge_slice_path is not None and Path(challenge_slice_path).exists():
        kernel_cmds.append(
            ("con_ron_compare", [str(toolchain_dir / f"con-ron{ext}"), "--compare", str(challenge_slice_path), str(slice_path)])
        )
    kernel_cmds.append(("con_leche", [str(toolchain_dir / f"con-leche{ext}"), str(slice_path)]))
    if challenge_slice_path is not None and Path(challenge_slice_path).exists():
        kernel_cmds.append(
            ("con_leche_compare", [str(toolchain_dir / f"con-leche{ext}"), "--compare", str(challenge_slice_path), str(slice_path)])
        )
    if not skip_leanchecker:
        kernel_cmds.append(("leanchecker", [str(toolchain_dir / f"leanchecker{ext}"), "--from-export", str(slice_path)]))

    total_k = len(kernel_cmds)
    write_state = None
    if emit_telemetry:
        from rhexas_gln.telemetry import write_worker_state
        write_state = write_worker_state

    label = slice_name or slice_path.stem
    completed_summary: list[str] = []

    for idx, (kname, cmd) in enumerate(kernel_cmds):
        exe = Path(cmd[0])
        if not exe.exists():
            results["kernels"][kname] = {"status": "missing_binary", "exit_code": None, "elapsed_s": 0.0, "output": ""}
            continue

        base_pct = (idx / total_k) * 100.0
        span_pct = (1.0 / total_k) * 100.0
        t0 = time.monotonic()

        if write_state is not None:
            write_state(
                stage="verify",
                active=True,
                task_title=f"Verifying `{label}` ({idx + 1}/{total_k}: {kname})",
                detail=f"Started {kname} on {slice_bytes / (1024 * 1024):.1f} MB slice"
                + (f" | Done: {', '.join(completed_summary)}" if completed_summary else ""),
                progress_pct=base_pct + 2.0,
                bytes_done=slice_bytes,
                bytes_total=slice_bytes,
                pass_name=f"Kernel {idx + 1}/{total_k}: {kname} (0s)",
                direction="forward",
                cursor_frac=(idx + 0.1) / total_k,
                needed_decls=decl_count,
                needed_exprs=expr_count,
                needed_names=name_count,
                needed_levels=level_count,
                target_theorem=target_label or label,
                log_event=f"[{idx + 1}/{total_k}] Starting `{kname}` on {slice_path.name}",
            )

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        # Live heartbeat every 2 seconds while subprocess runs so Workbench UI stays responsive
        while True:
            try:
                stdout_txt, stderr_txt = proc.communicate(timeout=2.0)
                break
            except subprocess.TimeoutExpired:
                el = time.monotonic() - t0
                if write_state is not None:
                    # Asymptotic sub-progress within this kernel's slice so bar advances visibly
                    sub_frac = 0.85 * (1.0 - 1.0 / (1.0 + el / 45.0))
                    write_state(
                        stage="verify",
                        active=True,
                        task_title=f"Verifying `{label}` ({idx + 1}/{total_k}: {kname})",
                        detail=f"Running {kname} ({el:.0f}s elapsed)"
                        + (f" | Done: {', '.join(completed_summary)}" if completed_summary else ""),
                        progress_pct=base_pct + sub_frac * span_pct,
                        bytes_done=slice_bytes,
                        bytes_total=slice_bytes,
                        pass_name=f"Kernel {idx + 1}/{total_k}: {kname} ({el:.0f}s)",
                        direction="forward",
                        cursor_frac=(idx + sub_frac) / total_k,
                        needed_decls=decl_count,
                        needed_exprs=expr_count,
                        needed_names=name_count,
                        needed_levels=level_count,
                        target_theorem=target_label or label,
                    )

        elapsed = round(time.monotonic() - t0, 2)
        out = ((stdout_txt or "") + ("\n" + stderr_txt if stderr_txt else "")).strip()
        status = "passed" if proc.returncode == 0 else f"failed_rc_{proc.returncode}"
        results["kernels"][kname] = {
            "status": status,
            "exit_code": proc.returncode,
            "elapsed_s": elapsed,
            "output": out[:2000],
        }
        completed_summary.append(f"{kname}={status}({elapsed:.0f}s)")

        if write_state is not None:
            first_line = out.splitlines()[0][:140] if out else status
            write_state(
                stage="verify",
                active=(idx + 1 < total_k),
                task_title=f"Verifying `{label}` ({idx + 1}/{total_k} complete)",
                detail=", ".join(completed_summary),
                progress_pct=((idx + 1) / total_k) * 100.0,
                bytes_done=slice_bytes,
                bytes_total=slice_bytes,
                pass_name=f"Finished {kname}: {status} ({elapsed:.1f}s)",
                direction="forward" if (idx + 1 < total_k) else "idle",
                cursor_frac=(idx + 1) / total_k,
                needed_decls=decl_count,
                needed_exprs=expr_count,
                needed_names=name_count,
                needed_levels=level_count,
                target_theorem=target_label or label,
                log_event=f"[{idx + 1}/{total_k}] `{kname}` -> {status} ({elapsed:.1f}s): {first_line}",
            )

    if db_path is not None and slice_name:
        cr = results["kernels"].get("con_ron", {}).get("status", "pending")
        crc = results["kernels"].get("con_ron_compare", {}).get("status")
        cl = results["kernels"].get("con_leche", {}).get("status", "pending")
        clc = results["kernels"].get("con_leche_compare", {}).get("status")
        cr_disp = f"{cr} (cmp: {crc})" if crc else cr
        cl_disp = f"{cl} (cmp: {clc})" if clc else cl
        conn = connect_db(db_path)
        try:
            conn.execute(
                "UPDATE ndjson_slices SET con_ron_status = ?, con_leche_status = ? WHERE slice_name = ?",
                (cr_disp, cl_disp, slice_name),
            )
            conn.commit()
        finally:
            conn.close()

    return results

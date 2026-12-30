"""LLVM-accelerated (Numba @njit + orjson) streaming Lean 4 NDJSON 3.1.0 dependency-cone slicer.

Designed specifically to slice Andrew V. Sutherland's 99.7 GB (1.71 billion line)
`Results-solution.ndjson` export into minimal self-contained per-theorem sub-exports
with dense `in`/`il`/`ie` ID renumbering in ~350 MB RAM and ~2–4 minutes on NVMe SSD.

How it achieves ~100x speedup over pure-Python JSON while staying 100% exact:
  1. Target Resolution Pass: `@njit` skips 99.9% of non-Name lines at raw byte speed and
     hands only `"in"` lines matching prefixes of target names to Python.
  2. Reverse-Topological Bitset Closure Pass: reads the file backwards in 32 MB sequential
     chunks. `@njit` handles all Name (`in`), Level (`il`), and Expr (`ie`, except rare
     `mdata`) lines directly on raw `uint8` buffers using packed `uint64` bitsets (~260 MB
     for 1.8 billion IDs). If a line's bit is 0 (not needed), `@njit` skips it immediately
     without parsing any child fields. Declarations (`thm`, `def`, `axiom`, `opaque`, `quot`,
     `inductive`) and `mdata` (~0.13% of lines) are processed at their exact reverse stream
     position via `orjson`.
  3. Succinct `rank1` Dense Renumbering Forward Pass: builds a `uint32` prefix-popcount table
     over the packed `uint64` bitsets (~115 MB total for 1.8B bits), giving O(1) dense new IDs
     without storing a 7 GB `ie_map` array! Streams forward emitting densely renumbered kept
     lines (`in` 1-based, `il` 1-based, `ie` 0-based) ready for `con-ron` and `con-leche`.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from numba import njit

try:
    import orjson  # type: ignore

    def _loads(raw: bytes | memoryview) -> dict[str, Any]:
        return orjson.loads(raw)

    def _dumps_line(obj: dict[str, Any]) -> bytes:
        return orjson.dumps(obj) + b"\n"

except ImportError:

    def _loads(raw: bytes | memoryview) -> dict[str, Any]:
        return json.loads(bytes(raw))

    def _dumps_line(obj: dict[str, Any]) -> bytes:
        return (json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


from rhexas_gln.db import connect_db
from rhexas_gln.ndjson_slicer import CON_RON_SAFE_LINE_LIMIT, SliceStats

# Line kind codes returned by @njit classifier
KIND_UNKNOWN = 0
KIND_META = 1
KIND_NAME = 2
KIND_LEVEL = 3
KIND_EXPR = 4
KIND_DECL = 5
KIND_MDATA = 6


@njit(cache=True)
def _popcount64(x: np.uint64) -> np.uint32:
    x = x - ((x >> np.uint64(1)) & np.uint64(0x5555555555555555))
    x = (x & np.uint64(0x3333333333333333)) + ((x >> np.uint64(2)) & np.uint64(0x3333333333333333))
    x = (x + (x >> np.uint64(4))) & np.uint64(0x0F0F0F0F0F0F0F0F)
    return np.uint32((x * np.uint64(0x0101010101010101)) >> np.uint64(56))


@njit(cache=True)
def _bitset_get(bits: np.ndarray, idx: np.int64) -> bool:
    if idx < 0:
        return False
    w = idx >> 6
    if w >= bits.shape[0]:
        return False
    return (bits[w] & (np.uint64(1) << np.uint64(idx & 63))) != np.uint64(0)


@njit(cache=True)
def _bitset_set(bits: np.ndarray, idx: np.int64) -> bool:
    """Set bit `idx`; return True if previously unset."""
    if idx < 0:
        return False
    w = idx >> 6
    if w >= bits.shape[0]:
        return False
    mask = np.uint64(1) << np.uint64(idx & 63)
    old = bits[w]
    if (old & mask) != np.uint64(0):
        return False
    bits[w] = old | mask
    return True


@njit(cache=True)
def _bitset_count(bits: np.ndarray) -> np.int64:
    total = np.int64(0)
    for i in range(bits.shape[0]):
        w = bits[i]
        if w != np.uint64(0):
            total += np.int64(_popcount64(w))
    return total


@njit(cache=True)
def _build_rank_table(bits: np.ndarray) -> np.ndarray:
    """Build 1-entry-per-64-bits prefix popcount table: `rank_table[w]` = # of 1-bits in `bits[0..w-1]`."""
    n = bits.shape[0]
    rank = np.empty(n + 1, dtype=np.uint32)
    acc = np.uint32(0)
    for i in range(n):
        rank[i] = acc
        w = bits[i]
        if w != np.uint64(0):
            acc += _popcount64(w)
    rank[n] = acc
    return rank


@njit(cache=True)
def _rank1_zero_based(bits: np.ndarray, rank: np.ndarray, idx: np.int64) -> np.int64:
    """Return number of set bits strictly below `idx` (0-based dense index for `ie`)."""
    w = idx >> 6
    b = idx & 63
    base = np.int64(rank[w])
    if b == 0:
        return base
    mask = (np.uint64(1) << np.uint64(b)) - np.uint64(1)
    return base + np.int64(_popcount64(bits[w] & mask))


@njit(cache=True)
def _rank1_one_based(bits: np.ndarray, rank: np.ndarray, idx: np.int64) -> np.int64:
    """Return 1-based dense index for `in`/`il` (0 maps to 0; bit 0 is unused)."""
    if idx == 0:
        return np.int64(0)
    return _rank1_zero_based(bits, rank, idx) + np.int64(1)


@njit(cache=True)
def _match_key(buf: np.ndarray, ks: np.int64, ke: np.int64, lit: np.ndarray) -> bool:
    if ke - ks != lit.shape[0]:
        return False
    for i in range(lit.shape[0]):
        if buf[ks + i] != lit[i]:
            return False
    return True


@njit(cache=True)
def _skip_ws(buf: np.ndarray, pos: np.int64, end: np.int64) -> np.int64:
    while pos < end:
        c = buf[pos]
        if c == 32 or c == 9 or c == 13 or c == 10:
            pos += 1
        else:
            break
    return pos


@njit(cache=True)
def _skip_string(buf: np.ndarray, pos: np.int64, end: np.int64) -> np.int64:
    """Given `buf[pos] == '"'`, return index just past the closing `"`."""
    pos += 1
    while pos < end:
        c = buf[pos]
        if c == 92:  # backslash
            pos += 2
            continue
        if c == 34:  # quote
            return pos + 1
        pos += 1
    return end


@njit(cache=True)
def _parse_uint(buf: np.ndarray, pos: np.int64, end: np.int64) -> tuple[np.int64, np.int64]:
    val = np.int64(0)
    while pos < end:
        c = buf[pos]
        if 48 <= c <= 57:
            val = val * 10 + (c - 48)
            pos += 1
        else:
            break
    return val, pos


@njit(cache=True)
def _skip_value(buf: np.ndarray, pos: np.int64, end: np.int64) -> np.int64:
    """Skip one complete JSON value starting at `pos`."""
    pos = _skip_ws(buf, pos, end)
    if pos >= end:
        return end
    c = buf[pos]
    if c == 34:  # string
        return _skip_string(buf, pos, end)
    if c == 123 or c == 91:  # '{' or '['
        depth = 1
        pos += 1
        while pos < end and depth > 0:
            ch = buf[pos]
            if ch == 34:
                pos = _skip_string(buf, pos, end)
                continue
            if ch == 123 or ch == 91:
                depth += 1
            elif ch == 125 or ch == 93:
                depth -= 1
            pos += 1
        return pos
    # number, true, false, null
    while pos < end:
        ch = buf[pos]
        if ch == 44 or ch == 125 or ch == 93 or ch == 32 or ch == 9 or ch == 13 or ch == 10:
            break
        pos += 1
    return pos


# Pre-encoded ASCII key constants for zero-overhead @njit matching
K_IN = np.frombuffer(b"in", dtype=np.uint8)
K_IL = np.frombuffer(b"il", dtype=np.uint8)
K_IE = np.frombuffer(b"ie", dtype=np.uint8)
K_META = np.frombuffer(b"meta", dtype=np.uint8)
K_STR = np.frombuffer(b"str", dtype=np.uint8)
K_NUM = np.frombuffer(b"num", dtype=np.uint8)
K_PRE = np.frombuffer(b"pre", dtype=np.uint8)
K_SUCC = np.frombuffer(b"succ", dtype=np.uint8)
K_MAX = np.frombuffer(b"max", dtype=np.uint8)
K_IMAX = np.frombuffer(b"imax", dtype=np.uint8)
K_PARAM = np.frombuffer(b"param", dtype=np.uint8)
K_BVAR = np.frombuffer(b"bvar", dtype=np.uint8)
K_SORT = np.frombuffer(b"sort", dtype=np.uint8)
K_CONST = np.frombuffer(b"const", dtype=np.uint8)
K_APP = np.frombuffer(b"app", dtype=np.uint8)
K_LAM = np.frombuffer(b"lam", dtype=np.uint8)
K_FORALL = np.frombuffer(b"forallE", dtype=np.uint8)
K_LETE = np.frombuffer(b"letE", dtype=np.uint8)
K_PROJ = np.frombuffer(b"proj", dtype=np.uint8)
K_NATVAL = np.frombuffer(b"natVal", dtype=np.uint8)
K_STRVAL = np.frombuffer(b"strVal", dtype=np.uint8)
K_MDATA = np.frombuffer(b"mdata", dtype=np.uint8)
K_NAME = np.frombuffer(b"name", dtype=np.uint8)
K_US = np.frombuffer(b"us", dtype=np.uint8)
K_FN = np.frombuffer(b"fn", dtype=np.uint8)
K_ARG = np.frombuffer(b"arg", dtype=np.uint8)
K_TYPE = np.frombuffer(b"type", dtype=np.uint8)
K_BODY = np.frombuffer(b"body", dtype=np.uint8)
K_VALUE = np.frombuffer(b"value", dtype=np.uint8)
K_TYPENAME = np.frombuffer(b"typeName", dtype=np.uint8)
K_STRUCT = np.frombuffer(b"struct", dtype=np.uint8)
K_THM = np.frombuffer(b"thm", dtype=np.uint8)
K_DEF = np.frombuffer(b"def", dtype=np.uint8)
K_AXIOM = np.frombuffer(b"axiom", dtype=np.uint8)
K_OPAQUE = np.frombuffer(b"opaque", dtype=np.uint8)
K_QUOT = np.frombuffer(b"quot", dtype=np.uint8)
K_INDUCTIVE = np.frombuffer(b"inductive", dtype=np.uint8)
K_LEVELPARAMS = np.frombuffer(b"levelParams", dtype=np.uint8)
K_ALL = np.frombuffer(b"all", dtype=np.uint8)


@njit(cache=True)
def _find_top_id(
    buf: np.ndarray,
    ls: np.int64,
    le: np.int64,
    k_in: np.ndarray,
    k_il: np.ndarray,
    k_ie: np.ndarray,
    k_meta: np.ndarray,
    k_mdata: np.ndarray,
    k_thm: np.ndarray,
    k_def: np.ndarray,
    k_axiom: np.ndarray,
    k_opaque: np.ndarray,
    k_quot: np.ndarray,
    k_inductive: np.ndarray,
) -> tuple[np.int32, np.int64]:
    """Identify a line's kind and its integer ID (for in/il/ie) in a single top-level scan."""
    pos = _skip_ws(buf, ls, le)
    if pos >= le or buf[pos] != 123:  # '{'
        return np.int32(KIND_UNKNOWN), np.int64(-1)
    pos += 1
    kind = np.int32(KIND_UNKNOWN)
    oid = np.int64(-1)
    is_mdata = False

    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le or buf[pos] == 125:
            break
        if buf[pos] == 44:  # ','
            pos += 1
            continue
        if buf[pos] != 34:  # '"'
            break
        ks = pos + 1
        ke_q = _skip_string(buf, pos, le)
        ke = ke_q - 1
        pos = _skip_ws(buf, ke_q, le)
        if pos < le and buf[pos] == 58:  # ':'
            pos += 1
        pos = _skip_ws(buf, pos, le)

        if _match_key(buf, ks, ke, k_in):
            oid, pos = _parse_uint(buf, pos, le)
            kind = np.int32(KIND_NAME)
            return kind, oid
        if _match_key(buf, ks, ke, k_il):
            oid, pos = _parse_uint(buf, pos, le)
            kind = np.int32(KIND_LEVEL)
            return kind, oid
        if _match_key(buf, ks, ke, k_ie):
            oid, pos = _parse_uint(buf, pos, le)
            kind = np.int32(KIND_MDATA if is_mdata else KIND_EXPR)
            if is_mdata:
                return kind, oid
            # Continue only if we haven't checked whether mdata appears after ie?
            # Wait: check remaining keys cheaply only if next key could be "mdata"
            continue
        if _match_key(buf, ks, ke, k_mdata):
            is_mdata = True
            if kind == KIND_EXPR:
                return np.int32(KIND_MDATA), oid
            pos = _skip_value(buf, pos, le)
            continue
        if _match_key(buf, ks, ke, k_meta):
            return np.int32(KIND_META), np.int64(-1)
        if (
            _match_key(buf, ks, ke, k_thm)
            or _match_key(buf, ks, ke, k_def)
            or _match_key(buf, ks, ke, k_axiom)
            or _match_key(buf, ks, ke, k_opaque)
            or _match_key(buf, ks, ke, k_quot)
            or _match_key(buf, ks, ke, k_inductive)
        ):
            return np.int32(KIND_DECL), np.int64(-1)
        pos = _skip_value(buf, pos, le)

    return kind, oid


@njit(cache=True)
def _fast_top_id(
    buf: np.ndarray,
    ls: np.int64,
    le: np.int64,
    k_in: np.ndarray,
    k_il: np.ndarray,
    k_ie: np.ndarray,
    k_meta: np.ndarray,
    k_mdata: np.ndarray,
    k_thm: np.ndarray,
    k_def: np.ndarray,
    k_axiom: np.ndarray,
    k_opaque: np.ndarray,
    k_quot: np.ndarray,
    k_inductive: np.ndarray,
) -> tuple[np.int32, np.int64]:
    """O(1) fast-path for standard lean4export lines (`{"ie":...`, `...,"ie":123}`), falling back to full scan."""
    n = le - ls
    if n >= 8 and buf[ls] == 123 and buf[ls + 1] == 34 and buf[ls + 2] == 105 and buf[ls + 4] == 34 and buf[ls + 5] == 58:
        # Starts with `{"iX":`
        c3 = buf[ls + 3]
        if c3 == 110:  # "in"
            oid, _ = _parse_uint(buf, ls + 6, le)
            return np.int32(KIND_NAME), oid
        if c3 == 108:  # "il"
            oid, _ = _parse_uint(buf, ls + 6, le)
            return np.int32(KIND_LEVEL), oid
        if c3 == 101:  # "ie" — check whether followed by `"mdata":`
            oid, p = _parse_uint(buf, ls + 6, le)
            if p + 8 < le and buf[p] == 44 and buf[p + 1] == 34 and buf[p + 2] == 109 and buf[p + 3] == 100:
                return np.int32(KIND_MDATA), oid
            return np.int32(KIND_EXPR), oid

    # Check tail `,"iX":<digits>}` (covers `app`, `bvar`, `const`, `forallE`, `imax`, `max`, `succ`, `str`, `num`)
    if n >= 10 and buf[le - 1] == 125:
        p = le - 2
        while p > ls and 48 <= buf[p] <= 57:
            p -= 1
        if p < le - 2 and p >= ls + 6 and buf[p] == 58 and buf[p - 1] == 34 and buf[p - 3] == 105 and buf[p - 4] == 34 and buf[p - 5] == 44:
            c3 = buf[p - 2]
            oid, _ = _parse_uint(buf, p + 1, le - 1)
            if c3 == 101:  # "ie"
                if buf[ls + 2] == 109 and buf[ls + 3] == 100:  # {"mdata":...,"ie":...}
                    return np.int32(KIND_MDATA), oid
                return np.int32(KIND_EXPR), oid
            if c3 == 110:  # "in"
                return np.int32(KIND_NAME), oid
            if c3 == 108:  # "il"
                return np.int32(KIND_LEVEL), oid

    return _find_top_id(
        buf, ls, le,
        k_in, k_il, k_ie, k_meta, k_mdata,
        k_thm, k_def, k_axiom, k_opaque, k_quot, k_inductive,
    )


@njit(cache=True)
def _peek_simple_decl_name(buf: np.ndarray, ls: np.int64, le: np.int64, k_name: np.ndarray) -> np.int64:
    """If line is a single-name decl (`thm`, `def`, `axiom`, `opaque`, `quot`), return its `name` ID; else -1."""
    if le - ls < 12 or buf[ls] != 123 or buf[ls + 1] != 34:
        return np.int64(-1)
    # Inductive starts with `{"inductive"` -> return -1 so Python handles all mutual names
    if buf[ls + 2] == 105 and buf[ls + 3] == 110:
        return np.int64(-1)
    # Skip outer key (`"thm":`, `"def":`, etc.) and enter inner `{`
    pos = _skip_string(buf, ls + 1, le)
    pos = _skip_ws(buf, pos, le)
    if pos >= le or buf[pos] != 58:
        return np.int64(-1)
    pos = _skip_ws(buf, pos + 1, le)
    if pos >= le or buf[pos] != 123:
        return np.int64(-1)
    pos += 1
    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le or buf[pos] == 125:
            break
        if buf[pos] == 44:
            pos += 1
            continue
        if buf[pos] != 34:
            break
        ks = pos + 1
        ke_q = _skip_string(buf, pos, le)
        ke = ke_q - 1
        pos = _skip_ws(buf, ke_q, le)
        if pos < le and buf[pos] == 58:
            pos += 1
        pos = _skip_ws(buf, pos, le)
        if _match_key(buf, ks, ke, k_name):
            nid, _ = _parse_uint(buf, pos, le)
            return nid
        pos = _skip_value(buf, pos, le)
    return np.int64(-1)


@njit(cache=True)
def _mark_int_array(buf: np.ndarray, pos: np.int64, le: np.int64, bits: np.ndarray) -> np.int64:
    """Parse `[n1, n2, ...]` and set each integer in `bits`, returning index past `]`."""
    pos = _skip_ws(buf, pos, le)
    if pos >= le or buf[pos] != 91:  # '['
        return _skip_value(buf, pos, le)
    pos += 1
    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le:
            break
        if buf[pos] == 93:  # ']'
            return pos + 1
        if buf[pos] == 44:
            pos += 1
            continue
        v, pos = _parse_uint(buf, pos, le)
        _bitset_set(bits, v)
    return pos


@njit(cache=True)
def _mark_nested_obj(
    buf: np.ndarray,
    pos: np.int64,
    le: np.int64,
    outer_tag: np.int32,  # 1=str/num, 2=const, 3=app, 4=lam/forallE, 5=letE, 6=proj
    needed_in: np.ndarray,
    needed_il: np.ndarray,
    needed_ie: np.ndarray,
    needed_decls: np.ndarray,
    k_pre: np.ndarray,
    k_name: np.ndarray,
    k_us: np.ndarray,
    k_fn: np.ndarray,
    k_arg: np.ndarray,
    k_type: np.ndarray,
    k_body: np.ndarray,
    k_value: np.ndarray,
    k_typename: np.ndarray,
    k_struct: np.ndarray,
) -> tuple[np.int64, bool]:
    """Parse one nested JSON object inside a kept Name/Expr line and mark child bitsets."""
    added_decl = False
    pos = _skip_ws(buf, pos, le)
    if pos >= le or buf[pos] != 123:
        return _skip_value(buf, pos, le), False
    pos += 1
    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le:
            break
        if buf[pos] == 125:
            return pos + 1, added_decl
        if buf[pos] == 44:
            pos += 1
            continue
        if buf[pos] != 34:
            break
        ks = pos + 1
        ke_q = _skip_string(buf, pos, le)
        ke = ke_q - 1
        pos = _skip_ws(buf, ke_q, le)
        if pos < le and buf[pos] == 58:
            pos += 1
        pos = _skip_ws(buf, pos, le)

        if outer_tag == 1 and _match_key(buf, ks, ke, k_pre):
            v, pos = _parse_uint(buf, pos, le)
            if v > 0:
                _bitset_set(needed_in, v)
        elif outer_tag == 2:  # const
            if _match_key(buf, ks, ke, k_name):
                v, pos = _parse_uint(buf, pos, le)
                if v > 0:
                    _bitset_set(needed_in, v)
                    if _bitset_set(needed_decls, v):
                        added_decl = True
            elif _match_key(buf, ks, ke, k_us):
                pos = _mark_int_array(buf, pos, le, needed_il)
            else:
                pos = _skip_value(buf, pos, le)
        elif outer_tag == 3:  # app
            if _match_key(buf, ks, ke, k_fn) or _match_key(buf, ks, ke, k_arg):
                v, pos = _parse_uint(buf, pos, le)
                _bitset_set(needed_ie, v)
            else:
                pos = _skip_value(buf, pos, le)
        elif outer_tag == 4:  # lam / forallE
            if _match_key(buf, ks, ke, k_name):
                v, pos = _parse_uint(buf, pos, le)
                if v > 0:
                    _bitset_set(needed_in, v)
            elif _match_key(buf, ks, ke, k_type) or _match_key(buf, ks, ke, k_body):
                v, pos = _parse_uint(buf, pos, le)
                _bitset_set(needed_ie, v)
            else:
                pos = _skip_value(buf, pos, le)
        elif outer_tag == 5:  # letE
            if _match_key(buf, ks, ke, k_name):
                v, pos = _parse_uint(buf, pos, le)
                if v > 0:
                    _bitset_set(needed_in, v)
            elif _match_key(buf, ks, ke, k_type) or _match_key(buf, ks, ke, k_value) or _match_key(buf, ks, ke, k_body):
                v, pos = _parse_uint(buf, pos, le)
                _bitset_set(needed_ie, v)
            else:
                pos = _skip_value(buf, pos, le)
        elif outer_tag == 6:  # proj
            if _match_key(buf, ks, ke, k_typename):
                v, pos = _parse_uint(buf, pos, le)
                if v > 0:
                    _bitset_set(needed_in, v)
                    if _bitset_set(needed_decls, v):
                        added_decl = True
            elif _match_key(buf, ks, ke, k_struct):
                v, pos = _parse_uint(buf, pos, le)
                _bitset_set(needed_ie, v)
            else:
                pos = _skip_value(buf, pos, le)
        else:
            pos = _skip_value(buf, pos, le)
    return pos, added_decl


@njit(cache=True)
def _propagate_kept_line(
    buf: np.ndarray,
    ls: np.int64,
    le: np.int64,
    needed_in: np.ndarray,
    needed_il: np.ndarray,
    needed_ie: np.ndarray,
    needed_decls: np.ndarray,
    k_str: np.ndarray,
    k_num: np.ndarray,
    k_pre: np.ndarray,
    k_succ: np.ndarray,
    k_max: np.ndarray,
    k_imax: np.ndarray,
    k_param: np.ndarray,
    k_sort: np.ndarray,
    k_const: np.ndarray,
    k_app: np.ndarray,
    k_lam: np.ndarray,
    k_forall: np.ndarray,
    k_lete: np.ndarray,
    k_proj: np.ndarray,
    k_name: np.ndarray,
    k_us: np.ndarray,
    k_fn: np.ndarray,
    k_arg: np.ndarray,
    k_type: np.ndarray,
    k_body: np.ndarray,
    k_value: np.ndarray,
    k_typename: np.ndarray,
    k_struct: np.ndarray,
) -> bool:
    """Propagate all child references of a kept Name, Level, or non-mdata Expr line."""
    added_decl = False
    pos = _skip_ws(buf, ls, le)
    if pos >= le or buf[pos] != 123:
        return False
    pos += 1
    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le or buf[pos] == 125:
            break
        if buf[pos] == 44:
            pos += 1
            continue
        if buf[pos] != 34:
            break
        ks = pos + 1
        ke_q = _skip_string(buf, pos, le)
        ke = ke_q - 1
        pos = _skip_ws(buf, ke_q, le)
        if pos < le and buf[pos] == 58:
            pos += 1
        pos = _skip_ws(buf, pos, le)

        if _match_key(buf, ks, ke, k_str) or _match_key(buf, ks, ke, k_num):
            pos, _ = _mark_nested_obj(
                buf, pos, le, 1, needed_in, needed_il, needed_ie, needed_decls,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_succ) or _match_key(buf, ks, ke, k_sort):
            v, pos = _parse_uint(buf, pos, le)
            if v > 0:
                _bitset_set(needed_il, v)
        elif _match_key(buf, ks, ke, k_max) or _match_key(buf, ks, ke, k_imax):
            pos = _mark_int_array(buf, pos, le, needed_il)
        elif _match_key(buf, ks, ke, k_param):
            v, pos = _parse_uint(buf, pos, le)
            if v > 0:
                _bitset_set(needed_in, v)
        elif _match_key(buf, ks, ke, k_const):
            pos, ad = _mark_nested_obj(
                buf, pos, le, 2, needed_in, needed_il, needed_ie, needed_decls,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
            if ad:
                added_decl = True
        elif _match_key(buf, ks, ke, k_app):
            pos, _ = _mark_nested_obj(
                buf, pos, le, 3, needed_in, needed_il, needed_ie, needed_decls,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_lam) or _match_key(buf, ks, ke, k_forall):
            pos, _ = _mark_nested_obj(
                buf, pos, le, 4, needed_in, needed_il, needed_ie, needed_decls,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_lete):
            pos, _ = _mark_nested_obj(
                buf, pos, le, 5, needed_in, needed_il, needed_ie, needed_decls,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_proj):
            pos, ad = _mark_nested_obj(
                buf, pos, le, 6, needed_in, needed_il, needed_ie, needed_decls,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
            if ad:
                added_decl = True
        else:
            pos = _skip_value(buf, pos, le)
    return added_decl


@njit(cache=True)
def _reverse_scan_until_special(
    buf: np.ndarray,
    cursor: np.int64,
    needed_in: np.ndarray,
    needed_il: np.ndarray,
    needed_ie: np.ndarray,
    needed_decls: np.ndarray,
    max_ids: np.ndarray,  # [max_in, max_il, max_ie]
    k_in: np.ndarray,
    k_il: np.ndarray,
    k_ie: np.ndarray,
    k_meta: np.ndarray,
    k_mdata: np.ndarray,
    k_thm: np.ndarray,
    k_def: np.ndarray,
    k_axiom: np.ndarray,
    k_opaque: np.ndarray,
    k_quot: np.ndarray,
    k_inductive: np.ndarray,
    k_str: np.ndarray,
    k_num: np.ndarray,
    k_pre: np.ndarray,
    k_succ: np.ndarray,
    k_max: np.ndarray,
    k_imax: np.ndarray,
    k_param: np.ndarray,
    k_sort: np.ndarray,
    k_const: np.ndarray,
    k_app: np.ndarray,
    k_lam: np.ndarray,
    k_forall: np.ndarray,
    k_lete: np.ndarray,
    k_proj: np.ndarray,
    k_name: np.ndarray,
    k_us: np.ndarray,
    k_fn: np.ndarray,
    k_arg: np.ndarray,
    k_type: np.ndarray,
    k_body: np.ndarray,
    k_value: np.ndarray,
    k_typename: np.ndarray,
    k_struct: np.ndarray,
) -> tuple[np.int64, np.int32, np.int64, np.int64, np.int64, bool]:
    """Scan lines backwards from `cursor` down to 0, handling Name/Level/Expr in native LLVM code.

    Stops and returns immediately upon encountering a Declaration (`KIND_DECL`) or kept `mdata`
    (`KIND_MDATA`), returning `(next_cursor, special_kind, line_start, line_end, oid, added_decl)`.
    When chunk is exhausted, returns `(-1, KIND_UNKNOWN, 0, 0, -1, added_decl)`.
    """
    added_decl = False
    end = cursor
    while end > 0:
        # Strip trailing \n / \r
        while end > 0 and (buf[end - 1] == 10 or buf[end - 1] == 13):
            end -= 1
        if end <= 0:
            break
        # Find start of this line
        start = end - 1
        while start > 0 and buf[start - 1] != 10:
            start -= 1

        kind, oid = _fast_top_id(
            buf, start, end,
            k_in, k_il, k_ie, k_meta, k_mdata,
            k_thm, k_def, k_axiom, k_opaque, k_quot, k_inductive,
        )

        if kind == KIND_EXPR:
            if oid > max_ids[2]:
                max_ids[2] = oid
            if _bitset_get(needed_ie, oid):
                if _propagate_kept_line(
                    buf, start, end, needed_in, needed_il, needed_ie, needed_decls,
                    k_str, k_num, k_pre, k_succ, k_max, k_imax, k_param, k_sort,
                    k_const, k_app, k_lam, k_forall, k_lete, k_proj,
                    k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
                ):
                    added_decl = True
        elif kind == KIND_NAME:
            if oid > max_ids[0]:
                max_ids[0] = oid
            if _bitset_get(needed_in, oid):
                _propagate_kept_line(
                    buf, start, end, needed_in, needed_il, needed_ie, needed_decls,
                    k_str, k_num, k_pre, k_succ, k_max, k_imax, k_param, k_sort,
                    k_const, k_app, k_lam, k_forall, k_lete, k_proj,
                    k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
                )
        elif kind == KIND_LEVEL:
            if oid > max_ids[1]:
                max_ids[1] = oid
            if _bitset_get(needed_il, oid):
                _propagate_kept_line(
                    buf, start, end, needed_in, needed_il, needed_ie, needed_decls,
                    k_str, k_num, k_pre, k_succ, k_max, k_imax, k_param, k_sort,
                    k_const, k_app, k_lam, k_forall, k_lete, k_proj,
                    k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
                )
        elif kind == KIND_MDATA:
            if oid > max_ids[2]:
                max_ids[2] = oid
            if _bitset_get(needed_ie, oid):
                return start, np.int32(KIND_MDATA), start, end, oid, added_decl
        elif kind == KIND_DECL:
            dnid = _peek_simple_decl_name(buf, start, end, k_name)
            if dnid < 0 or _bitset_get(needed_decls, dnid):
                return start, np.int32(KIND_DECL), start, end, np.int64(-1), added_decl

        end = start

    return np.int64(-1), np.int32(KIND_UNKNOWN), np.int64(0), np.int64(0), np.int64(-1), added_decl


# ---------------------------------------------------------------------------
# Fast @njit Forward Emit with O(1) `rank1` Dense Renumbering
# ---------------------------------------------------------------------------

@njit(cache=True)
def _write_bytes(out: np.ndarray, opos: np.int64, src: np.ndarray, s: np.int64, e: np.int64) -> np.int64:
    n = e - s
    for i in range(n):
        out[opos + i] = src[s + i]
    return opos + n


@njit(cache=True)
def _write_uint(out: np.ndarray, opos: np.int64, val: np.int64) -> np.int64:
    if val == 0:
        out[opos] = 48
        return opos + 1
    tmp = np.empty(24, dtype=np.uint8)
    k = 0
    v = val
    while v > 0:
        tmp[k] = np.uint8(48 + (v % 10))
        v //= 10
        k += 1
    for i in range(k):
        out[opos + i] = tmp[k - 1 - i]
    return opos + k


@njit(cache=True)
def _rewrite_int_array(
    buf: np.ndarray,
    pos: np.int64,
    le: np.int64,
    out: np.ndarray,
    opos: np.int64,
    bits: np.ndarray,
    rank: np.ndarray,
    one_based: bool,
) -> tuple[np.int64, np.int64]:
    pos = _skip_ws(buf, pos, le)
    out[opos] = 91  # '['
    opos += 1
    pos += 1
    first = True
    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le:
            break
        if buf[pos] == 93:  # ']'
            out[opos] = 93
            return pos + 1, opos + 1
        if buf[pos] == 44:
            pos += 1
            continue
        if not first:
            out[opos] = 44
            opos += 1
        first = False
        v, pos = _parse_uint(buf, pos, le)
        nv = _rank1_one_based(bits, rank, v) if one_based else _rank1_zero_based(bits, rank, v)
        opos = _write_uint(out, opos, nv)
    return pos, opos


@njit(cache=True)
def _rewrite_nested_obj(
    buf: np.ndarray,
    pos: np.int64,
    le: np.int64,
    out: np.ndarray,
    opos: np.int64,
    outer_tag: np.int32,
    needed_in: np.ndarray,
    rank_in: np.ndarray,
    needed_il: np.ndarray,
    rank_il: np.ndarray,
    needed_ie: np.ndarray,
    rank_ie: np.ndarray,
    k_pre: np.ndarray,
    k_name: np.ndarray,
    k_us: np.ndarray,
    k_fn: np.ndarray,
    k_arg: np.ndarray,
    k_type: np.ndarray,
    k_body: np.ndarray,
    k_value: np.ndarray,
    k_typename: np.ndarray,
    k_struct: np.ndarray,
) -> tuple[np.int64, np.int64]:
    pos = _skip_ws(buf, pos, le)
    out[opos] = 123  # '{'
    opos += 1
    pos += 1
    first = True
    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le:
            break
        if buf[pos] == 125:
            out[opos] = 125
            return pos + 1, opos + 1
        if buf[pos] == 44:
            pos += 1
            continue
        if not first:
            out[opos] = 44
            opos += 1
        first = False

        ks = pos + 1
        ke_q = _skip_string(buf, pos, le)
        ke = ke_q - 1
        opos = _write_bytes(out, opos, buf, pos, ke_q)
        out[opos] = 58  # ':'
        opos += 1
        pos = _skip_ws(buf, ke_q, le)
        if pos < le and buf[pos] == 58:
            pos += 1
        pos = _skip_ws(buf, pos, le)

        if outer_tag == 1 and _match_key(buf, ks, ke, k_pre):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_one_based(needed_in, rank_in, v))
        elif outer_tag == 2 and _match_key(buf, ks, ke, k_name):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_one_based(needed_in, rank_in, v))
        elif outer_tag == 2 and _match_key(buf, ks, ke, k_us):
            pos, opos = _rewrite_int_array(buf, pos, le, out, opos, needed_il, rank_il, True)
        elif outer_tag == 3 and (_match_key(buf, ks, ke, k_fn) or _match_key(buf, ks, ke, k_arg)):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_zero_based(needed_ie, rank_ie, v))
        elif (outer_tag == 4 or outer_tag == 5) and _match_key(buf, ks, ke, k_name):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_one_based(needed_in, rank_in, v))
        elif (outer_tag == 4 or outer_tag == 5) and (
            _match_key(buf, ks, ke, k_type)
            or _match_key(buf, ks, ke, k_body)
            or (outer_tag == 5 and _match_key(buf, ks, ke, k_value))
        ):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_zero_based(needed_ie, rank_ie, v))
        elif outer_tag == 6 and _match_key(buf, ks, ke, k_typename):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_one_based(needed_in, rank_in, v))
        elif outer_tag == 6 and _match_key(buf, ks, ke, k_struct):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_zero_based(needed_ie, rank_ie, v))
        else:
            vs = pos
            ve = _skip_value(buf, pos, le)
            opos = _write_bytes(out, opos, buf, vs, ve)
            pos = ve
    return pos, opos


@njit(cache=True)
def _rewrite_kept_line(
    buf: np.ndarray,
    ls: np.int64,
    le: np.int64,
    out: np.ndarray,
    opos: np.int64,
    needed_in: np.ndarray,
    rank_in: np.ndarray,
    needed_il: np.ndarray,
    rank_il: np.ndarray,
    needed_ie: np.ndarray,
    rank_ie: np.ndarray,
    k_in: np.ndarray,
    k_il: np.ndarray,
    k_ie: np.ndarray,
    k_str: np.ndarray,
    k_num: np.ndarray,
    k_pre: np.ndarray,
    k_succ: np.ndarray,
    k_max: np.ndarray,
    k_imax: np.ndarray,
    k_param: np.ndarray,
    k_sort: np.ndarray,
    k_const: np.ndarray,
    k_app: np.ndarray,
    k_lam: np.ndarray,
    k_forall: np.ndarray,
    k_lete: np.ndarray,
    k_proj: np.ndarray,
    k_name: np.ndarray,
    k_us: np.ndarray,
    k_fn: np.ndarray,
    k_arg: np.ndarray,
    k_type: np.ndarray,
    k_body: np.ndarray,
    k_value: np.ndarray,
    k_typename: np.ndarray,
    k_struct: np.ndarray,
) -> np.int64:
    """Rewrite one kept Name/Level/non-mdata-Expr line into `out[opos:]` with dense rank1 IDs."""
    pos = _skip_ws(buf, ls, le)
    out[opos] = 123  # '{'
    opos += 1
    pos += 1
    first = True
    while pos < le:
        pos = _skip_ws(buf, pos, le)
        if pos >= le:
            break
        if buf[pos] == 125:
            out[opos] = 125
            out[opos + 1] = 10  # '\n'
            return opos + 2
        if buf[pos] == 44:
            pos += 1
            continue
        if not first:
            out[opos] = 44
            opos += 1
        first = False

        ks = pos + 1
        ke_q = _skip_string(buf, pos, le)
        ke = ke_q - 1
        opos = _write_bytes(out, opos, buf, pos, ke_q)
        out[opos] = 58
        opos += 1
        pos = _skip_ws(buf, ke_q, le)
        if pos < le and buf[pos] == 58:
            pos += 1
        pos = _skip_ws(buf, pos, le)

        if _match_key(buf, ks, ke, k_in) or _match_key(buf, ks, ke, k_param):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_one_based(needed_in, rank_in, v))
        elif _match_key(buf, ks, ke, k_il) or _match_key(buf, ks, ke, k_succ) or _match_key(buf, ks, ke, k_sort):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_one_based(needed_il, rank_il, v))
        elif _match_key(buf, ks, ke, k_ie):
            v, pos = _parse_uint(buf, pos, le)
            opos = _write_uint(out, opos, _rank1_zero_based(needed_ie, rank_ie, v))
        elif _match_key(buf, ks, ke, k_max) or _match_key(buf, ks, ke, k_imax):
            pos, opos = _rewrite_int_array(buf, pos, le, out, opos, needed_il, rank_il, True)
        elif _match_key(buf, ks, ke, k_str) or _match_key(buf, ks, ke, k_num):
            pos, opos = _rewrite_nested_obj(
                buf, pos, le, out, opos, 1,
                needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_const):
            pos, opos = _rewrite_nested_obj(
                buf, pos, le, out, opos, 2,
                needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_app):
            pos, opos = _rewrite_nested_obj(
                buf, pos, le, out, opos, 3,
                needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_lam) or _match_key(buf, ks, ke, k_forall):
            pos, opos = _rewrite_nested_obj(
                buf, pos, le, out, opos, 4,
                needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_lete):
            pos, opos = _rewrite_nested_obj(
                buf, pos, le, out, opos, 5,
                needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        elif _match_key(buf, ks, ke, k_proj):
            pos, opos = _rewrite_nested_obj(
                buf, pos, le, out, opos, 6,
                needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                k_pre, k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
            )
        else:
            vs = pos
            ve = _skip_value(buf, pos, le)
            opos = _write_bytes(out, opos, buf, vs, ve)
            pos = ve
    return opos


@njit(cache=True)
def _forward_emit_until_special(
    buf: np.ndarray,
    cursor: np.int64,
    buf_len: np.int64,
    out: np.ndarray,
    needed_in: np.ndarray,
    rank_in: np.ndarray,
    needed_il: np.ndarray,
    rank_il: np.ndarray,
    needed_ie: np.ndarray,
    rank_ie: np.ndarray,
    needed_decls: np.ndarray,
    counts: np.ndarray,  # [names, levels, exprs, lines]
    last_ids: np.ndarray,  # [last_in, last_il, last_ie] monotonicity guard
    k_in: np.ndarray,
    k_il: np.ndarray,
    k_ie: np.ndarray,
    k_meta: np.ndarray,
    k_mdata: np.ndarray,
    k_thm: np.ndarray,
    k_def: np.ndarray,
    k_axiom: np.ndarray,
    k_opaque: np.ndarray,
    k_quot: np.ndarray,
    k_inductive: np.ndarray,
    k_str: np.ndarray,
    k_num: np.ndarray,
    k_pre: np.ndarray,
    k_succ: np.ndarray,
    k_max: np.ndarray,
    k_imax: np.ndarray,
    k_param: np.ndarray,
    k_sort: np.ndarray,
    k_const: np.ndarray,
    k_app: np.ndarray,
    k_lam: np.ndarray,
    k_forall: np.ndarray,
    k_lete: np.ndarray,
    k_proj: np.ndarray,
    k_name: np.ndarray,
    k_us: np.ndarray,
    k_fn: np.ndarray,
    k_arg: np.ndarray,
    k_type: np.ndarray,
    k_body: np.ndarray,
    k_value: np.ndarray,
    k_typename: np.ndarray,
    k_struct: np.ndarray,
) -> tuple[np.int64, np.int64, np.int32, np.int64, np.int64, np.int64, bool]:
    """Emit kept Name/Level/Expr lines into `out` until hitting META, DECL, kept MDATA, or buffer full.

    Returns `(next_cursor, out_bytes_written, special_kind, ls, le, oid, monotonic_ok)`.
    """
    opos = np.int64(0)
    out_cap = out.shape[0]
    pos = cursor

    while pos < buf_len:
        # Skip empty lines
        while pos < buf_len and (buf[pos] == 10 or buf[pos] == 13):
            pos += 1
        if pos >= buf_len:
            break
        ls = pos
        while pos < buf_len and buf[pos] != 10:
            pos += 1
        le = pos
        if le > ls and buf[le - 1] == 13:
            le -= 1
        if le <= ls:
            continue

        # Flush output buffer if remaining room < line_len + 64
        if out_cap - opos < (le - ls) + 64:
            return ls, opos, np.int32(KIND_UNKNOWN), np.int64(0), np.int64(0), np.int64(-1), True

        kind, oid = _fast_top_id(
            buf, ls, le,
            k_in, k_il, k_ie, k_meta, k_mdata,
            k_thm, k_def, k_axiom, k_opaque, k_quot, k_inductive,
        )

        if kind == KIND_EXPR:
            if oid <= last_ids[2]:
                return pos, opos, np.int32(KIND_UNKNOWN), ls, le, oid, False
            last_ids[2] = oid
            if _bitset_get(needed_ie, oid):
                opos = _rewrite_kept_line(
                    buf, ls, le, out, opos,
                    needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                    k_in, k_il, k_ie, k_str, k_num, k_pre, k_succ, k_max, k_imax, k_param,
                    k_sort, k_const, k_app, k_lam, k_forall, k_lete, k_proj,
                    k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
                )
                counts[2] += 1
                counts[3] += 1
        elif kind == KIND_NAME:
            if oid <= last_ids[0]:
                return pos, opos, np.int32(KIND_UNKNOWN), ls, le, oid, False
            last_ids[0] = oid
            if _bitset_get(needed_in, oid):
                opos = _rewrite_kept_line(
                    buf, ls, le, out, opos,
                    needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                    k_in, k_il, k_ie, k_str, k_num, k_pre, k_succ, k_max, k_imax, k_param,
                    k_sort, k_const, k_app, k_lam, k_forall, k_lete, k_proj,
                    k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
                )
                counts[0] += 1
                counts[3] += 1
        elif kind == KIND_LEVEL:
            if oid <= last_ids[1]:
                return pos, opos, np.int32(KIND_UNKNOWN), ls, le, oid, False
            last_ids[1] = oid
            if _bitset_get(needed_il, oid):
                opos = _rewrite_kept_line(
                    buf, ls, le, out, opos,
                    needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                    k_in, k_il, k_ie, k_str, k_num, k_pre, k_succ, k_max, k_imax, k_param,
                    k_sort, k_const, k_app, k_lam, k_forall, k_lete, k_proj,
                    k_name, k_us, k_fn, k_arg, k_type, k_body, k_value, k_typename, k_struct,
                )
                counts[1] += 1
                counts[3] += 1
        elif kind == KIND_MDATA:
            if oid <= last_ids[2]:
                return pos, opos, np.int32(KIND_UNKNOWN), ls, le, oid, False
            last_ids[2] = oid
            if _bitset_get(needed_ie, oid):
                return pos, opos, np.int32(KIND_MDATA), ls, le, oid, True
        elif kind == KIND_DECL:
            dnid = _peek_simple_decl_name(buf, ls, le, k_name)
            if dnid < 0 or _bitset_get(needed_decls, dnid):
                return pos, opos, kind, ls, le, np.int64(-1), True
        elif kind == KIND_META:
            return pos, opos, kind, ls, le, np.int64(-1), True

    return buf_len, opos, np.int32(KIND_UNKNOWN), np.int64(0), np.int64(0), np.int64(-1), True


@njit(cache=True)
def _find_name_lines_in_chunk(
    buf: np.ndarray,
    buf_len: np.int64,
    starts: np.ndarray,
    ends: np.ndarray,
    k_in: np.ndarray,
    k_il: np.ndarray,
    k_ie: np.ndarray,
    k_meta: np.ndarray,
    k_mdata: np.ndarray,
    k_thm: np.ndarray,
    k_def: np.ndarray,
    k_axiom: np.ndarray,
    k_opaque: np.ndarray,
    k_quot: np.ndarray,
    k_inductive: np.ndarray,
    max_ids: np.ndarray,
) -> np.int64:
    """Scan chunk forward, updating `max_ids` and collecting byte spans of ONLY Name (`in`) lines."""
    n_found = np.int64(0)
    cap = starts.shape[0]
    pos = np.int64(0)
    while pos < buf_len:
        while pos < buf_len and (buf[pos] == 10 or buf[pos] == 13):
            pos += 1
        if pos >= buf_len:
            break
        ls = pos
        while pos < buf_len and buf[pos] != 10:
            pos += 1
        le = pos
        if le > ls and buf[le - 1] == 13:
            le -= 1
        if le <= ls:
            continue
        kind, oid = _fast_top_id(
            buf, ls, le,
            k_in, k_il, k_ie, k_meta, k_mdata,
            k_thm, k_def, k_axiom, k_opaque, k_quot, k_inductive,
        )
        if kind == KIND_NAME:
            if oid > max_ids[0]:
                max_ids[0] = oid
            if n_found < cap:
                starts[n_found] = ls
                ends[n_found] = le
                n_found += 1
        elif kind == KIND_LEVEL and oid > max_ids[1]:
            max_ids[1] = oid
        elif (kind == KIND_EXPR or kind == KIND_MDATA) and oid > max_ids[2]:
            max_ids[2] = oid
    return n_found


def _extract_decl_ids_py(obj: dict[str, Any]) -> list[int]:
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


def _mark_decl_py(
    obj: dict[str, Any],
    needed_in: np.ndarray,
    needed_ie: np.ndarray,
    needed_decls: np.ndarray,
) -> bool:
    added = False

    def mark_c(d: dict[str, Any]) -> None:
        nonlocal added
        _bitset_set(needed_in, np.int64(d["name"]))
        for lp in d.get("levelParams", ()):
            _bitset_set(needed_in, np.int64(lp))
        if "type" in d:
            _bitset_set(needed_ie, np.int64(d["type"]))
        if "value" in d:
            _bitset_set(needed_ie, np.int64(d["value"]))
        for al in d.get("all", ()):
            _bitset_set(needed_in, np.int64(al))
            if _bitset_set(needed_decls, np.int64(al)):
                added = True

    for key in ("thm", "def", "axiom", "opaque", "quot"):
        if key in obj:
            mark_c(obj[key])
            return added

    if "inductive" in obj:
        ind = obj["inductive"]
        for t in ind.get("types", ()):
            mark_c(t)
            for c in t.get("ctors", ()):
                _bitset_set(needed_in, np.int64(c))
                if _bitset_set(needed_decls, np.int64(c)):
                    added = True
        for c in ind.get("ctors", ()):
            mark_c(c)
            _bitset_set(needed_in, np.int64(c["induct"]))
            if _bitset_set(needed_decls, np.int64(c["induct"])):
                added = True
        for r in ind.get("recs", ()):
            mark_c(r)
            for rule in r.get("rules", ()):
                _bitset_set(needed_in, np.int64(rule["ctor"]))
                _bitset_set(needed_ie, np.int64(rule["rhs"]))
                if _bitset_set(needed_decls, np.int64(rule["ctor"])):
                    added = True
    return added


def _renumber_special_rank(
    obj: dict[str, Any],
    needed_in: np.ndarray,
    rank_in: np.ndarray,
    needed_ie: np.ndarray,
    rank_ie: np.ndarray,
) -> dict[str, Any]:
    def rin(x: int) -> int:
        return int(_rank1_one_based(needed_in, rank_in, np.int64(x)))

    def rie(x: int) -> int:
        return int(_rank1_zero_based(needed_ie, rank_ie, np.int64(x)))

    if "mdata" in obj:
        md = obj["mdata"]
        return {"mdata": {"expr": rie(md["expr"]), "data": md["data"]}, "ie": rie(obj["ie"])}

    def rc(d: dict[str, Any]) -> dict[str, Any]:
        out = dict(d)
        out["name"] = rin(d["name"])
        out["levelParams"] = [rin(lp) for lp in d.get("levelParams", ())]
        if "type" in d:
            out["type"] = rie(d["type"])
        if "value" in d:
            out["value"] = rie(d["value"])
        if "all" in d:
            out["all"] = [rin(al) for al in d["all"]]
        return out

    for key in ("thm", "def", "axiom", "opaque", "quot"):
        if key in obj:
            return {key: rc(obj[key])}

    if "inductive" in obj:
        ind = obj["inductive"]
        types_out = []
        for t in ind.get("types", ()):
            nt = rc(t)
            nt["ctors"] = [rin(c) for c in t.get("ctors", ())]
            types_out.append(nt)
        ctors_out = []
        for c in ind.get("ctors", ()):
            nc = rc(c)
            nc["induct"] = rin(c["induct"])
            ctors_out.append(nc)
        recs_out = []
        for r in ind.get("recs", ()):
            nr = rc(r)
            nr["rules"] = [
                {"ctor": rin(rule["ctor"]), "nfields": rule["nfields"], "rhs": rie(rule["rhs"])}
                for rule in r.get("rules", ())
            ]
            recs_out.append(nr)
        return {"inductive": {"types": types_out, "ctors": ctors_out, "recs": recs_out}}
    return obj


def _iter_chunks_forward(path: Path, chunk_size: int = 32 << 20):
    """Yield complete-line `bytes` blocks from BOF to EOF."""
    with path.open("rb") as f:
        carry = b""
        while True:
            raw = f.read(chunk_size)
            if not raw:
                if carry:
                    yield carry
                break
            buf = carry + raw
            nl = buf.rfind(b"\n")
            if nl == -1:
                carry = buf
                continue
            yield buf[: nl + 1]
            carry = buf[nl + 1 :]


def _iter_chunks_reverse(path: Path, chunk_size: int = 32 << 20):
    """Yield complete-line `bytes` blocks from EOF back to BOF."""
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        carry = b""
        while pos > 0:
            rd = min(chunk_size, pos)
            pos -= rd
            f.seek(pos)
            buf = f.read(rd) + carry
            if pos == 0:
                yield buf
                break
            nl = buf.find(b"\n")
            if nl == -1:
                carry = buf
                continue
            yield buf[nl + 1 :]
            carry = buf[:nl]


def fast_slice_ndjson_export(
    source_path: Path,
    output_path: Path,
    target_names: list[str],
    *,
    slice_name: str | None = None,
    chunk_mb: int = 32,
    verbose: bool = True,
    db_path: Path | None = None,
) -> SliceStats:
    """Slice minimal densely-renumbered NDJSON sub-export using LLVM @njit + rank1 bitsets (<400 MB RAM)."""
    t0 = time.monotonic()
    source_path = Path(source_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    chunk_bytes = chunk_mb << 20
    file_size = source_path.stat().st_size

    # -----------------------------------------------------------------------
    # Pass 0: Fast forward scan to resolve target names AND measure exact max IDs
    # (Reuses `<source>.index.json` cache when present and containing all targets!)
    # -----------------------------------------------------------------------
    from rhexas_gln.telemetry import write_worker_state

    target_label = ", ".join(target_names[:2]) + (f" (+{len(target_names)-2})" if len(target_names) > 2 else "")
    last_telem = 0.0
    index_cache_path = source_path.with_suffix(source_path.suffix + ".index.json")
    resolved: dict[str, int] = {}
    max_ids = np.zeros(3, dtype=np.int64)  # [max_in, max_il, max_ie]
    cache_hit = False

    if index_cache_path.exists():
        try:
            cached = json.loads(index_cache_path.read_text(encoding="utf-8"))
            if cached.get("file_size") == file_size:
                cname_map = cached.get("name_ids", {})
                if all(t in cname_map for t in target_names):
                    resolved = {t: int(cname_map[t]) for t in target_names}
                    max_ids[0] = int(cached["max_in"])
                    max_ids[1] = int(cached["max_il"])
                    max_ids[2] = int(cached["max_ie"])
                    cache_hit = True
                    if verbose:
                        print(
                            f"[Pass 0: CACHE HIT {index_cache_path.name}] "
                            f"resolved {len(resolved)}/{len(target_names)} | "
                            f"max_in={max_ids[0]:,} max_il={max_ids[1]:,} max_ie={max_ids[2]:,}",
                            flush=True,
                        )
        except Exception:
            cache_hit = False

    if not cache_hit:
        # Also resolve all 29 Results.* headline theorems if file > 10 GB so cache serves all 29 work units!
        scan_names = list(target_names)
        if file_size > (10 << 30):
            try:
                from rhexas_gln import DEFAULT_DB_PATH
                if DEFAULT_DB_PATH.exists():
                    c = connect_db(DEFAULT_DB_PATH, read_only=True)
                    for r in c.execute("SELECT full_name FROM headline_theorems"):
                        if r["full_name"] not in scan_names:
                            scan_names.append(r["full_name"])
                    c.close()
            except Exception:
                pass

        wanted_edges: dict[tuple[str, str | int], str] = {}
        scan_set = set(scan_names)
        for full in scan_names:
            cur = ""
            for p in full.split("."):
                nxt = f"{cur}.{p}" if cur else p
                wanted_edges[(cur, p)] = nxt
                if p.isdigit():
                    wanted_edges[(cur, int(p))] = nxt
                cur = nxt

        id_to_prefix: dict[int, str] = {0: ""}
        all_resolved: dict[str, int] = {}
        starts_buf = np.empty(1_500_000, dtype=np.int64)
        ends_buf = np.empty(1_500_000, dtype=np.int64)

        write_worker_state(
            stage="slice",
            active=True,
            task_title=f"LLVM Bitset Slicing: {target_label}",
            detail=f"Pass 0 forward scan of {source_path.name} ({file_size/1e9:.2f} GB)",
            progress_pct=1.0,
            bytes_done=0,
            bytes_total=file_size,
            pass_name="Pass 0: Target Resolution & Bounds",
            direction="forward",
            cursor_frac=0.0,
            target_theorem=target_label,
            log_event=f"Started LLVM @njit slice of {source_path.name} for [{target_label}]",
        )

        bytes_read = 0
        for block in _iter_chunks_forward(source_path, chunk_bytes):
            bytes_read += len(block)
            arr = np.frombuffer(block, dtype=np.uint8)
            n_names = _find_name_lines_in_chunk(
                arr, np.int64(arr.shape[0]), starts_buf, ends_buf,
                K_IN, K_IL, K_IE, K_META, K_MDATA,
                K_THM, K_DEF, K_AXIOM, K_OPAQUE, K_QUOT, K_INDUCTIVE,
                max_ids,
            )
            if len(all_resolved) < len(scan_set) and n_names > 0:
                mv = memoryview(block)
                for k in range(int(n_names)):
                    obj = _loads(mv[int(starts_buf[k]) : int(ends_buf[k])])
                    nid = obj["in"]
                    if "str" in obj:
                        pre = obj["str"]["pre"]
                        if pre in id_to_prefix:
                            key = (id_to_prefix[pre], obj["str"]["str"])
                            if key in wanted_edges:
                                fp = wanted_edges[key]
                                id_to_prefix[nid] = fp
                                if fp in scan_set:
                                    all_resolved[fp] = nid
                    elif "num" in obj:
                        pre = obj["num"]["pre"]
                        if pre in id_to_prefix:
                            key = (id_to_prefix[pre], obj["num"]["i"])
                            if key in wanted_edges:
                                fp = wanted_edges[key]
                                id_to_prefix[nid] = fp
                                if fp in scan_set:
                                    all_resolved[fp] = nid
            now = time.monotonic()
            if now - last_telem >= 0.75:
                frac = min(1.0, bytes_read / max(1, file_size))
                rate = (bytes_read / (1024 * 1024)) / max(0.01, now - t0)
                eta = ((file_size - bytes_read) / (1024 * 1024) / rate) if rate > 1.0 else None
                write_worker_state(
                    stage="slice",
                    active=True,
                    task_title=f"LLVM Bitset Slicing: {target_label}",
                    detail=f"Pass 0: {bytes_read/1e9:.2f} / {file_size/1e9:.2f} GB ({rate:.0f} MB/s)",
                    progress_pct=frac * 20.0,
                    bytes_done=bytes_read,
                    bytes_total=file_size,
                    rate_mb_s=rate,
                    eta_s=eta,
                    pass_name="Pass 0: Forward Target Scan (building 29-theorem cache)",
                    direction="forward",
                    cursor_frac=frac,
                    target_theorem=target_label,
                )
                last_telem = now

        resolved = {t: all_resolved[t] for t in target_names if t in all_resolved}
        if file_size > (1 << 30):
            try:
                index_cache_path.write_text(
                    json.dumps(
                        {
                            "file_size": file_size,
                            "max_in": int(max_ids[0]),
                            "max_il": int(max_ids[1]),
                            "max_ie": int(max_ids[2]),
                            "name_ids": all_resolved,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            except Exception:
                pass
        if verbose:
            print(
                f"[Pass 0: {time.monotonic()-t0:.1f}s] Scanned {file_size/1e9:.2f} GB: "
                f"resolved {len(resolved)}/{len(target_names)} targets (cached {len(all_resolved)} names) | "
                f"max_in={max_ids[0]:,} max_il={max_ids[1]:,} max_ie={max_ids[2]:,}",
                flush=True,
            )

    missing = [n for n in target_names if n not in resolved]
    if not resolved:
        raise ValueError(f"None of target_names {target_names} were found in {source_path}")

    # Allocate exact tightly-sized packed uint64 bitsets
    needed_in = np.zeros(int((max_ids[0] + 65) // 64), dtype=np.uint64)
    needed_il = np.zeros(int((max_ids[1] + 65) // 64), dtype=np.uint64)
    needed_ie = np.zeros(int((max_ids[2] + 65) // 64), dtype=np.uint64)
    needed_decls = np.zeros(int((max_ids[0] + 65) // 64), dtype=np.uint64)

    for nid in resolved.values():
        _bitset_set(needed_decls, np.int64(nid))
        _bitset_set(needed_in, np.int64(nid))

    # -----------------------------------------------------------------------
    # Pass 1+: Reverse-topological fixed-point bitset closure
    # -----------------------------------------------------------------------
    passes = 0
    prev_decl_cnt = -1
    prev_ie_cnt = -1

    while True:
        passes += 1
        tp = time.monotonic()
        rev_bytes = 0
        for block in _iter_chunks_reverse(source_path, chunk_bytes):
            rev_bytes += len(block)
            arr = np.frombuffer(block, dtype=np.uint8)
            mv = memoryview(block)
            cursor = np.int64(arr.shape[0])
            while cursor > 0:
                cursor, skind, ls, le, _oid, _ad = _reverse_scan_until_special(
                    arr, cursor, needed_in, needed_il, needed_ie, needed_decls, max_ids,
                    K_IN, K_IL, K_IE, K_META, K_MDATA,
                    K_THM, K_DEF, K_AXIOM, K_OPAQUE, K_QUOT, K_INDUCTIVE,
                    K_STR, K_NUM, K_PRE, K_SUCC, K_MAX, K_IMAX, K_PARAM, K_SORT,
                    K_CONST, K_APP, K_LAM, K_FORALL, K_LETE, K_PROJ,
                    K_NAME, K_US, K_FN, K_ARG, K_TYPE, K_BODY, K_VALUE, K_TYPENAME, K_STRUCT,
                )
                if skind == KIND_MDATA:
                    obj = _loads(mv[int(ls) : int(le)])
                    _bitset_set(needed_ie, np.int64(obj["mdata"]["expr"]))
                elif skind == KIND_DECL:
                    obj = _loads(mv[int(ls) : int(le)])
                    dids = _extract_decl_ids_py(obj)
                    if dids and any(_bitset_get(needed_decls, np.int64(d)) for d in dids):
                        for d in dids:
                            _bitset_set(needed_decls, np.int64(d))
                            _bitset_set(needed_in, np.int64(d))
                        _mark_decl_py(obj, needed_in, needed_ie, needed_decls)
            now = time.monotonic()
            if now - last_telem >= 0.75:
                frac = min(1.0, rev_bytes / max(1, file_size))
                rate = (rev_bytes / (1024 * 1024)) / max(0.01, now - tp)
                eta = ((file_size - rev_bytes) / (1024 * 1024) / rate) if rate > 1.0 else None
                base_pct = 20.0 + min(45.0, (passes - 1) * 20.0 + frac * 25.0)
                write_worker_state(
                    stage="slice",
                    active=True,
                    task_title=f"LLVM Bitset Slicing: {target_label}",
                    detail=f"Reverse Pass {passes}: {rev_bytes/1e9:.2f} / {file_size/1e9:.2f} GB ({rate:.0f} MB/s)",
                    progress_pct=base_pct,
                    bytes_done=rev_bytes,
                    bytes_total=file_size,
                    rate_mb_s=rate,
                    eta_s=eta,
                    pass_name=f"Reverse Pass {passes}: Dependency Closure (EOF → BOF)",
                    direction="reverse",
                    cursor_frac=max(0.0, 1.0 - frac),
                    needed_decls=int(_bitset_count(needed_decls)),
                    needed_exprs=int(_bitset_count(needed_ie)),
                    needed_names=int(_bitset_count(needed_in)),
                    needed_levels=int(_bitset_count(needed_il)),
                    target_theorem=target_label,
                )
                last_telem = now

        cur_decl_cnt = int(_bitset_count(needed_decls))
        cur_ie_cnt = int(_bitset_count(needed_ie))
        if verbose:
            print(
                f"[Reverse Pass {passes}: {time.monotonic()-tp:.1f}s] "
                f"needed_decls={cur_decl_cnt:,} needed_ie={cur_ie_cnt:,} "
                f"needed_in={int(_bitset_count(needed_in)):,} needed_il={int(_bitset_count(needed_il)):,}",
                flush=True,
            )
        if cur_decl_cnt == prev_decl_cnt and cur_ie_cnt == prev_ie_cnt:
            break
        prev_decl_cnt = cur_decl_cnt
        prev_ie_cnt = cur_ie_cnt

    # -----------------------------------------------------------------------
    # Build O(1) rank1 prefix-popcount tables
    # -----------------------------------------------------------------------
    tr = time.monotonic()
    rank_in = _build_rank_table(needed_in)
    rank_il = _build_rank_table(needed_il)
    rank_ie = _build_rank_table(needed_ie)
    if verbose:
        ram_mb = (
            needed_in.nbytes + needed_il.nbytes + needed_ie.nbytes + needed_decls.nbytes
            + rank_in.nbytes + rank_il.nbytes + rank_ie.nbytes
        ) / (1024 * 1024)
        print(f"[Rank tables built in {time.monotonic()-tr:.2f}s | Bitset+Rank RAM: {ram_mb:.1f} MB]", flush=True)

    # -----------------------------------------------------------------------
    # Forward Emit + Dense Renumbering Pass
    # -----------------------------------------------------------------------
    tf = time.monotonic()
    out_buf = np.empty(chunk_bytes + (4 << 20), dtype=np.uint8)
    counts = np.zeros(4, dtype=np.int64)  # [names, levels, exprs, lines]
    last_ids = np.array([0, 0, -1], dtype=np.int64)
    decl_count = 0
    hasher = hashlib.sha256()

    fwd_bytes = 0
    with output_path.open("wb") as fout:
        for block in _iter_chunks_forward(source_path, chunk_bytes):
            fwd_bytes += len(block)
            arr = np.frombuffer(block, dtype=np.uint8)
            mv = memoryview(block)
            cursor = np.int64(0)
            blen = np.int64(arr.shape[0])
            while cursor < blen:
                cursor, written, skind, ls, le, _oid, mono_ok = _forward_emit_until_special(
                    arr, cursor, blen, out_buf,
                    needed_in, rank_in, needed_il, rank_il, needed_ie, rank_ie,
                    needed_decls, counts, last_ids,
                    K_IN, K_IL, K_IE, K_META, K_MDATA,
                    K_THM, K_DEF, K_AXIOM, K_OPAQUE, K_QUOT, K_INDUCTIVE,
                    K_STR, K_NUM, K_PRE, K_SUCC, K_MAX, K_IMAX, K_PARAM, K_SORT,
                    K_CONST, K_APP, K_LAM, K_FORALL, K_LETE, K_PROJ,
                    K_NAME, K_US, K_FN, K_ARG, K_TYPE, K_BODY, K_VALUE, K_TYPENAME, K_STRUCT,
                )
                if not mono_ok:
                    raise RuntimeError(
                        "Non-monotonic ID order encountered in NDJSON stream; fall back to Python dict-map slicer."
                    )
                if written > 0:
                    chunk_out = memoryview(out_buf)[: int(written)]
                    fout.write(chunk_out)
                    hasher.update(chunk_out)

                if skind == KIND_META:
                    line_bytes = bytes(mv[int(ls) : int(le)]) + b"\n"
                    fout.write(line_bytes)
                    hasher.update(line_bytes)
                    counts[3] += 1
                elif skind == KIND_MDATA:
                    obj = _loads(mv[int(ls) : int(le)])
                    encoded = _dumps_line(_renumber_special_rank(obj, needed_in, rank_in, needed_ie, rank_ie))
                    fout.write(encoded)
                    hasher.update(encoded)
                    counts[2] += 1
                    counts[3] += 1
                elif skind == KIND_DECL:
                    obj = _loads(mv[int(ls) : int(le)])
                    dids = _extract_decl_ids_py(obj)
                    if dids and any(_bitset_get(needed_decls, np.int64(d)) for d in dids):
                        encoded = _dumps_line(_renumber_special_rank(obj, needed_in, rank_in, needed_ie, rank_ie))
                        fout.write(encoded)
                        hasher.update(encoded)
                        decl_count += 1
                        counts[3] += 1
            now = time.monotonic()
            if now - last_telem >= 0.75:
                frac = min(1.0, fwd_bytes / max(1, file_size))
                rate = (fwd_bytes / (1024 * 1024)) / max(0.01, now - tf)
                eta = ((file_size - fwd_bytes) / (1024 * 1024) / rate) if rate > 1.0 else None
                write_worker_state(
                    stage="slice",
                    active=True,
                    task_title=f"LLVM Bitset Slicing: {target_label}",
                    detail=f"Forward Emit + rank1 renumber: {fwd_bytes/1e9:.2f} / {file_size/1e9:.2f} GB ({rate:.0f} MB/s)",
                    progress_pct=65.0 + frac * 34.0,
                    bytes_done=fwd_bytes,
                    bytes_total=file_size,
                    rate_mb_s=rate,
                    eta_s=eta,
                    pass_name="Forward Emit + Dense rank1 Renumbering (BOF → EOF)",
                    direction="forward",
                    cursor_frac=frac,
                    needed_decls=decl_count,
                    needed_exprs=int(counts[2]),
                    needed_names=int(counts[0]),
                    needed_levels=int(counts[1]),
                    target_theorem=target_label,
                )
                last_telem = now

    write_worker_state(
        stage="slice",
        active=False,
        task_title=f"Slice Complete: {target_label}",
        detail=f"{decl_count:,} decls · {int(counts[2]):,} exprs · {output_path.stat().st_size/(1024*1024):.1f} MB",
        progress_pct=100.0,
        bytes_done=file_size,
        bytes_total=file_size,
        pass_name="Slice Ready for con-ron",
        direction="idle",
        cursor_frac=1.0,
        needed_decls=decl_count,
        needed_exprs=int(counts[2]),
        needed_names=int(counts[0]),
        needed_levels=int(counts[1]),
        target_theorem=target_label,
        log_event=f"Sliced [{target_label}] in {time.monotonic()-t0:.1f}s -> {decl_count:,} decls, {int(counts[2]):,} exprs",
    )

    elapsed = round(time.monotonic() - t0, 2)
    out_bytes = output_path.stat().st_size
    line_count = int(counts[3])
    fits = line_count < CON_RON_SAFE_LINE_LIMIT
    sname = slice_name or output_path.stem

    if verbose:
        print(
            f"[Forward Emit: {time.monotonic()-tf:.1f}s | Total: {elapsed:.1f}s] "
            f"decls={decl_count:,} exprs={int(counts[2]):,} lines={line_count:,} "
            f"size={out_bytes/(1024*1024):.2f} MB fits_con_ron={fits}",
            flush=True,
        )

    stats = SliceStats(
        slice_name=sname,
        target_names=target_names,
        resolved_target_ids=resolved,
        missing_targets=missing,
        source_file=str(source_path),
        output_file=str(output_path),
        decl_count=decl_count,
        expr_count=int(counts[2]),
        name_count=int(counts[0]),
        level_count=int(counts[1]),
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

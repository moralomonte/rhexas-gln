"""SQLite WAL storage for the Mega Rhexas gln Spec Auditor & Verification Workbench."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from rhexas_gln import DEFAULT_DB_PATH

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sections (
    section_id INTEGER PRIMARY KEY,
    module_hint TEXT,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    auto_implicit INTEGER NOT NULL DEFAULT 0,
    open_namespaces TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS declarations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    namespace TEXT NOT NULL DEFAULT '',
    section_id INTEGER NOT NULL DEFAULT 0,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    in_comparator INTEGER NOT NULL DEFAULT 0,
    is_headline INTEGER NOT NULL DEFAULT 0,
    has_sorry INTEGER NOT NULL DEFAULT 0,
    auto_implicit INTEGER NOT NULL DEFAULT 0,
    signature TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    body_lines INTEGER NOT NULL DEFAULT 1,
    active_variables TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_decl_fullname ON declarations(full_name);
CREATE INDEX IF NOT EXISTS idx_decl_shortname ON declarations(short_name);
CREATE INDEX IF NOT EXISTS idx_decl_kind ON declarations(kind);
CREATE INDEX IF NOT EXISTS idx_decl_line ON declarations(line_start);
CREATE INDEX IF NOT EXISTS idx_decl_headline ON declarations(is_headline);

CREATE TABLE IF NOT EXISTS dependencies (
    src_id INTEGER NOT NULL,
    dst_id INTEGER NOT NULL,
    PRIMARY KEY (src_id, dst_id),
    FOREIGN KEY (src_id) REFERENCES declarations(id) ON DELETE CASCADE,
    FOREIGN KEY (dst_id) REFERENCES declarations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_dep_dst ON dependencies(dst_id);

CREATE TABLE IF NOT EXISTS headline_theorems (
    full_name TEXT PRIMARY KEY,
    decl_id INTEGER NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    clause_count INTEGER NOT NULL DEFAULT 0,
    clauses_json TEXT NOT NULL DEFAULT '[]',
    direct_deps_count INTEGER NOT NULL DEFAULT 0,
    transitive_deps_count INTEGER NOT NULL DEFAULT 0,
    custom_defs_count INTEGER NOT NULL DEFAULT 0,
    custom_structures_count INTEGER NOT NULL DEFAULT 0,
    comparator_deps_count INTEGER NOT NULL DEFAULT 0,
    mathlib_hooks_json TEXT NOT NULL DEFAULT '[]',
    findings_high INTEGER NOT NULL DEFAULT 0,
    findings_medium INTEGER NOT NULL DEFAULT 0,
    findings_info INTEGER NOT NULL DEFAULT 0,
    audit_status TEXT NOT NULL DEFAULT 'needs_review',
    FOREIGN KEY (decl_id) REFERENCES declarations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS spec_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    category TEXT NOT NULL,
    decl_id INTEGER,
    decl_full_name TEXT NOT NULL,
    line_no INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    affected_headlines_json TEXT NOT NULL DEFAULT '[]',
    triage_status TEXT NOT NULL DEFAULT 'open',
    triage_note TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (decl_id) REFERENCES declarations(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_findings_rule ON spec_findings(rule_id);
CREATE INDEX IF NOT EXISTS idx_findings_sev ON spec_findings(severity);
CREATE INDEX IF NOT EXISTS idx_findings_decl ON spec_findings(decl_full_name);

CREATE TABLE IF NOT EXISTS bridge_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    lean_file TEXT NOT NULL,
    lean_theorem TEXT NOT NULL,
    target_headline TEXT NOT NULL,
    check_kind TEXT NOT NULL,
    status TEXT NOT NULL,
    axioms_json TEXT NOT NULL DEFAULT '[]',
    lean_version TEXT NOT NULL DEFAULT '',
    elapsed_s REAL NOT NULL DEFAULT 0.0,
    verified_at TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    code_snippet TEXT NOT NULL DEFAULT '',
    stdout_log TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ndjson_slices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slice_name TEXT UNIQUE NOT NULL,
    target_names_json TEXT NOT NULL DEFAULT '[]',
    source_file TEXT NOT NULL DEFAULT '',
    output_file TEXT NOT NULL DEFAULT '',
    decl_count INTEGER NOT NULL DEFAULT 0,
    expr_count INTEGER NOT NULL DEFAULT 0,
    name_count INTEGER NOT NULL DEFAULT 0,
    level_count INTEGER NOT NULL DEFAULT 0,
    line_count INTEGER NOT NULL DEFAULT 0,
    uncompressed_bytes INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    fits_con_ron INTEGER NOT NULL DEFAULT 1,
    con_ron_status TEXT NOT NULL DEFAULT 'pending',
    con_leche_status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL DEFAULT ''
);
"""


def connect_db(db_path: Path = DEFAULT_DB_PATH, *, read_only: bool = False) -> sqlite3.Connection:
    """Open SQLite WAL connection (read-only URI mode when requested)."""
    db_path = Path(db_path)
    if read_only:
        uri = f"file:{db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.executescript(SCHEMA_SQL)
    conn.row_factory = sqlite3.Row
    return conn


def set_meta(conn: sqlite3.Connection, key: str, value: Any) -> None:
    val_str = value if isinstance(value, str) else json.dumps(value)
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, val_str),
    )


def get_meta(conn: sqlite3.Connection) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for row in conn.execute("SELECT key, value FROM meta"):
        raw = row["value"]
        try:
            out[row["key"]] = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            out[row["key"]] = raw
    return out


def clear_audit_tables(conn: sqlite3.Connection) -> None:
    """Reset parsed index & automated findings while preserving verified bridge_checks & ndjson_slices."""
    conn.executescript(
        """
        DELETE FROM dependencies;
        DELETE FROM spec_findings;
        DELETE FROM headline_theorems;
        DELETE FROM declarations;
        DELETE FROM sections;
        """
    )
    conn.commit()

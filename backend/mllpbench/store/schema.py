"""建表语句。"""

from __future__ import annotations

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS operators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    login TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'operator'
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    operator_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (operator_id) REFERENCES operators(id)
);

CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    ward TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    control_id TEXT NOT NULL,
    message_type TEXT NOT NULL,
    payload_text TEXT NOT NULL,
    route_profile TEXT NOT NULL,
    status TEXT NOT NULL,
    issues_json TEXT NOT NULL DEFAULT '[]',
    byte_size INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    signoff TEXT NOT NULL DEFAULT 'unsigned',
    signoff_code TEXT NOT NULL DEFAULT '',
    signoff_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_messages_control ON messages(control_id);
CREATE INDEX IF NOT EXISTS idx_messages_status ON messages(status);

CREATE TABLE IF NOT EXISTS reject_corridor (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    control_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'route_or_validate',
    audit_json TEXT NOT NULL DEFAULT '{}'
);


CREATE TABLE IF NOT EXISTS archive_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    control_id TEXT NOT NULL,
    message_type TEXT NOT NULL,
    payload_text TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    archived_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queue_stats (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    depth INTEGER NOT NULL DEFAULT 0,
    soft_limit INTEGER NOT NULL DEFAULT 500,
    hard_limit INTEGER NOT NULL DEFAULT 800
);
"""

# 老库补列（CREATE TABLE IF NOT EXISTS 不会给已存在表加列）。
# 每项为 (table, column, DDL 类型与默认值)。
MIGRATION_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("messages", "signoff", "TEXT NOT NULL DEFAULT 'unsigned'"),
    ("messages", "signoff_code", "TEXT NOT NULL DEFAULT ''"),
    ("messages", "signoff_at", "TEXT NOT NULL DEFAULT ''"),
    ("reject_corridor", "kind", "TEXT NOT NULL DEFAULT 'route_or_validate'"),
    ("reject_corridor", "audit_json", "TEXT NOT NULL DEFAULT '{}'"),
)


def migrate_columns(store) -> None:
    """对既有 SQLite 库做幂等补列与补索引。"""
    for table, column, decl in MIGRATION_COLUMNS:
        rows = store.fetchall(f"PRAGMA table_info({table})")
        existing = {str(row["name"]) for row in rows}
        if column not in existing:
            store.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    # 同一控制号的核心 NACK 只留一条拒收审计；并发两路 NACK 不会双记。
    # 必须放在补列之后，老库才有 kind 列可建部分索引。
    store.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_reject_core_nack "
        "ON reject_corridor(control_id) "
        "WHERE kind = 'core_nack' AND control_id <> ''"
    )
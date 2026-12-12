"""仓储层。"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from mllpbench.store.sqlite_store import SqliteStore


class OperatorRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def by_login(self, login: str) -> dict | None:
        return self.store.fetchone("SELECT * FROM operators WHERE login = ?", (login,))


class SessionRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def save(self, token: str, operator_id: int, expires_at: str) -> None:
        self.store.execute(
            "INSERT INTO sessions(token, operator_id, expires_at) VALUES (?,?,?)",
            (token, operator_id, expires_at),
        )

    def get(self, token: str) -> dict | None:
        return self.store.fetchone("SELECT * FROM sessions WHERE token = ?", (token,))

    def delete(self, token: str) -> None:
        self.store.execute("DELETE FROM sessions WHERE token = ?", (token,))


class PatientRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def all_ids(self) -> set[str]:
        rows = self.store.fetchall("SELECT patient_id FROM patients")
        return {str(r["patient_id"]) for r in rows}

    def list(self, limit: int = 100) -> list[dict]:
        return self.store.fetchall("SELECT * FROM patients ORDER BY id LIMIT ?", (limit,))


class MessageRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def insert(self, row: dict) -> int:
        cur = self.store.execute(
            """
            INSERT INTO messages (
                control_id, message_type, payload_text, route_profile,
                status, issues_json, byte_size, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                row["control_id"],
                row["message_type"],
                row["payload_text"],
                row["route_profile"],
                row["status"],
                row.get("issues_json", "[]"),
                row.get("byte_size", 0),
                row["created_at"],
                row["updated_at"],
            ),
        )
        return int(cur.lastrowid)

    def update_status(self, message_id: int, status: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.store.execute(
            "UPDATE messages SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, message_id),
        )

    def apply_signoff(
        self,
        message_id: int,
        *,
        signoff: str,
        code: str,
        status: str,
        issues_json: str | None = None,
    ) -> None:
        """原子写入签收灯与状态，避免灯与册分两次提交而漂移。"""
        now = datetime.now(timezone.utc).isoformat()
        if issues_json is None:
            self.store.execute(
                "UPDATE messages SET signoff = ?, signoff_code = ?, signoff_at = ?, "
                "status = ?, updated_at = ? WHERE id = ?",
                (signoff, code, now, status, now, message_id),
            )
        else:
            self.store.execute(
                "UPDATE messages SET signoff = ?, signoff_code = ?, signoff_at = ?, "
                "status = ?, issues_json = ?, updated_at = ? WHERE id = ?",
                (signoff, code, now, status, issues_json, now, message_id),
            )

    def confirm_signoff_if_unsigned(
        self,
        message_id: int,
        *,
        code: str,
        require_landed: bool = True,
    ) -> bool:
        """仅当父消息尚未签收且已落地时点亮绿灯；NACK 已熄灭的灯不得再点亮。"""
        now = datetime.now(timezone.utc).isoformat()
        guard = " AND status = 'landed'" if require_landed else ""
        cur = self.store.execute(
            "UPDATE messages SET signoff = 'signed', signoff_code = ?, "
            "signoff_at = ?, updated_at = ? "
            "WHERE id = ? AND signoff = 'unsigned'" + guard,
            (code, now, now, message_id),
        )
        return cur.rowcount > 0

    def seal_nack_if_unsigned(
        self,
        message_id: int,
        *,
        code: str = "",
        issues_json: str | None = None,
    ) -> bool:
        """NACK 硬拒：仅当灯尚未熄灭时熄灭并回落为拒签。

        并发两路 NACK 时只有一路能完成状态迁移，另一路为 no-op，
        由此保证签收灯只熄灭一次、状态机不被拉回可签收。
        """
        now = datetime.now(timezone.utc).isoformat()
        if issues_json is None:
            cur = self.store.execute(
                "UPDATE messages SET signoff = 'nacked', status = 'nacked', "
                "signoff_code = ?, signoff_at = ?, updated_at = ? "
                "WHERE id = ? AND signoff = 'unsigned'",
                (code, now, now, message_id),
            )
        else:
            cur = self.store.execute(
                "UPDATE messages SET signoff = 'nacked', status = 'nacked', "
                "signoff_code = ?, signoff_at = ?, issues_json = ?, updated_at = ? "
                "WHERE id = ? AND signoff = 'unsigned'",
                (code, now, issues_json, now, message_id),
            )
        return cur.rowcount > 0

    def count_landing_rows(self) -> int:
        row = self.store.fetchone("SELECT COUNT(*) AS c FROM messages")
        return int(row["c"]) if row else 0

    def list_by_status(self, status: str, limit: int = 50) -> list[dict]:
        return self.store.fetchall(
            "SELECT * FROM messages WHERE status = ? ORDER BY id DESC LIMIT ?",
            (status, limit),
        )

    def by_control_id(self, control_id: str) -> dict | None:
        return self.store.fetchone(
            "SELECT * FROM messages WHERE control_id = ? ORDER BY id DESC LIMIT 1",
            (control_id,),
        )

    def count_in_transit(self) -> int:
        row = self.store.fetchone(
            "SELECT COUNT(*) AS c FROM messages WHERE status = 'in_transit'"
        )
        return int(row["c"]) if row else 0


class QueueStatsRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def snapshot(self) -> dict:
        row = self.store.fetchone("SELECT * FROM queue_stats WHERE id = 1")
        if row is None:
            return {"depth": 0, "soft_limit": 500, "hard_limit": 800}
        return dict(row)

    def bump_depth(self, depth: int) -> None:
        self.store.execute(
            "INSERT INTO queue_stats(id, depth, soft_limit, hard_limit) VALUES (1,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET depth = excluded.depth",
            (depth, 500, 800),
        )


class RejectRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def add(self, control_id: str, reason: str, detail: str = "") -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.store.execute(
            "INSERT INTO reject_corridor(control_id, reason, detail, created_at) VALUES (?,?,?,?)",
            (control_id, reason, detail, now),
        )
        return int(cur.lastrowid)

    def add_nack_audit(
        self,
        control_id: str,
        *,
        reason: str,
        detail: str,
        audit: dict,
    ) -> bool:
        """写入核心 NACK 拒收审计；同控制号重复 NACK 幂等，返回是否新插入。"""
        now = datetime.now(timezone.utc).isoformat()
        cur = self.store.execute(
            "INSERT OR IGNORE INTO reject_corridor"
            "(control_id, reason, detail, created_at, kind, audit_json) "
            "VALUES (?,?,?,?,?,?)",
            (
                control_id,
                reason,
                detail,
                now,
                "core_nack",
                json.dumps(audit, ensure_ascii=False),
            ),
        )
        return cur.rowcount > 0

    def recent(self, limit: int = 40) -> list[dict]:
        return self.store.fetchall(
            "SELECT * FROM reject_corridor ORDER BY id DESC LIMIT ?",
            (limit,),
        )


def dumps_issues(issues: list[str]) -> str:
    return json.dumps(issues, ensure_ascii=False)
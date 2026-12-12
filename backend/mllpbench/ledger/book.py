"""消息落地册写入。"""

from __future__ import annotations

from datetime import datetime, timezone

from mllpbench.ledger.status_codes import (
    BATCH_PENDING,
    IN_TRANSIT,
    LANDED,
    NACKED,
    REJECTED,
    SIGNOFF_NACKED,
    SIGNOFF_SIGNED,
    SIGNOFF_UNSIGNED,
)
from mllpbench.store.repos import MessageRepo
from mllpbench.store.sqlite_store import SqliteStore


class LandingBook:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store
        self.messages = MessageRepo(store)

    def record_inbound(
        self,
        *,
        control_id: str,
        message_type: str,
        payload_text: str,
        route_profile: str,
        status: str = IN_TRANSIT,
        issues_json: str = "[]",
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        return self.messages.insert(
            {
                "control_id": control_id,
                "message_type": message_type,
                "payload_text": payload_text,
                "route_profile": route_profile,
                "status": status,
                "issues_json": issues_json,
                "byte_size": len(payload_text.encode("utf-8")),
                "created_at": now,
                "updated_at": now,
            }
        )

    def promote_landed(self, message_id: int) -> None:
        self.messages.update_status(message_id, LANDED)

    def move_reject(self, message_id: int) -> None:
        self.messages.update_status(message_id, REJECTED)

    def mark_batch_pending(self, message_id: int) -> None:
        self.messages.update_status(message_id, BATCH_PENDING)

    def confirm_signoff(self, message_id: int, *, code: str) -> bool:
        """核心肯定码 AA/CA：只点亮未签收且已落地的灯。"""
        return self.messages.confirm_signoff_if_unsigned(message_id, code=code)

    def seal_nack(self, message_id: int, *, code: str, issues_json: str | None = None) -> bool:
        """核心否定码：立即熄灭签收灯并回落为拒签，不产生任何落地册净增。"""
        sealed = self.messages.seal_nack_if_unsigned(message_id, code=code, issues_json=issues_json)
        if not sealed:
            # 已是拒签，避免状态被并发回写成可签收；重复 NACK 不改变终态。
            self.messages.apply_signoff(
                message_id,
                signoff=SIGNOFF_NACKED,
                code=code,
                status=NACKED,
                issues_json=issues_json,
            )
        return sealed

    def list_in_transit(self, limit: int = 50) -> list[dict]:
        return self.messages.list_by_status(IN_TRANSIT, limit=limit)

    def by_control(self, control_id: str) -> dict | None:
        return self.messages.by_control_id(control_id)
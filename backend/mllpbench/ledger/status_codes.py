"""落册状态码。"""

from __future__ import annotations

IN_TRANSIT = "in_transit"
LANDED = "landed"
REJECTED = "rejected"
ARCHIVED = "archived"
ACKED = "acked"
NACKED = "nacked"
BATCH_PENDING = "batch_pending"

STATUS_LABELS = {
    IN_TRANSIT: "在途",
    LANDED: "已落地",
    REJECTED: "拒收廊",
    ARCHIVED: "已归档",
    ACKED: "已签收",
    NACKED: "拒签",
    BATCH_PENDING: "批暂存",
}

# 签收灯三态：只有 signed 才允许显示可签收绿灯。
SIGNOFF_UNSIGNED = "unsigned"
SIGNOFF_SIGNED = "signed"
SIGNOFF_NACKED = "nacked"

SIGNOFF_LABELS = {
    SIGNOFF_UNSIGNED: "未签收",
    SIGNOFF_SIGNED: "已签收",
    SIGNOFF_NACKED: "核心拒签",
}

SIGNOFF_GREEN = "green"
SIGNOFF_RED = "red"
SIGNOFF_GREY = "grey"
"""切口 11 · 段型 ACK · nack_green。"""
from __future__ import annotations

CUT_ID = 11
SEG_TYPE = "ACK"
SLUG = "nack_green"
TITLE = "NACK 却显示可签收"
SYMPTOM = "AE 仍绿灯"
H3_AXIS = "红灯拒 vs 黄灯廊"

# 甲路径（hard_reject）：核心否定码当场硬拒、熄灯、零增册、只记审计。
POLICY = "hard_reject"


def wired() -> bool:
    return True


def fault_card() -> dict:
    return {
        "cut_id": CUT_ID,
        "seg_type": SEG_TYPE,
        "slug": SLUG,
        "title": TITLE,
        "symptom": SYMPTOM,
        "h3_axis": H3_AXIS,
        "wired": wired(),
        "policy": POLICY,
    }

"""接收管线：MLLP 解帧 → HL7 扫描 → 路由 → 落册 / 签收判定。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from mllpbench.ack.judge import (
    VERDICT_MALFORMED,
    VERDICT_NEGATIVE,
    VERDICT_POSITIVE,
    judge_ack,
)
from mllpbench.framing.mllp_codec import MllpFrameError, unwrap_lenient, wrap_hl7_body
from mllpbench.framing.stream_scanner import scan_stream
from mllpbench.hl7.scanner import Hl7ScanError, scan_message
from mllpbench.hl7.validators import (
    validate_ack_code,
    validate_obr_chain,
    validate_pid_registered,
    validate_structure,
    validate_version,
)
from mllpbench.ledger.book import LandingBook
from mllpbench.ledger.status_codes import IN_TRANSIT, LANDED, NACKED, REJECTED
from mllpbench.router.engine import RouterEngine
from mllpbench.settings import QUEUE_HARD_LIMIT, QUEUE_SOFT_LIMIT
from mllpbench.store.repos import PatientRepo, QueueStatsRepo, RejectRepo, dumps_issues

# 甲路径：核心 NACK 硬拒，落账行数零增，只记否定应答拒收审计。
NACK_POLICY_HARD_REJECT = "hard_reject"


@dataclass
class IngestReport:
    frames: int = 0
    message_id: int | None = None
    control_id: str = ""
    status: str = ""
    issues: list[str] = field(default_factory=list)
    route_profile: str = ""
    next_hop: str = ""
    ack_verdict: str = ""
    ack_code: str = ""
    signoff: str = ""
    ledger_rows_added: int = 0


class IngestPipeline:
    def __init__(self, store) -> None:
        self.store = store
        self.book = LandingBook(store)
        self.patients = PatientRepo(store)
        self.rejects = RejectRepo(store)
        self.queue = QueueStatsRepo(store)
        self.router = RouterEngine()

    def ingest_bytes(self, blob: bytes, *, source_facility: str = "LAB") -> list[IngestReport]:
        scan = scan_stream(blob)
        reports: list[IngestReport] = []
        for frame in scan.frames:
            reports.append(self.ingest_text(frame.text(), source_facility=source_facility))
        if scan.issues and not reports:
            rep = IngestReport(issues=scan.issues)
            reports.append(rep)
        return reports

    def ingest_text(self, text: str, *, source_facility: str = "LAB") -> IngestReport:
        report = IngestReport()
        try:
            msg = scan_message(text)
        except Hl7ScanError as err:
            report.issues.append(str(err))
            self.rejects.add("", "hl7_scan", str(err))
            report.status = REJECTED
            return report

        # 判定面：ACK/NACK 绝不进入落地册，只作用于父消息签收灯与拒收廊。
        judgment = judge_ack(msg)
        if judgment.is_ack:
            return self._handle_core_ack(judgment, text)

        control_id = msg.control_id()
        report.control_id = control_id
        report.issues.extend(msg.issues)
        report.issues.extend(validate_structure(msg))
        report.issues.extend(validate_version(msg))
        report.issues.extend(validate_pid_registered(msg, self.patients.all_ids()))
        report.issues.extend(validate_obr_chain(msg))
        decision = self.router.decide(msg, source_facility=source_facility)
        report.route_profile = decision.profile_code
        report.next_hop = decision.next_hop
        report.issues.extend(decision.issues)
        depth = self.book.messages.count_in_transit()
        self.queue.bump_depth(depth + 1)
        if depth >= QUEUE_SOFT_LIMIT:
            report.issues.append("quota_soft")
        if depth >= QUEUE_HARD_LIMIT:
            report.issues.append("quota_hard")
        status = IN_TRANSIT if decision.accepted else REJECTED
        if decision.accepted and not report.issues:
            status = LANDED
        message_id = self.book.record_inbound(
            control_id=control_id or f"anon-{len(text)}",
            message_type=msg.message_type(),
            payload_text=text,
            route_profile=decision.profile_code,
            status=status,
            issues_json=dumps_issues(report.issues),
        )
        report.message_id = message_id
        report.status = status
        report.signoff = "unsigned"
        report.ledger_rows_added = 1
        if status == REJECTED:
            self.rejects.add(control_id, "route_or_validate", json.dumps(report.issues, ensure_ascii=False))
        return report

    def _handle_core_ack(self, judgment, raw_text: str) -> IngestReport:
        report = IngestReport(
            control_id=judgment.control_id,
            ack_verdict=judgment.verdict,
            ack_code=judgment.ack_code,
            ledger_rows_added=0,
        )
        report.issues.extend(judgment.issues)
        parent = self.book.by_control(judgment.control_id)
        if parent is None:
            # 孤立 ACK/NACK：不得升正式册，也不得凭空亮/熄别人的灯。
            report.issues.append("ack_without_msg")
            report.status = REJECTED
            report.signoff = "unknowable"
            self.rejects.add(
                judgment.control_id,
                "ack_without_msg",
                json.dumps(report.issues, ensure_ascii=False),
            )
            return report

        parent_id = int(parent["id"])
        parent_status = str(parent["status"])

        if judgment.verdict == VERDICT_NEGATIVE:
            self.book.seal_nack(
                parent_id,
                code=judgment.ack_code,
                issues_json=dumps_issues(["core_nack:" + judgment.ack_code] + judgment.issues),
            )
            audit = {
                "policy": NACK_POLICY_HARD_REJECT,
                "ack_code": judgment.ack_code,
                "ack_status_text": judgment.text,
                "rejected_control_id": judgment.control_id,
                "rejected_message_id": parent_id,
                "rejected_message_type": parent.get("message_type", ""),
                "raw_ack_text": raw_text,
            }
            self.rejects.add_nack_audit(
                judgment.control_id,
                reason=f"core_nack:{judgment.ack_code}",
                detail=judgment.text or f"HIS 核心否定应答 {judgment.ack_code}",
                audit=audit,
            )
            report.status = NACKED
            report.signoff = "nacked"
            report.message_id = parent_id
            return report

        if judgment.verdict == VERDICT_POSITIVE:
            if parent_status == LANDED:
                lit = self.book.confirm_signoff(parent_id, code=judgment.ack_code)
                report.status = parent_status
                report.signoff = "signed" if lit else str(parent.get("signoff") or "unsigned")
                if not lit:
                    report.issues.append("ack_signoff_already_settled")
            else:
                # 父消息未落地（在途/拒收），肯定码也不能点亮签收灯。
                report.issues.append(f"ack_parent_not_landed:{parent_status}")
                report.status = parent_status
                report.signoff = str(parent.get("signoff") or "unsigned")
            report.message_id = parent_id
            return report

        # malformed（缺 MSA / 未知码 / 空码）：保守处理，永不点亮绿灯。
        report.issues.append("ack_malformed")
        report.status = parent_status
        report.signoff = str(parent.get("signoff") or "unsigned")
        self.rejects.add(
            judgment.control_id,
            "ack_malformed",
            json.dumps(report.issues, ensure_ascii=False),
        )
        report.message_id = parent_id
        return report

    def ingest_ack_only(self, text: str) -> IngestReport:
        report = IngestReport()
        try:
            msg = scan_message(text)
        except Hl7ScanError as err:
            report.issues.append(str(err))
            return report
        msa = msg.segment("MSA")
        if msa is None:
            report.issues.append("ack_without_msa")
        else:
            code = msa.fields[1] if len(msa.fields) > 1 else ""
            report.issues.extend(validate_ack_code(code))
        control_id = msg.control_id()
        report.control_id = control_id
        parent = self.book.by_control(control_id)
        if parent is None:
            report.issues.append("ack_without_msg")
        return report

    def wrap_preview(self, text: str) -> dict:
        try:
            raw = wrap_hl7_body(text)
        except MllpFrameError as err:
            return {"ok": False, "error": str(err)}
        frame, rest, warnings = unwrap_lenient(raw)
        return {
            "ok": True,
            "byte_length": len(raw),
            "warnings": warnings,
            "rest_length": len(rest),
            "frame_bytes": len(frame.payload) if frame else 0,
        }
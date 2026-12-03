"""陶瓷试烧窑位增量索引主业务编排管道：串联 7 个独立子包并维护四维版本同步。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from kilnslot.db_store import CeramicWalLedger
from kilnslot.glaze_terms.service import KilnBayLexiconService
from kilnslot.kiln_editions.service import KilnBayCatalogConflictError, KilnBayCatalogService
from kilnslot.firing_guard.service import KilnBayRestrictionService
from kilnslot.slot_locator.service import KilnBayRecallService
from kilnslot.thermo_readings.service import KilnBayTelemetryService
from kilnslot.batch_arranger.service import KilnBayRankerService
from kilnslot.kiln_journal.service import KilnBayAuditService, KilnBayStaleReceiptError


class KilnSchedulePipeline:
    """负责陶瓷试烧窑位增量索引的在线检索、暂存发布、回滚、禁售更新与回执核验。"""

    def __init__(self, store: CeramicWalLedger) -> None:
        self.kln_store = store
        self.kln_lock = threading.RLock()
        conn = store.connection
        self.kln_lexicon = KilnBayLexiconService(conn)
        self.kln_catalog = KilnBayCatalogService(conn)
        self.kln_restriction = KilnBayRestrictionService(conn)
        self.kln_recall = KilnBayRecallService()
        self.kln_telemetry = KilnBayTelemetryService(conn)
        self.kln_ranker = KilnBayRankerService(conn)
        self.kln_audit = KilnBayAuditService(conn)

    def read_kln_status(self) -> Dict[str, Any]:
        """汇总数据库模式、表记录数、四维世代与熔断状态。"""
        with self.kln_lock:
            editions = self.kln_audit.read_kln_editions()
            return {
                "service": "kilnslot",
                "title": "陶瓷试烧窑位增量索引",
                "mode": "staging",
                "db_path": str(self.kln_store.kln_db_path),
                "journal_mode": self.kln_store.read_kln_journal_mode(),
                "editions": editions.serialize_kln_editions(),
                "active_schema": self.kln_telemetry.active_kln_schema(),
                "breaker_tripped": self.kln_ranker.is_kln_breaker_tripped(),
                "counts": self.kln_store.fetch_kln_counts(),
            }

    def execute_kln_query(
        self,
        query_text: str,
        at: str = "2026-12-02T10:00:00Z",
        zone: str = "",
        limit: int = 5,
        user_id: Optional[str] = None,
        subject_id: str = "",
        layer: str = "",
        history: Optional[Sequence[str]] = None,
        export_receipt_path: Optional[Path] = None,
        urgent: bool = False,
    ) -> Dict[str, Any]:
        """执行从词典解析、禁售过滤、双路召回、双时点遥测到重排与回执签发的完整链路。"""
        with self.kln_lock:
            parsed = self.kln_lexicon.parse_kln_request(
                query_text,
                at,
                history,
            )
            items = self.kln_catalog.list_kln_items()
            cat_gen = self.kln_catalog.current_kln_cat_gen()
            visibility = self.kln_restriction.evaluate_kln_items(
                items,
                at,
                user_id,
            )
            recall_res = self.kln_recall.retrieve_kln_candidates(
                parsed,
                items,
                visibility,
                zone,
                kln_urgent=urgent,
            )
            bundle = self.kln_telemetry.resolve_kln_bundle(items, at)
            plan = self.kln_ranker.rank_kln_candidates(
                recall_res,
                items,
                bundle,
                limit,
                subject_id,
                layer,
                at,
            )
            slip = self.kln_audit.issue_kln_receipt(
                parsed,
                visibility,
                plan,
                cat_gen,
                bundle.kln_tel_gen,
                at,
                export_receipt_path,
            )
            plan_data = plan.serialize_kln_plan()
            return {
                "service": "kilnslot",
                "evaluated_at": at,
                "urgent": bool(urgent),
                "outcome_code": plan_data["outcome_code"],
                "available_kilns": plan_data["available_kilns"],
                "quota_allocation": plan_data["quota_allocation"],
                "experiment_arm": plan_data["experiment_arm"],
                "breaker_tripped": plan_data["breaker_tripped"],
                "breaker_reason": plan_data["breaker_reason"],
                "grounded_answer": plan_data["grounded_answer"],
                "query_analysis": parsed.serialize_kln_query(),
                "visibility": visibility.serialize_kln_visibility(),
                "recall": recall_res.serialize_kln_recall(),
                "telemetry": bundle.serialize_kln_bundle(),
                "receipt": slip.serialize_kln_receipt(),
            }

    def upsert_kln_lexicon_rule(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.kln_lock:
            return self.kln_lexicon.upsert_kln_rule(payload, at)

    def list_kln_lexicon_rules(self) -> List[Dict[str, Any]]:
        with self.kln_lock:
            return [r.serialize_kln_rule() for r in self.kln_lexicon.list_kln_rules()]

    def stage_kln_catalog_batch(
        self,
        batch_id: str,
        rows: Sequence[Dict[str, Any]],
        at: str,
    ) -> Dict[str, Any]:
        with self.kln_lock:
            summary = self.kln_catalog.stage_kln_batch(batch_id, rows, at)
            return summary.serialize_kln_stage()

    def publish_kln_catalog_batch(
        self,
        batch_id: str,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.kln_lock:
            edition = self.kln_catalog.publish_kln_batch(batch_id, expected_generation, at)
            return edition.serialize_kln_edition()

    def restore_kln_catalog_generation(
        self,
        target_generation: int,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.kln_lock:
            edition = self.kln_catalog.restore_kln_generation(target_generation, expected_generation, at)
            return edition.serialize_kln_edition()

    def list_kln_catalog_items(self) -> List[Dict[str, Any]]:
        with self.kln_lock:
            return [it.serialize_kln_item() for it in self.kln_catalog.list_kln_items()]

    def set_kln_restriction(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.kln_lock:
            return self.kln_restriction.set_kln_restriction(payload, at)

    def upsert_kln_grant(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.kln_lock:
            return self.kln_restriction.upsert_kln_grant(payload, at)

    def ingest_kln_telemetry(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.kln_lock:
            return self.kln_telemetry.ingest_kln_point(payload, at)

    def trip_kln_breaker(self, reason: str, at: str) -> Dict[str, Any]:
        with self.kln_lock:
            return self.kln_ranker.trip_kln_breaker(reason, at)

    def reset_kln_breaker(self, at: str) -> Dict[str, Any]:
        with self.kln_lock:
            return self.kln_ranker.reset_kln_breaker(at)

    def verify_kln_receipt(self, receipt_id: str) -> Dict[str, Any]:
        with self.kln_lock:
            chk = self.kln_audit.verify_kln_receipt(receipt_id)
            return chk.serialize_kln_check()

    def submit_kln_feedback(self, receipt_id: str, note: str, at: str) -> Dict[str, Any]:
        with self.kln_lock:
            return self.kln_audit.submit_kln_feedback(receipt_id, note, at)


KilnBayPipelineConflictError = KilnBayCatalogConflictError
KilnBayPipelineStaleReceiptError = KilnBayStaleReceiptError

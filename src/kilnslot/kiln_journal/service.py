import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

from kilnslot.glaze_terms.contracts import KilnBayParsedQuery
from kilnslot.firing_guard.contracts import KilnBayVisibilitySnapshot
from kilnslot.batch_arranger.contracts import KilnBayRankingPlan
from kilnslot.kiln_journal.contracts import KilnBayEditionVector, KilnBayReceiptCheck, FiringJournal
from kilnslot.kiln_journal.booking_proof import (
    kln_atomic_write_json,
    kln_build_receipt_id,
    kln_compare_editions,
    kln_compute_edition_digest,
)


class KilnBayStaleReceiptError(RuntimeError):
    def __init__(self, kln_chk: KilnBayReceiptCheck) -> None:
        super().__init__(kln_chk.kln_block_reason)
        self.kln_check = kln_chk


class KilnBayAuditService:
    def __init__(self, kln_conn: sqlite3.Connection) -> None:
        self._kln_conn = kln_conn

    def read_kln_editions(self) -> KilnBayEditionVector:
        kln_rows = self._kln_conn.execute("SELECT kln_domain_slot, kln_generation FROM kln_edition_ledger").fetchall()
        kln_vals = {str(sl): int(gn) for sl, gn in kln_rows}
        return KilnBayEditionVector(
            kln_lex_g=kln_vals.get("lexicon", 1),
            kln_cat_g=kln_vals.get("catalog", 1),
            kln_res_g=kln_vals.get("restriction", 1),
            kln_tel_g=kln_vals.get("telemetry", 1),
        )

    def issue_kln_receipt(
        self,
        kln_parsed: KilnBayParsedQuery,
        kln_vis: KilnBayVisibilitySnapshot,
        kln_plan: KilnBayRankingPlan,
        kln_cat_gen: int,
        kln_tel_gen: int,
        kln_at: str,
        kln_export: Optional[Path] = None,
    ) -> FiringJournal:
        kln_editions = KilnBayEditionVector(
            kln_lex_g=kln_parsed.kln_lex_gen,
            kln_cat_g=kln_cat_gen,
            kln_res_g=kln_vis.kln_rest_gen,
            kln_tel_g=kln_tel_gen,
        )
        kln_iids = tuple(e.kiln_id for e in kln_plan.kln_entries)
        kln_dig = kln_compute_edition_digest(kln_editions, kln_iids, kln_plan.kln_outcome_code)
        kln_rid = kln_build_receipt_id(kln_at, kln_parsed.kilnbay_query, kln_dig)
        with self._kln_conn:
            self._kln_conn.execute(
                "INSERT OR REPLACE INTO kln_issued_receipts "
                "(kln_receipt_id, kln_issued_at, kln_query_text, kln_outcome_code, kln_editions_json, kln_edition_digest, kln_result_ids_json, kln_feedback_cnt) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT kln_feedback_cnt FROM kln_issued_receipts WHERE kln_receipt_id = ?), 0))",
                (
                    kln_rid,
                    kln_at,
                    kln_parsed.kilnbay_query,
                    kln_plan.kln_outcome_code,
                    json.dumps(kln_editions.serialize_kln_editions(), sort_keys=True),
                    kln_dig,
                    json.dumps(list(kln_iids), ensure_ascii=False),
                    kln_rid,
                ),
            )
        kln_slip = FiringJournal(
            kln_receipt_id=kln_rid,
            kln_issued_at=kln_at,
            kln_query_text=kln_parsed.kilnbay_query,
            kln_outcome_code=kln_plan.kln_outcome_code,
            kln_editions=kln_editions,
            kln_edition_digest=kln_dig,
            kln_item_ids=kln_iids,
            kln_feedback_cnt=0,
        )
        if kln_export is not None:
            kln_atomic_write_json(kln_export, kln_slip.serialize_kln_receipt())
        return kln_slip

    def load_kln_receipt(self, kln_receipt_id: str) -> Optional[FiringJournal]:
        kln_row = self._kln_conn.execute(
            "SELECT kln_receipt_id, kln_issued_at, kln_query_text, kln_outcome_code, kln_editions_json, kln_edition_digest, kln_result_ids_json, kln_feedback_cnt "
            "FROM kln_issued_receipts WHERE kln_receipt_id = ?",
            (kln_receipt_id,),
        ).fetchone()
        if kln_row is None:
            return None
        kln_ed = json.loads(kln_row[4])
        return FiringJournal(
            kln_receipt_id=kln_row[0],
            kln_issued_at=kln_row[1],
            kln_query_text=kln_row[2],
            kln_outcome_code=kln_row[3],
            kln_editions=KilnBayEditionVector(
                kln_lex_g=int(kln_ed["lexicon"]),
                kln_cat_g=int(kln_ed["catalog"]),
                kln_res_g=int(kln_ed["restriction"]),
                kln_tel_g=int(kln_ed["telemetry"]),
            ),
            kln_edition_digest=kln_row[5],
            kln_item_ids=tuple(json.loads(kln_row[6])),
            kln_feedback_cnt=int(kln_row[7]),
        )

    def verify_kln_receipt(self, kln_receipt_id: str) -> KilnBayReceiptCheck:
        kln_slip = self.load_kln_receipt(kln_receipt_id)
        if kln_slip is None:
            return KilnBayReceiptCheck(kln_receipt_id=kln_receipt_id, kln_valid=False, kln_block_reason="KLN_RECEIPT_NOT_FOUND")
        kln_live = self.read_kln_editions()
        return kln_compare_editions(kln_receipt_id, kln_slip.kln_editions, kln_live)

    def submit_kln_feedback(self, kln_receipt_id: str, kln_note: str, kln_at: str) -> Dict[str, Any]:
        kln_chk = self.verify_kln_receipt(kln_receipt_id)
        if not kln_chk.kln_valid:
            raise KilnBayStaleReceiptError(kln_chk)
        with self._kln_conn:
            self._kln_conn.execute(
                "UPDATE kln_issued_receipts SET kln_feedback_cnt = kln_feedback_cnt + 1 WHERE kln_receipt_id = ?",
                (kln_receipt_id,),
            )
            self._kln_conn.execute(
                "INSERT INTO kln_runtime_state (kln_state_key, kln_state_json, kln_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(kln_state_key) DO UPDATE SET kln_state_json=excluded.kln_state_json, kln_updated_at=excluded.kln_updated_at",
                (f"kln_fb:{kln_receipt_id}", json.dumps({"note": kln_note, "at": kln_at}, ensure_ascii=False), kln_at),
            )
        kln_upd = self.load_kln_receipt(kln_receipt_id)
        return {
            "receipt_id": kln_receipt_id,
            "accepted": True,
            "feedback_count": kln_upd.kln_feedback_cnt if kln_upd else 1,
            "live_editions": kln_chk.kln_live_ed,
        }

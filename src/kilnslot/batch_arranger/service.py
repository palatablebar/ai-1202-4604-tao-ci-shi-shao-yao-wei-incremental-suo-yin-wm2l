import json
import sqlite3
from typing import Any, Dict, Optional, Sequence

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.slot_locator.contracts import KilnBayRecallResult
from kilnslot.thermo_readings.contracts import KilnBaySignalBundle
from kilnslot.batch_arranger.contracts import KilnBayRankingPlan
from kilnslot.batch_arranger.kiln_ranking import kln_select_entries


class KilnBayRankerService:
    def __init__(self, kln_conn: Optional[sqlite3.Connection] = None) -> None:
        self._kln_conn = kln_conn

    def is_kln_breaker_tripped(self) -> bool:
        if self._kln_conn is None:
            return False
        kln_row = self._kln_conn.execute(
            "SELECT kln_state_json FROM kln_runtime_state WHERE kln_state_key = ?",
            ("kln_experiment_breaker",),
        ).fetchone()
        return bool(json.loads(kln_row[0]).get("tripped", False)) if kln_row else False

    def trip_kln_breaker(self, kln_rsn: str, kln_at: str) -> Dict[str, Any]:
        if self._kln_conn is None:
            return {"tripped": True, "reason": kln_rsn}
        kln_doc = json.dumps({"tripped": True, "reason": kln_rsn}, ensure_ascii=False)
        with self._kln_conn:
            self._kln_conn.execute(
                "INSERT INTO kln_runtime_state (kln_state_key, kln_state_json, kln_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(kln_state_key) DO UPDATE SET kln_state_json=excluded.kln_state_json, kln_updated_at=excluded.kln_updated_at",
                ("kln_experiment_breaker", kln_doc, kln_at),
            )
            self._kln_conn.execute(
                "UPDATE kln_edition_ledger SET kln_generation = kln_generation + 1, kln_updated_at = ? WHERE kln_domain_slot = ?",
                (kln_at, "restriction"),
            )
        return {"tripped": True, "reason": kln_rsn}

    def reset_kln_breaker(self, kln_at: str) -> Dict[str, Any]:
        if self._kln_conn is None:
            return {"tripped": False}
        kln_doc = json.dumps({"tripped": False, "reason": ""}, ensure_ascii=False)
        with self._kln_conn:
            self._kln_conn.execute(
                "INSERT INTO kln_runtime_state (kln_state_key, kln_state_json, kln_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(kln_state_key) DO UPDATE SET kln_state_json=excluded.kln_state_json, kln_updated_at=excluded.kln_updated_at",
                ("kln_experiment_breaker", kln_doc, kln_at),
            )
        return {"tripped": False}

    def rank_kln_candidates(
        self,
        kln_rec: KilnBayRecallResult,
        kiln_slots: Sequence[KilnBayCatalogItem],
        kln_bundle: KilnBaySignalBundle,
        kln_limit: int = 5,
        kln_subj: str = "",
        kln_layer: str = "",
        kln_at: str = "2026-12-02T10:00:00Z",
    ) -> KilnBayRankingPlan:
        if not kln_rec.kln_hits:
            kln_ref = "KLN_REFUSED_NO_AUTHORIZED_EVIDENCE" if "staging" == "dialog_rag" else ""
            return KilnBayRankingPlan(kln_outcome_code=kln_rec.kln_status, kln_entries=(), kln_answer=kln_ref)
        kln_imap = {it.kiln_id: it for it in kiln_slots}
        kln_ents = kln_select_entries(kln_rec.kln_hits, kln_imap, kln_bundle.kln_signals, kln_limit=kln_limit)
        return KilnBayRankingPlan(kln_outcome_code=kln_rec.kln_status, kln_entries=tuple(kln_ents))

import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.firing_guard.contracts import (
    KilnBayAccessGrant,
    KilnBayRestrictionRule,
    KilnBayVisibilitySnapshot,
)
from kilnslot.firing_guard.maintenance_lock import kln_evaluate_visibility


class KilnBayRestrictionService:
    def __init__(self, kln_conn: sqlite3.Connection) -> None:
        self._kln_conn = kln_conn

    def current_kln_rest_gen(self) -> int:
        kln_row = self._kln_conn.execute(
            "SELECT kln_generation FROM kln_edition_ledger WHERE kln_domain_slot = ?",
            ("restriction",),
        ).fetchone()
        return int(kln_row[0]) if kln_row else 1

    def list_kln_restrictions(self) -> List[KilnBayRestrictionRule]:
        kln_rows = self._kln_conn.execute(
            "SELECT kiln_id, kln_block_reason, kln_win_start, kln_win_end, kln_is_blocked "
            "FROM kln_restriction_rules ORDER BY kiln_id ASC, kln_win_start ASC"
        ).fetchall()
        return [
            KilnBayRestrictionRule(
                kiln_id=r[0],
                kln_block_reason=r[1],
                kln_win_start=r[2],
                kln_win_end=r[3],
                kln_is_blocked=bool(r[4]),
            )
            for r in kln_rows
        ]

    def set_kln_restriction(self, kln_payload: Dict[str, Any], kln_at: str) -> Dict[str, Any]:
        kln_tid = str(kln_payload.get("kiln_id", kln_payload.get("item_id", ""))).strip()
        kln_rc = str(kln_payload.get("reason", kln_payload.get("reason_code", "KLN_MANUAL_HOLD"))).strip()
        kln_ws = str(kln_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        kln_we = str(kln_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        kln_sp = bool(kln_payload.get("suspended", True))
        if not kln_tid or kln_we <= kln_ws:
            raise ValueError("KLN_INVALID_RESTRICTION")
        with self._kln_conn:
            self._kln_conn.execute(
                "INSERT INTO kln_restriction_rules (kiln_id, kln_block_reason, kln_win_start, kln_win_end, kln_is_blocked) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(kiln_id, kln_win_start) DO UPDATE SET "
                "kln_block_reason=excluded.kln_block_reason, kln_win_end=excluded.kln_win_end, kln_is_blocked=excluded.kln_is_blocked",
                (kln_tid, kln_rc, kln_ws, kln_we, 1 if kln_sp else 0),
            )
            self._kln_conn.execute(
                "UPDATE kln_edition_ledger SET kln_generation = kln_generation + 1, kln_updated_at = ? WHERE kln_domain_slot = ?",
                (kln_at, "restriction"),
            )
        return {"kiln_id": kln_tid, "suspended": kln_sp, "restriction_generation": self.current_kln_rest_gen()}

    def upsert_kln_grant(self, kln_payload: Dict[str, Any], kln_at: str) -> Dict[str, Any]:
        kln_uid = str(kln_payload.get("user_id", "")).strip()
        kln_ten = str(kln_payload.get("tenant", "")).strip()
        kln_rol = str(kln_payload.get("role", "")).strip()
        kln_ws = str(kln_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        kln_we = str(kln_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        kln_rev = bool(kln_payload.get("revoked", False))
        if not kln_uid or kln_we <= kln_ws:
            raise ValueError("KLN_INVALID_GRANT")
        kln_k = f"kln_grant:{kln_uid}"
        kln_doc = json.dumps(
            {"user_id": kln_uid, "tenant": kln_ten, "role": kln_rol, "win_start": kln_ws, "win_end": kln_we, "revoked": kln_rev},
            ensure_ascii=False,
        )
        with self._kln_conn:
            self._kln_conn.execute(
                "INSERT INTO kln_runtime_state (kln_state_key, kln_state_json, kln_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(kln_state_key) DO UPDATE SET kln_state_json=excluded.kln_state_json, kln_updated_at=excluded.kln_updated_at",
                (kln_k, kln_doc, kln_at),
            )
            self._kln_conn.execute(
                "UPDATE kln_edition_ledger SET kln_generation = kln_generation + 1, kln_updated_at = ? WHERE kln_domain_slot = ?",
                (kln_at, "restriction"),
            )
        return {"user_id": kln_uid, "revoked": kln_rev, "restriction_generation": self.current_kln_rest_gen()}

    def get_kln_grant(self, kln_uid: Optional[str]) -> Optional[KilnBayAccessGrant]:
        if not kln_uid:
            return None
        kln_row = self._kln_conn.execute(
            "SELECT kln_state_json FROM kln_runtime_state WHERE kln_state_key = ?",
            (f"kln_grant:{kln_uid}",),
        ).fetchone()
        if kln_row is None:
            return None
        kln_d = json.loads(kln_row[0])
        return KilnBayAccessGrant(
            kln_user_id=str(kln_d["user_id"]),
            kln_tenant=str(kln_d["tenant"]),
            kln_role=str(kln_d["role"]),
            kln_win_start=str(kln_d["win_start"]),
            kln_win_end=str(kln_d["win_end"]),
            kln_revoked=bool(kln_d["revoked"]),
        )

    def evaluate_kln_items(
        self,
        kiln_slots: Sequence[KilnBayCatalogItem],
        kln_at: str,
        kln_uid: Optional[str] = None,
    ) -> KilnBayVisibilitySnapshot:
        kln_gr = self.get_kln_grant(kln_uid)
        kln_vids, kln_blk, kln_am, kln_mr = kln_evaluate_visibility(
            kiln_slots, self.list_kln_restrictions(), kln_at, kln_grant=kln_gr
        )
        return KilnBayVisibilitySnapshot(
            kln_rest_gen=self.current_kln_rest_gen(),
            kln_visible_ids=tuple(kln_vids),
            kln_blocked=tuple(kln_blk),
            kln_all_masked=kln_am,
            kln_mask_reason=kln_mr,
        )

import json
import sqlite3
from typing import Any, Dict, List, Sequence

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem, KilnBayEditionRecord, KilnBayStageSummary
from kilnslot.kiln_editions.schedule_delta import (
    kln_deserialize_catalog,
    kln_serialize_catalog,
    kln_validate_stage_rows,
)


class KilnBayCatalogConflictError(RuntimeError):
    pass


class KilnBayCatalogService:
    def __init__(self, kln_conn: sqlite3.Connection) -> None:
        self._kln_conn = kln_conn

    def current_kln_cat_gen(self) -> int:
        kln_row = self._kln_conn.execute(
            "SELECT kln_generation FROM kln_edition_ledger WHERE kln_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(kln_row[0]) if kln_row else 1

    def list_kln_items(self) -> List[KilnBayCatalogItem]:
        kln_rows = self._kln_conn.execute(
            "SELECT kiln_id, kilnbay_title, atmosphere_type, kilnbay_code, kilnbay_tags_json, peak_temp_c, "
            "kln_base_score, kilnbay_exp_pos, kilnbay_is_new, kln_win_start, kln_win_end, kilnbay_meta_json "
            "FROM kln_active_kilnbays ORDER BY kiln_id ASC"
        ).fetchall()
        return [
            KilnBayCatalogItem(
                kiln_id=r[0],
                kilnbay_title=r[1],
                atmosphere_type=r[2],
                kilnbay_code=r[3],
                kln_tags=tuple(json.loads(r[4])),
                peak_temp_c=float(r[5]),
                kln_base_score=float(r[6]),
                kilnbay_exp_pos=int(r[7]),
                kilnbay_is_new=bool(r[8]),
                kln_win_start=r[9],
                kln_win_end=r[10],
                kln_meta=json.loads(r[11]),
            )
            for r in kln_rows
        ]

    def stage_kln_batch(self, kln_batch_id: str, kln_rows: Sequence[Dict[str, Any]], kln_at: str) -> KilnBayStageSummary:
        kln_bid = kln_batch_id.strip()
        if not kln_bid:
            raise ValueError("KLN_EMPTY_BATCH_ID")
        kln_ok, kln_bad = kln_validate_stage_rows(kln_rows)
        with self._kln_conn:
            self._kln_conn.execute("DELETE FROM kln_staged_kilnbays WHERE kln_batch_id = ?", (kln_bid,))
            for kiln_slot in kln_ok:
                self._kln_conn.execute(
                    "INSERT INTO kln_staged_kilnbays (kln_batch_id, kiln_id, kln_snapshot_json, kln_updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (kln_bid, kiln_slot.kiln_id, json.dumps(kiln_slot.serialize_kln_item(), ensure_ascii=False), kln_at),
                )
        return KilnBayStageSummary(kln_batch_id=kln_bid, kln_accepted_n=len(kln_ok), kln_rejected_rows=tuple(kln_bad))

    def _save_kln_snapshot(self, kln_gen: int, kln_act: str, kln_at: str) -> KilnBayEditionRecord:
        kln_cur = self.list_kln_items()
        kln_blob = kln_serialize_catalog(kln_cur)
        self._kln_conn.execute(
            "INSERT OR REPLACE INTO kln_catalog_snapshots (kln_generation, kln_source_action, kln_updated_at, kln_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (kln_gen, kln_act, kln_at, kln_blob),
        )
        return KilnBayEditionRecord(kln_generation=kln_gen, kln_item_n=len(kln_cur), kln_source_action=kln_act, kln_pub_at=kln_at)

    def _upsert_kln_row(self, kiln_slot: KilnBayCatalogItem) -> None:
        self._kln_conn.execute(
            "INSERT INTO kln_active_kilnbays "
            "(kiln_id, kilnbay_title, atmosphere_type, kilnbay_code, kilnbay_tags_json, peak_temp_c, "
            "kln_base_score, kilnbay_exp_pos, kilnbay_is_new, kln_win_start, kln_win_end, kilnbay_meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(kiln_id) DO UPDATE SET "
            "kilnbay_title=excluded.kilnbay_title, atmosphere_type=excluded.atmosphere_type, kilnbay_code=excluded.kilnbay_code, "
            "kilnbay_tags_json=excluded.kilnbay_tags_json, peak_temp_c=excluded.peak_temp_c, "
            "kln_base_score=excluded.kln_base_score, kilnbay_exp_pos=excluded.kilnbay_exp_pos, "
            "kilnbay_is_new=excluded.kilnbay_is_new, kln_win_start=excluded.kln_win_start, "
            "kln_win_end=excluded.kln_win_end, kilnbay_meta_json=excluded.kilnbay_meta_json",
            (
                kiln_slot.kiln_id,
                kiln_slot.kilnbay_title,
                kiln_slot.atmosphere_type,
                kiln_slot.kilnbay_code,
                json.dumps(list(kiln_slot.kln_tags), ensure_ascii=False),
                kiln_slot.peak_temp_c,
                kiln_slot.kln_base_score,
                kiln_slot.kilnbay_exp_pos,
                1 if kiln_slot.kilnbay_is_new else 0,
                kiln_slot.kln_win_start,
                kiln_slot.kln_win_end,
                json.dumps(kiln_slot.kln_meta, ensure_ascii=False),
            ),
        )

    def publish_kln_batch(self, kln_batch_id: str, kln_exp_gen: int, kln_at: str) -> KilnBayEditionRecord:
        kln_live = self.current_kln_cat_gen()
        if int(kln_exp_gen) != kln_live:
            raise KilnBayCatalogConflictError(f"KLN_STALE_GENERATION: expected={kln_exp_gen} live={kln_live}")
        kln_staged = self._kln_conn.execute(
            "SELECT kln_snapshot_json FROM kln_staged_kilnbays WHERE kln_batch_id = ? ORDER BY kiln_id ASC",
            (kln_batch_id,),
        ).fetchall()
        if not kln_staged:
            raise ValueError(f"KLN_EMPTY_STAGE_BATCH: {kln_batch_id}")
        with self._kln_conn:
            kln_has = self._kln_conn.execute("SELECT 1 FROM kln_catalog_snapshots WHERE kln_generation = ?", (kln_live,)).fetchone()
            if kln_has is None:
                self._save_kln_snapshot(kln_live, "baseline", kln_at)
            for (kln_pstr,) in kln_staged:
                kiln_slot = kln_deserialize_catalog("[" + kln_pstr + "]")[0]
                self._upsert_kln_row(kiln_slot)
            self._kln_conn.execute("DELETE FROM kln_staged_kilnbays WHERE kln_batch_id = ?", (kln_batch_id,))
            kln_next = kln_live + 1
            self._kln_conn.execute(
                "UPDATE kln_edition_ledger SET kln_generation = ?, kln_updated_at = ? WHERE kln_domain_slot = ?",
                (kln_next, kln_at, "catalog"),
            )
            return self._save_kln_snapshot(kln_next, f"publish:{kln_batch_id}", kln_at)

    def restore_kln_generation(self, kln_target_gen: int, kln_exp_gen: int, kln_at: str) -> KilnBayEditionRecord:
        kln_live = self.current_kln_cat_gen()
        if int(kln_exp_gen) != kln_live:
            raise KilnBayCatalogConflictError(f"KLN_STALE_GENERATION: expected={kln_exp_gen} live={kln_live}")
        kln_snap = self._kln_conn.execute(
            "SELECT kln_snapshot_json FROM kln_catalog_snapshots WHERE kln_generation = ?",
            (int(kln_target_gen),),
        ).fetchone()
        if kln_snap is None:
            raise ValueError(f"KLN_UNKNOWN_SNAPSHOT: {kln_target_gen}")
        kiln_slots = kln_deserialize_catalog(kln_snap[0])
        with self._kln_conn:
            self._kln_conn.execute("DELETE FROM kln_active_kilnbays")
            for kiln_slot in kiln_slots:
                self._upsert_kln_row(kiln_slot)
            kln_next = kln_live + 1
            self._kln_conn.execute(
                "UPDATE kln_edition_ledger SET kln_generation = ?, kln_updated_at = ? WHERE kln_domain_slot = ?",
                (kln_next, kln_at, "catalog"),
            )
            return self._save_kln_snapshot(kln_next, f"restore:{kln_target_gen}", kln_at)

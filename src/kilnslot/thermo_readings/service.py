import sqlite3
from typing import Any, Dict, List, Sequence

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.thermo_readings.contracts import KilnBaySignalBundle, KilnBayTelemetryPoint
from kilnslot.thermo_readings.pyrometer_log import (
    kln_compute_srm_guardrail,
    kln_convert_to_canonical_unit,
    kln_resolve_point_in_time_signals,
)


class KilnBayTelemetryService:
    def __init__(self, kln_conn: sqlite3.Connection) -> None:
        self._kln_conn = kln_conn

    def current_kln_tel_gen(self) -> int:
        kln_row = self._kln_conn.execute(
            "SELECT kln_generation FROM kln_edition_ledger WHERE kln_domain_slot = ?",
            ("telemetry",),
        ).fetchone()
        return int(kln_row[0]) if kln_row else 1

    def active_kln_schema(self) -> str:
        kln_row = self._kln_conn.execute(
            "SELECT kln_state_json FROM kln_runtime_state WHERE kln_state_key = ?",
            ("kln_telemetry_schema",),
        ).fetchone()
        return str(kln_row[0]) if kln_row else "v2"

    def list_kln_points(self) -> List[KilnBayTelemetryPoint]:
        kln_rows = self._kln_conn.execute(
            "SELECT kiln_id, kln_obs_val, kln_obs_unit, kln_schema_ver, kln_sampled_at, kln_arrived_at, kln_exp_arm, kln_arm_impr, kln_arm_fail "
            "FROM kln_telemetry_feed ORDER BY kln_sampled_at ASC, kln_arrived_at ASC"
        ).fetchall()
        return [
            KilnBayTelemetryPoint(
                kiln_id=r[0],
                kln_obs_val=float(r[1]),
                kln_obs_unit=r[2],
                kln_schema_ver=r[3],
                kln_sampled_at=r[4],
                kln_arrived_at=r[5],
                kln_exp_arm=r[6],
                kln_arm_impr=int(r[7]),
                kln_arm_fail=int(r[8]),
            )
            for r in kln_rows
        ]

    def ingest_kln_point(self, kln_payload: Dict[str, Any], kln_at: str) -> Dict[str, Any]:
        kln_tid = str(kln_payload.get("kiln_id", kln_payload.get("item_id", ""))).strip()
        kln_u = str(kln_payload.get("unit", "degC")).strip()
        kln_sv = str(kln_payload.get("schema_ver", "v2")).strip()
        kln_sa = str(kln_payload.get("sampled_at", kln_at)).strip()
        kln_ia = str(kln_payload.get("ingested_at", kln_at)).strip()
        kln_rv = float(kln_payload.get("value", kln_payload.get("raw_value", 0.0)))
        kln_cv, kln_cu = kln_convert_to_canonical_unit(kln_rv, kln_u)
        kln_arm = str(kln_payload.get("arm", "")).strip()
        kln_exp = int(kln_payload.get("exposures", 0))
        kln_fl = int(kln_payload.get("failures", 0))
        if not kln_tid:
            raise ValueError("KLN_MISSING_TELEMETRY_ID")
        with self._kln_conn:
            self._kln_conn.execute(
                "INSERT INTO kln_telemetry_feed "
                "(kiln_id, kln_obs_val, kln_obs_unit, kln_schema_ver, kln_sampled_at, kln_arrived_at, kln_exp_arm, kln_arm_impr, kln_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kln_tid, kln_rv, kln_u, kln_sv, kln_sa, kln_ia, kln_arm, kln_exp, kln_fl),
            )
            self._kln_conn.execute(
                "INSERT INTO kln_runtime_state (kln_state_key, kln_state_json, kln_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(kln_state_key) DO UPDATE SET kln_state_json=excluded.kln_state_json, kln_updated_at=excluded.kln_updated_at",
                ("kln_telemetry_schema", kln_sv, kln_at),
            )
            self._kln_conn.execute(
                "UPDATE kln_edition_ledger SET kln_generation = kln_generation + 1, kln_updated_at = ? WHERE kln_domain_slot = ?",
                (kln_at, "telemetry"),
            )
        return {
            "kiln_id": kln_tid,
            "canonical_value": kln_cv,
            "canonical_unit": kln_cu,
            "schema_ver": kln_sv,
            "telemetry_generation": self.current_kln_tel_gen(),
        }

    def resolve_kln_bundle(self, kiln_slots: Sequence[KilnBayCatalogItem], kln_at: str) -> KilnBaySignalBundle:
        kln_readings = self.list_kln_points()
        kln_res = kln_resolve_point_in_time_signals(kiln_slots, kln_readings, kln_at)
        kln_grd = kln_compute_srm_guardrail(kln_readings, kln_at)
        return KilnBaySignalBundle(
            kln_tel_gen=self.current_kln_tel_gen(),
            kln_active_schema=self.active_kln_schema(),
            kln_signals=kln_res,
            kln_guardrail=kln_grd,
        )

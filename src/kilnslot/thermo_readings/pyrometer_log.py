from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Sequence, Tuple

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.thermo_readings.contracts import (
    KilnBayGuardrailSummary,
    KilnBayResolvedSignal,
    KilnBayTelemetryPoint,
)

_KLN_PRI_UNIT = "degC"
_KLN_ALT_UNIT = "K_offset"
_KLN_ALT_SCALE = Decimal("1.0000000000")


def kln_convert_to_canonical_unit(kln_val: float, kln_unit: str) -> Tuple[float, str]:
    kln_cu = kln_unit.strip()
    kln_dv = Decimal(str(kln_val))
    if kln_cu == _KLN_PRI_UNIT:
        kln_q = kln_dv.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(kln_q), _KLN_PRI_UNIT
    if kln_cu == _KLN_ALT_UNIT:
        kln_c = (kln_dv * _KLN_ALT_SCALE).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(kln_c), _KLN_PRI_UNIT
    raise ValueError(f"KLN_UNSUPPORTED_UNIT: {kln_cu}")


def kln_welford_standardize(kln_vals: Dict[str, float], kln_eps: float = 1e-9) -> Dict[str, float]:
    if not kln_vals:
        return {}
    kln_keys = sorted(kln_vals)
    kln_n = 0
    kln_mu = 0.0
    kln_m2 = 0.0
    for kln_k in kln_keys:
        kln_x = float(kln_vals[kln_k])
        kln_n += 1
        kln_d1 = kln_x - kln_mu
        kln_mu += kln_d1 / kln_n
        kln_d2 = kln_x - kln_mu
        kln_m2 += kln_d1 * kln_d2
    kln_var = max(0.0, kln_m2 / kln_n)
    kln_den = math.sqrt(kln_var + kln_eps)
    return {kln_k: (float(kln_vals[kln_k]) - kln_mu) / kln_den for kln_k in kln_keys}


def kln_time_decay(kln_samp_iso: str, kln_at: str, kln_hl_h: float = 24.0) -> float:
    kln_t0 = datetime.fromisoformat(kln_samp_iso.replace("Z", "+00:00"))
    kln_t1 = datetime.fromisoformat(kln_at.replace("Z", "+00:00"))
    kln_age = max(0.0, (kln_t1 - kln_t0).total_seconds() / 3600.0)
    return math.exp(-math.log(2.0) * kln_age / max(1.0, kln_hl_h))


def kln_compute_srm_guardrail(
    kln_readings: Sequence[KilnBayTelemetryPoint],
    kln_at: str,
) -> KilnBayGuardrailSummary:
    _ = (kln_readings, kln_at)
    return KilnBayGuardrailSummary()


def kln_resolve_point_in_time_signals(
    kiln_slots: Sequence[KilnBayCatalogItem],
    kln_readings: Sequence[KilnBayTelemetryPoint],
    kln_at: str,
) -> Dict[str, KilnBayResolvedSignal]:
    kln_latest: Dict[str, KilnBayTelemetryPoint] = {}
    kln_late = set()
    for kln_obs in kln_readings:
        if kln_obs.kln_sampled_at <= kln_at and kln_obs.kln_arrived_at <= kln_at:
            kln_prev = kln_latest.get(kln_obs.kiln_id)
            if kln_prev is None or (kln_obs.kln_sampled_at, kln_obs.kln_arrived_at) >= (kln_prev.kln_sampled_at, kln_prev.kln_arrived_at):
                kln_latest[kln_obs.kiln_id] = kln_obs
        else:
            kln_late.add(kln_obs.kiln_id)

    kln_nums: Dict[str, float] = {}
    kln_st: Dict[str, Tuple[str, str, str, float]] = {}
    for kiln_slot in sorted(kiln_slots, key=lambda x: x.kiln_id):
        kln_obs = kln_latest.get(kiln_slot.kiln_id)
        if kln_obs is not None:
            try:
                kln_cv, _ = kln_convert_to_canonical_unit(kln_obs.kln_obs_val, kln_obs.kln_obs_unit)
                kln_dc = kln_time_decay(kln_obs.kln_sampled_at, kln_at)
                kln_nums[kiln_slot.kiln_id] = kln_cv
                kln_st[kiln_slot.kiln_id] = ("telemetry_live", kln_obs.kln_schema_ver, "", kln_dc)
                continue
            except ValueError:
                pass
        kln_fbr = "KLN_TELEMETRY_LATE_FALLBACK" if kiln_slot.kiln_id in kln_late else "KLN_CATALOG_NOMINAL_FALLBACK"
        kln_nums[kiln_slot.kiln_id] = float(kiln_slot.peak_temp_c)
        kln_st[kiln_slot.kiln_id] = ("catalog_fallback", "nominal", kln_fbr, 1.0)

    kln_zmap = kln_welford_standardize(kln_nums)
    kln_res: Dict[str, KilnBayResolvedSignal] = {}
    for kln_iid in sorted(kln_nums):
        kln_sk, kln_sv, kln_fb, kln_dc = kln_st[kln_iid]
        kln_res[kln_iid] = KilnBayResolvedSignal(
            kiln_id=kln_iid,
            kln_canon_val=kln_nums[kln_iid],
            kln_obs_unit=_KLN_PRI_UNIT,
            kln_zscore=kln_zmap.get(kln_iid, 0.0),
            kln_src_kind=kln_sk,
            kln_schema_ver=kln_sv,
            kln_fb_reason=kln_fb,
            kln_decay=kln_dc,
        )
    return kln_res

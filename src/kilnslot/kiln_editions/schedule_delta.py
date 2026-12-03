import json
from typing import Any, Dict, List, Sequence, Tuple

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem, KilnBayRejectedRow

_KLN_EMPTY_SENTINELS = {"", "-", "n/a", "null", "none", "未知"}


def kln_validate_stage_rows(
    kln_raw_batch: Sequence[Dict[str, Any]],
) -> Tuple[List[KilnBayCatalogItem], List[KilnBayRejectedRow]]:
    kln_ok: List[KilnBayCatalogItem] = []
    kln_bad: List[KilnBayRejectedRow] = []
    kln_seen_keys = set()

    for kln_idx, kln_rec in enumerate(kln_raw_batch):
        if not isinstance(kln_rec, dict):
            kln_bad.append(KilnBayRejectedRow(kln_idx, "", "KLN_MALFORMED_ROW", "kilnbay row must be dict"))
            continue
        kln_iid = str(kln_rec.get("kiln_id", kln_rec.get("item_id", ""))).strip()
        kln_ttl = str(kln_rec.get("title", kln_rec.get("kilnbay_title", ""))).strip()
        kln_zn = str(kln_rec.get("atmosphere_type", kln_rec.get("zone", ""))).strip()
        kln_cd = str(kln_rec.get("spec_code", kln_rec.get("code", ""))).strip()

        if kln_iid.lower() in _KLN_EMPTY_SENTINELS:
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_MISSING_ID", "missing kiln_id"))
            continue
        if kln_iid in kln_seen_keys:
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_DUPLICATE_BATCH_ID", "duplicate kiln_id"))
            continue
        if kln_ttl.lower() in _KLN_EMPTY_SENTINELS or kln_zn.lower() in _KLN_EMPTY_SENTINELS or kln_cd.lower() in _KLN_EMPTY_SENTINELS:
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_MISSING_REQUIRED_FIELD", "kilnbay title/zone/code missing"))
            continue

        kln_rtags = kln_rec.get("tags", [])
        if not isinstance(kln_rtags, list) or not [t for t in kln_rtags if str(t).strip()]:
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_EMPTY_TAGS", "kilnbay tags empty"))
            continue
        kln_tags = tuple(str(t).strip() for t in kln_rtags if str(t).strip())

        try:
            kln_mv = float(kln_rec.get("peak_temp_c", kln_rec.get("base_metric", -1.0)))
            kln_sv = float(kln_rec.get("kln_base_score", kln_rec.get("base_score", -1.0)))
            kln_ep = max(1, int(kln_rec.get("exposure_pos", 1)))
        except (TypeError, ValueError):
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_INVALID_NUMERIC", "invalid peak_temp_c or score"))
            continue

        if kln_mv < 0.0:
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_NEGATIVE_METRIC", f"peak_temp_c {kln_mv} < 0"))
            continue
        if not (0.0 <= kln_sv <= 1.0):
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_SCORE_OUT_OF_RANGE", f"kln_base_score {kln_sv} out of range"))
            continue

        kln_ws = str(kln_rec.get("window_start", "2026-01-01T00:00:00Z")).strip()
        kln_we = str(kln_rec.get("window_end", "2027-06-01T00:00:00Z")).strip()
        if kln_we <= kln_ws:
            kln_bad.append(KilnBayRejectedRow(kln_idx, kln_iid, "KLN_INVALID_WINDOW", "kln_win_end <= kln_win_start"))
            continue

        kln_std_keys = {
            "kiln_id", "item_id", "title", "kilnbay_title", "atmosphere_type", "zone",
            "spec_code", "code", "tags", "peak_temp_c", "base_metric",
            "kln_base_score", "base_score", "exposure_pos", "is_new",
            "window_start", "window_end", "extra_meta",
        }
        kln_meta = dict(kln_rec.get("extra_meta", {})) if isinstance(kln_rec.get("extra_meta"), dict) else {}
        for kln_mk, kln_mv2 in kln_rec.items():
            if kln_mk not in kln_std_keys:
                kln_meta[kln_mk] = kln_mv2

        kln_seen_keys.add(kln_iid)
        kln_ok.append(
            KilnBayCatalogItem(
                kiln_id=kln_iid,
                kilnbay_title=kln_ttl,
                atmosphere_type=kln_zn,
                kilnbay_code=kln_cd,
                kln_tags=kln_tags,
                peak_temp_c=kln_mv,
                kln_base_score=kln_sv,
                kilnbay_exp_pos=kln_ep,
                kilnbay_is_new=bool(kln_rec.get("is_new", False)),
                kln_win_start=kln_ws,
                kln_win_end=kln_we,
                kln_meta=kln_meta,
            )
        )
    return kln_ok, kln_bad


def kln_serialize_catalog(kiln_slots: Sequence[KilnBayCatalogItem]) -> str:
    kln_ord = sorted(kiln_slots, key=lambda x: x.kiln_id)
    return json.dumps([it.serialize_kln_item() for it in kln_ord], ensure_ascii=False, sort_keys=True)


def kln_deserialize_catalog(kln_blob: str) -> List[KilnBayCatalogItem]:
    kln_raw = json.loads(kln_blob)
    kln_out: List[KilnBayCatalogItem] = []
    for kln_e in kln_raw:
        kln_out.append(
            KilnBayCatalogItem(
                kiln_id=str(kln_e["kiln_id"]),
                kilnbay_title=str(kln_e["title"]),
                atmosphere_type=str(kln_e["atmosphere_type"]),
                kilnbay_code=str(kln_e["spec_code"]),
                kln_tags=tuple(kln_e["tags"]),
                peak_temp_c=float(kln_e["peak_temp_c"]),
                kln_base_score=float(kln_e["kln_base_score"]),
                kilnbay_exp_pos=int(kln_e.get("exposure_pos", 1)),
                kilnbay_is_new=bool(kln_e.get("is_new", False)),
                kln_win_start=str(kln_e["window_start"]),
                kln_win_end=str(kln_e["window_end"]),
                kln_meta=dict(kln_e.get("extra_meta", {})),
            )
        )
    return kln_out

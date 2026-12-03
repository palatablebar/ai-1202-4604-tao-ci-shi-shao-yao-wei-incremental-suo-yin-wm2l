import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Sequence

from kilnslot.kiln_journal.contracts import KilnBayEditionVector, KilnBayReceiptCheck


def kln_compute_edition_digest(kln_editions: KilnBayEditionVector, kln_iids: Sequence[str], kln_outc: str) -> str:
    kln_body = json.dumps(
        {"editions": kln_editions.serialize_kln_editions(), "items": list(kln_iids), "outcome": kln_outc, "pkg": "kilnslot"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(kln_body.encode("utf-8")).hexdigest()[:24]


def kln_build_receipt_id(kln_at: str, kilnbay_query: str, kln_dig: str) -> str:
    kln_seed = f"{kln_at}|{kilnbay_query}|{kln_dig}|FIR"
    return "FIR-" + hashlib.sha256(kln_seed.encode("utf-8")).hexdigest()[:12].upper()


def kln_compare_editions(
    kln_receipt_id: str,
    kln_bound: KilnBayEditionVector,
    kln_live: KilnBayEditionVector,
) -> KilnBayReceiptCheck:
    kln_bm = kln_bound.serialize_kln_editions()
    kln_lm = kln_live.serialize_kln_editions()
    kln_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if kln_bm[sl] != kln_lm[sl]]
    if kln_diffs:
        return KilnBayReceiptCheck(
            kln_receipt_id=kln_receipt_id,
            kln_valid=False,
            kln_block_reason="KLN_STALE_EDITION_MISMATCH",
            kln_mismatched=tuple(kln_diffs),
            kln_bound_ed=kln_bm,
            kln_live_ed=kln_lm,
        )
    return KilnBayReceiptCheck(
        kln_receipt_id=kln_receipt_id,
        kln_valid=True,
        kln_block_reason="KLN_RECEIPT_VALID",
        kln_mismatched=(),
        kln_bound_ed=kln_bm,
        kln_live_ed=kln_lm,
    )


def kln_atomic_write_json(kln_dst: Path, kln_payload: Dict[str, object]) -> Path:
    kln_dst.parent.mkdir(parents=True, exist_ok=True)
    kln_tmp = kln_dst.with_suffix(kln_dst.suffix + ".tmp")
    kln_tmp.write_text(json.dumps(kln_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(kln_tmp, kln_dst)
    return kln_dst

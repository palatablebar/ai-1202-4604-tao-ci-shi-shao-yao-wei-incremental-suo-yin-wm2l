import hashlib
import math
from typing import Dict, List, Sequence, Tuple

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.slot_locator.contracts import KilnBayRecallHit
from kilnslot.thermo_readings.contracts import KilnBayResolvedSignal
from kilnslot.batch_arranger.contracts import KilnBayRankedEntry

# 代用窑位（中性焰试釉小窑）在最终排序分上的额外降权，确保其永远排在同气氛窑位之后。
KLN_SUBSTITUTE_RANK_PENALTY = 0.35


def kln_stable_softmax(kln_logits: Sequence[float], kln_temp: float = 1.0) -> List[float]:
    if not kln_logits:
        return []
    kln_t = max(1e-6, float(kln_temp))
    kln_sc = [float(x) / kln_t for x in kln_logits]
    kln_pk = max(kln_sc)
    kln_ex = [math.exp(x - kln_pk) for x in kln_sc]
    kln_dn = sum(kln_ex)
    if kln_dn <= 0.0:
        return [1.0 / len(kln_logits) for _ in kln_logits]
    return [v / kln_dn for v in kln_ex]


def kln_select_entries(
    kln_hits: Sequence[KilnBayRecallHit],
    kln_imap: Dict[str, KilnBayCatalogItem],
    kln_smap: Dict[str, KilnBayResolvedSignal],
    kln_limit: int,
) -> List[KilnBayRankedEntry]:
    kln_sc: List[Tuple[float, KilnBayCatalogItem, KilnBayRecallHit, KilnBayResolvedSignal]] = []
    for kln_hit in kln_hits:
        kiln_slot = kln_imap[kln_hit.kiln_id]
        kln_sig = kln_smap[kln_hit.kiln_id]
        kln_tp = kln_hit.kln_tier * 0.25
        kln_val = (kln_hit.kln_rrf * 32.0) + (kiln_slot.kln_base_score * 1.2) + max(-0.4, min(0.4, kln_sig.kln_zscore * 0.15)) - kln_tp
        if kln_hit.kln_substitute:
            kln_val *= KLN_SUBSTITUTE_RANK_PENALTY
        kln_sc.append((kln_val, kiln_slot, kln_hit, kln_sig))
    kln_sc.sort(key=lambda r: (-r[0], r[1].kiln_id))
    kln_prs = kln_stable_softmax([r[0] for r in kln_sc], kln_temp=1.0)
    kln_res: List[KilnBayRankedEntry] = []
    for kln_idx, (kln_val, kiln_slot, kln_hit, kln_sig) in enumerate(kln_sc[:kln_limit]):
        if kln_hit.kln_substitute:
            kln_rsn = "KLN_NEUTRAL_TRIAL_GLAZE_SUBSTITUTE_DOWNWEIGHTED"
        else:
            kln_rsn = "KLN_RELAXED_RANKED" if kln_hit.kln_tier > 0 else "KLN_DIRECT_RANKED"
        kln_res.append(
            KilnBayRankedEntry(
                kiln_id=kiln_slot.kiln_id,
                kilnbay_title=kiln_slot.kilnbay_title,
                atmosphere_type=kiln_slot.atmosphere_type,
                kln_score=kln_val,
                kln_prob=kln_prs[kln_idx],
                kln_sig_val=kln_sig.kln_canon_val,
                kln_sig_src=kln_sig.kln_src_kind,
                kln_fb_reason=kln_sig.kln_fb_reason,
                kln_dec_reason=kln_rsn,
                kln_substitute=kln_hit.kln_substitute,
                kln_substitution_kind=kln_hit.kln_supply_tier,
                kln_requested_zone=kln_hit.kln_requested_zone,
            )
        )
    return kln_res


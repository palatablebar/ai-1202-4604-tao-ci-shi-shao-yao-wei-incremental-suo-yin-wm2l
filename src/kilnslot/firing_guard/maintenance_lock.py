from typing import Dict, List, Optional, Sequence, Tuple

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.firing_guard.contracts import (
    KilnBayAccessGrant,
    KilnBayGateDecision,
    KilnBayRestrictionRule,
)


def kln_in_half_open(kln_at: str, kln_start: str, kln_end: str) -> bool:
    return kln_start <= kln_at < kln_end


def kln_verify_user_acl(
    kiln_slot: KilnBayCatalogItem,
    kln_grant: Optional[KilnBayAccessGrant],
    kln_at: str,
) -> Optional[str]:
    if kln_grant is not None and kln_grant.kln_revoked:
        return "KLN_OPERATOR_SUSPENDED"
    return None


def kln_evaluate_visibility(
    kiln_slots: Sequence[KilnBayCatalogItem],
    kln_rules: Sequence[KilnBayRestrictionRule],
    kln_at: str,
    kln_grant: Optional[KilnBayAccessGrant] = None,
) -> Tuple[List[str], List[KilnBayGateDecision], bool, str]:
    kln_by_id: Dict[str, List[KilnBayRestrictionRule]] = {}
    for kln_rule in kln_rules:
        kln_by_id.setdefault(kln_rule.kiln_id, []).append(kln_rule)

    kln_vis: List[str] = []
    kln_blk: List[KilnBayGateDecision] = []

    for kiln_slot in sorted(kiln_slots, key=lambda x: x.kiln_id):
        kln_irules = sorted(kln_by_id.get(kiln_slot.kiln_id, []), key=lambda r: (r.kln_win_start, r.kln_block_reason))
        kln_hit_reason: Optional[str] = None
        for kln_rule in kln_irules:
            if kln_rule.kln_is_blocked and kln_in_half_open(kln_at, kln_rule.kln_win_start, kln_rule.kln_win_end):
                kln_hit_reason = kln_rule.kln_block_reason
                break
        if kln_hit_reason is not None:
            kln_blk.append(KilnBayGateDecision(kiln_slot.kiln_id, False, kln_hit_reason))
            continue

        if not kln_in_half_open(kln_at, kiln_slot.kln_win_start, kiln_slot.kln_win_end):
            kln_blk.append(KilnBayGateDecision(kiln_slot.kiln_id, False, "KLN_OUTSIDE_EFFECTIVE_WINDOW"))
            continue

        kln_acl_err = kln_verify_user_acl(kiln_slot, kln_grant, kln_at)
        if kln_acl_err is not None:
            kln_blk.append(KilnBayGateDecision(kiln_slot.kiln_id, False, kln_acl_err))
            continue

        kln_vis.append(kiln_slot.kiln_id)

    if not kiln_slots:
        return [], kln_blk, False, "KLN_CORPUS_EMPTY"
    if not kln_vis:
        kln_top = kln_blk[0].kln_block_reason if kln_blk else "KLN_ALL_MASKED"
        return [], kln_blk, True, kln_top
    return kln_vis, kln_blk, False, ""

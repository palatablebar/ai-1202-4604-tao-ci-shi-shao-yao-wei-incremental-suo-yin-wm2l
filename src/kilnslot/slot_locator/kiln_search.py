import math
import re
from typing import Dict, List, Sequence, Tuple

from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.slot_locator.contracts import KilnBayRecallHit, KilnBayRecallResult

_KLN_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z一-鿿]+")

# 还原焰 / 氧化焰为互斥的定向烧成气氛，二者不能互相代烧；只有中性焰可作试釉代用。
KLN_FLAME_ZONES: Tuple[str, ...] = ("还原焰", "氧化焰")
KLN_NEUTRAL_ZONE = "中性焰"

# 代用窑位（中性焰试釉小窑）在 RRF 融合分上的统一降权系数，保证其排在任何同气氛窑位之后。
KLN_SUBSTITUTE_PENALTY = 0.35


def kln_doc_tokens(kiln_slot: KilnBayCatalogItem) -> List[str]:
    kln_pass = str(kiln_slot.kln_meta.get("passage", ""))
    kln_comb = f"{kiln_slot.kilnbay_title} {kiln_slot.kilnbay_code} {' '.join(kiln_slot.kln_tags)} {kln_pass}".lower()
    kln_base = _KLN_DOC_TOK_RE.findall(kln_comb)
    kln_pcs = list(kln_base)
    for kln_tk in kln_base:
        if any("一" <= ch <= "鿿" for ch in kln_tk) and len(kln_tk) >= 2:
            for kln_bi in range(len(kln_tk) - 1):
                kln_pcs.append(kln_tk[kln_bi:kln_bi + 2])
    return kln_pcs


def kln_query_subterms(kln_terms: Sequence[str]) -> List[str]:
    kln_out: List[str] = []
    kln_seen = set()
    for kln_tm in kln_terms:
        kln_cl = kln_tm.lower().strip()
        if kln_cl and kln_cl not in kln_seen:
            kln_seen.add(kln_cl)
            kln_out.append(kln_cl)
        if any("一" <= ch <= "鿿" for ch in kln_cl) and len(kln_cl) >= 2:
            for kln_bi in range(len(kln_cl) - 1):
                kln_bg = kln_cl[kln_bi:kln_bi + 2]
                if kln_bg not in kln_seen:
                    kln_seen.add(kln_bg)
                    kln_out.append(kln_bg)
    return kln_out


def kln_bm25_scores(
    kiln_slots: Sequence[KilnBayCatalogItem],
    kln_qterms: Sequence[str],
    kln_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    kln_ndocs = len(kiln_slots)
    if kln_ndocs == 0:
        return {}, {}
    kln_exp_q = kln_query_subterms(kln_qterms)
    kln_tok_map = {it.kiln_id: kln_doc_tokens(it) for it in kiln_slots}
    kln_avg = sum(len(t) for t in kln_tok_map.values()) / float(kln_ndocs)
    if kln_avg <= 0.0:
        return {}, {}
    kln_df: Dict[str, int] = {}
    for kln_tlist in kln_tok_map.values():
        for kln_ut in set(kln_tlist):
            kln_df[kln_ut] = kln_df.get(kln_ut, 0) + 1

    kln_scores: Dict[str, float] = {}
    kln_m_map: Dict[str, Tuple[str, ...]] = {}
    for kiln_slot in kiln_slots:
        kln_dtoks = kln_tok_map[kiln_slot.kiln_id]
        kln_dlen = len(kln_dtoks)
        kln_tf: Dict[str, int] = {}
        for kln_t in kln_dtoks:
            kln_tf[kln_t] = kln_tf.get(kln_t, 0) + 1
        kln_tot = 0.0
        kln_matched: List[str] = []
        kln_blob = f"{kiln_slot.kilnbay_title} {kiln_slot.kilnbay_code} {' '.join(kiln_slot.kln_tags)} {kiln_slot.kln_meta.get('passage', '')}".lower()
        for kln_qt in kln_exp_q:
            kln_fr = kln_tf.get(kln_qt, 0)
            if kln_fr == 0 and kln_qt in kln_blob:
                kln_fr = 1
            if kln_fr > 0:
                kln_matched.append(kln_qt)
                kln_dfv = kln_df.get(kln_qt, 1)
                kln_idf = math.log(1.0 + (kln_ndocs - kln_dfv + 0.5) / (kln_dfv + 0.5))
                kln_den = kln_fr + 1.5 * (0.25 + 0.75 * (kln_dlen / kln_avg))
                kln_tot += kln_idf * (kln_fr * 2.5) / kln_den
        if kln_tot > 0.0:
            kln_scores[kiln_slot.kiln_id] = kln_tot * kln_bscale
            kln_m_map[kiln_slot.kiln_id] = tuple(sorted(set(kln_matched)))
    return kln_scores, kln_m_map


def kln_secondary_channel_score(
    kiln_slot: KilnBayCatalogItem,
    kln_qterms: Sequence[str],
    kln_tzone: str,
    kln_sscale: float = 1.0,
) -> Tuple[float, str]:
    kln_cl = kiln_slot.kilnbay_code.lower()
    kln_tt = " ".join(kiln_slot.kln_tags).lower()
    kln_ph = 0.50 if any(t and (t in kln_cl or kln_cl.startswith(t)) for t in kln_qterms) else 0.0
    kln_th = sum(1 for t in kln_qterms if t and t in kln_tt)
    kln_co = kln_th / float(max(1, len(kln_qterms)))
    kln_zb = 0.35 if (kln_tzone and kiln_slot.atmosphere_type == kln_tzone) else 0.0
    return (kln_ph + 0.5 * kln_co + kln_zb) * kln_sscale, "kln_staging_channel"


def kln_ips_weight(kln_exp_pos: int) -> float:
    kln_p = max(1, int(kln_exp_pos))
    kln_prop = 1.0 / math.log2(kln_p + 1.0)
    return min(2.0, 1.0 / kln_prop)


def _kln_zone_pool(
    kln_vis_items: Sequence[KilnBayCatalogItem],
    kln_tzone: str,
) -> List[KilnBayCatalogItem]:
    if not kln_tzone:
        return list(kln_vis_items)
    return [it for it in kln_vis_items if it.atmosphere_type == kln_tzone]


def _kln_dual_pass(
    kln_vis_items: Sequence[KilnBayCatalogItem],
    kln_qterms: Sequence[str],
    kln_tzone: str,
    kln_bscale: float,
    kln_sscale: float,
    kln_tier: int,
    kln_substitute: bool = False,
    kln_supply_tier: str = "",
    kln_requested_zone: str = "",
) -> List[KilnBayRecallHit]:
    kln_pool = _kln_zone_pool(kln_vis_items, kln_tzone)
    if not kln_pool:
        return []
    kln_bmap, kln_mmap = kln_bm25_scores(kln_pool, kln_qterms, kln_bscale=kln_bscale)
    if not kln_bmap:
        return []
    kln_smap: Dict[str, float] = {}
    kln_nmap: Dict[str, str] = {}
    for kiln_slot in kln_pool:
        if kiln_slot.kiln_id in kln_bmap:
            kln_sv, kln_nt = kln_secondary_channel_score(kiln_slot, kln_qterms, kln_tzone, kln_sscale=kln_sscale)
            kln_smap[kiln_slot.kiln_id] = kln_sv
            kln_nmap[kiln_slot.kiln_id] = kln_nt

    kln_bord = sorted(kln_bmap, key=lambda iid: (-kln_bmap[iid], iid))
    kln_sord = sorted(kln_smap, key=lambda iid: (-kln_smap[iid], iid))
    kln_brk = {iid: idx + 1 for idx, iid in enumerate(kln_bord)}
    kln_srk = {iid: idx + 1 for idx, iid in enumerate(kln_sord)}
    kln_imap = {it.kiln_id: it for it in kln_pool}

    kln_out: List[KilnBayRecallHit] = []
    for kln_iid in kln_bord:
        kln_ra = kln_brk[kln_iid]
        kln_rb = kln_srk.get(kln_iid, len(kln_sord) + 1)
        kln_rrf = (1.0 / (60.0 + kln_ra)) + (1.0 / (60.0 + kln_rb))
        kln_iw = kln_ips_weight(kln_imap[kln_iid].kilnbay_exp_pos)
        kln_fused = kln_rrf * (0.85 + 0.15 * kln_iw)
        if kln_substitute:
            kln_fused *= KLN_SUBSTITUTE_PENALTY
        kln_out.append(
            KilnBayRecallHit(
                kiln_id=kln_iid,
                kln_bm25=kln_bmap[kln_iid],
                kln_sec_raw=kln_smap.get(kln_iid, 0.0),
                kln_rrf=kln_fused,
                kln_ips=kln_iw,
                kln_matched=kln_mmap.get(kln_iid, ()),
                kln_ch_note=kln_nmap.get(kln_iid, "kln_neutral_substitute" if kln_substitute else "kln_rrf"),
                kln_tier=kln_tier,
                kln_substitute=kln_substitute,
                kln_requested_zone=kln_requested_zone,
                kln_supply_tier=kln_supply_tier,
            )
        )
    kln_out.sort(key=lambda h: (-h.kln_rrf, h.kiln_id))
    return kln_out


def _kln_supply_fallback_hits(
    kln_pool: Sequence[KilnBayCatalogItem],
    kln_tier: int,
    kln_channel_note: str,
    kln_substitute: bool,
    kln_supply_tier: str,
    kln_requested_zone: str,
) -> List[KilnBayRecallHit]:
    """文本相关性无命中时，按确定性秩把可见供给窑位兜底为可约结果（不做跨气氛放宽）。"""
    kln_ord = sorted(kln_pool, key=lambda it: it.kiln_id)
    kln_out: List[KilnBayRecallHit] = []
    for kln_idx, kiln_slot in enumerate(kln_ord, start=1):
        kln_iw = kln_ips_weight(kiln_slot.kilnbay_exp_pos)
        kln_rrf = (1.0 / (60.0 + kln_idx)) * (0.85 + 0.15 * kln_iw)
        if kln_substitute:
            kln_rrf *= KLN_SUBSTITUTE_PENALTY
        kln_out.append(
            KilnBayRecallHit(
                kiln_id=kiln_slot.kiln_id,
                kln_bm25=0.0,
                kln_sec_raw=0.0,
                kln_rrf=kln_rrf,
                kln_ips=kln_iw,
                kln_matched=(),
                kln_ch_note=kln_channel_note,
                kln_tier=kln_tier,
                kln_substitute=kln_substitute,
                kln_requested_zone=kln_requested_zone,
                kln_supply_tier=kln_supply_tier,
            )
        )
    kln_out.sort(key=lambda h: (-h.kln_rrf, h.kiln_id))
    return kln_out


def kln_execute_recall(
    kln_vis_items: Sequence[KilnBayCatalogItem],
    kln_qterms: Sequence[str],
    kln_tzone: str = "",
    kln_all_masked: bool = False,
    kln_mreason: str = "",
    kln_bscale: float = 1.0,
    kln_sscale: float = 1.0,
    kln_urgent: bool = False,
) -> KilnBayRecallResult:
    if kln_all_masked:
        return KilnBayRecallResult(
            kln_status=kln_mreason or "KLN_ALL_MASKED",
            kln_tier_used=0,
            kln_trace=("kln:all_candidates_masked",),
            kln_hits=(),
            kln_requested_zone=kln_tzone,
        )
    if not kln_vis_items:
        return KilnBayRecallResult(
            kln_status="KLN_CORPUS_EMPTY",
            kln_tier_used=0,
            kln_trace=("kln:visible_corpus_empty",),
            kln_hits=(),
            kln_requested_zone=kln_tzone,
        )

    kln_zone = (kln_tzone or "").strip()

    # 未指定气氛分区：维持全局双路召回，不引入任何气氛代用。
    if not kln_zone:
        kln_trc: List[str] = ["kln:tier0_strict_visible_recall"]
        kln_rhits = _kln_dual_pass(kln_vis_items, kln_qterms, "", kln_bscale, kln_sscale, kln_tier=0)
        if not kln_rhits:
            kln_trc.append("kln:zero_relevant_hits")
            return KilnBayRecallResult(
                kln_status="KLN_ZERO_RELEVANT_HITS",
                kln_tier_used=0,
                kln_trace=tuple(kln_trc),
                kln_hits=(),
            )
        return KilnBayRecallResult(
            kln_status="KLN_OK",
            kln_tier_used=0,
            kln_trace=tuple(kln_trc),
            kln_hits=tuple(kln_rhits),
            kln_requested_zone="",
            kln_same_zone_supply=len(kln_vis_items),
        )

    # 指定了目标烧成气氛：先在同气氛可见供给内召回，绝不跨到还原/氧化另一气氛。
    kln_same_pool = _kln_zone_pool(kln_vis_items, kln_zone)
    kln_neutral_pool = _kln_zone_pool(kln_vis_items, KLN_NEUTRAL_ZONE)
    kln_trace = ["kln:tier0_strict_atmosphere_recall"]

    # 同气氛尚有可见供给：任何情况下都不得把订单引去改烧别的气氛（防过早放宽）。
    if kln_same_pool:
        kln_rhits = _kln_dual_pass(
            kln_vis_items, kln_qterms, kln_zone, kln_bscale, kln_sscale,
            kln_tier=0, kln_substitute=False, kln_supply_tier="same_atmosphere",
            kln_requested_zone=kln_zone,
        )
        if kln_rhits:
            return KilnBayRecallResult(
                kln_status="KLN_OK",
                kln_tier_used=0,
                kln_trace=tuple(kln_trace),
                kln_hits=tuple(kln_rhits),
                kln_requested_zone=kln_zone,
                kln_same_zone_supply=len(kln_same_pool),
                kln_substitute_supply=len(kln_neutral_pool),
            )
        # 文本未命中但同气氛供给仍在：仅在同气氛内兜底，保持原气氛，不放宽到其他气氛。
        kln_trace.append("kln:same_atmosphere_text_miss_supply_fallback")
        kln_fb = _kln_supply_fallback_hits(
            kln_same_pool, kln_tier=0, kln_channel_note="kln_same_atmosphere_supply_fallback",
            kln_substitute=False, kln_supply_tier="same_atmosphere", kln_requested_zone=kln_zone,
        )
        return KilnBayRecallResult(
            kln_status="KLN_OK",
            kln_tier_used=0,
            kln_trace=tuple(kln_trace),
            kln_hits=tuple(kln_fb),
            kln_requested_zone=kln_zone,
            kln_same_zone_supply=len(kln_same_pool),
            kln_substitute_supply=len(kln_neutral_pool),
        )

    # 同气氛可见供给已耗尽。还原焰/氧化焰互斥，不能互代；仅中性焰试釉小窑可代用。
    kln_trace.append("kln:same_atmosphere_supply_exhausted")
    if kln_zone not in KLN_FLAME_ZONES:
        kln_trace.append("kln:no_substitution_for_non_flame_atmosphere")
        return KilnBayRecallResult(
            kln_status="KLN_ZERO_RELEVANT_HITS",
            kln_tier_used=0,
            kln_trace=tuple(kln_trace),
            kln_hits=(),
            kln_requested_zone=kln_zone,
            kln_same_zone_supply=0,
            kln_substitute_supply=len(kln_neutral_pool),
        )
    if not kln_neutral_pool:
        kln_trace.append("kln:no_neutral_trial_kiln_available")
        return KilnBayRecallResult(
            kln_status="KLN_ZERO_RELEVANT_HITS",
            kln_tier_used=0,
            kln_trace=tuple(kln_trace),
            kln_hits=(),
            kln_requested_zone=kln_zone,
            kln_same_zone_supply=0,
            kln_substitute_supply=0,
        )
    if not kln_urgent:
        kln_trace.append("kln:neutral_trial_available_but_not_urgent")
        return KilnBayRecallResult(
            kln_status="KLN_NEUTRAL_TRIAL_AVAILABLE_NOT_URGENT",
            kln_tier_used=0,
            kln_trace=tuple(kln_trace),
            kln_hits=(),
            kln_requested_zone=kln_zone,
            kln_same_zone_supply=0,
            kln_substitute_supply=len(kln_neutral_pool),
        )

    # 急单且同气氛供给耗尽：放宽到中性焰试釉小窑，标明代用并在融合分上降权。
    kln_trace.append("kln:tier1_neutral_trial_glaze_substitution")
    kln_sub = _kln_dual_pass(
        kln_vis_items, kln_qterms, KLN_NEUTRAL_ZONE, kln_bscale, kln_sscale,
        kln_tier=1, kln_substitute=True, kln_supply_tier="neutral_trial_glaze",
        kln_requested_zone=kln_zone,
    )
    if not kln_sub:
        kln_sub = _kln_supply_fallback_hits(
            kln_neutral_pool, kln_tier=1, kln_channel_note="kln_neutral_substitute",
            kln_substitute=True, kln_supply_tier="neutral_trial_glaze", kln_requested_zone=kln_zone,
        )
    return KilnBayRecallResult(
        kln_status="KLN_NEUTRAL_TRIAL_GLAZE",
        kln_tier_used=1,
        kln_trace=tuple(kln_trace),
        kln_hits=tuple(kln_sub),
        kln_requested_zone=kln_zone,
        kln_same_zone_supply=0,
        kln_substitute_supply=len(kln_neutral_pool),
    )

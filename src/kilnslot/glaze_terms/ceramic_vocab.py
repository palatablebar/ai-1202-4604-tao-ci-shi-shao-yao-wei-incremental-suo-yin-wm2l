import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from kilnslot.glaze_terms.contracts import (
    KilnBayOverlapWarning,
    KilnBayTermRule,
    KilnBayTokenSpan,
)

_KLN_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")


def kln_project_nfkc_offsets(kilnbay_query: str) -> Tuple[List[Tuple[int, int]], str, List[str]]:
    kln_spans: List[Tuple[int, int]] = []
    kln_chars: List[str] = []
    kln_pos = 0
    kln_len = len(kilnbay_query)
    while kln_pos < kln_len:
        kln_end = kln_pos + 1
        while kln_end < kln_len and unicodedata.combining(kilnbay_query[kln_end]):
            kln_end += 1
        kln_cluster = kilnbay_query[kln_pos:kln_end]
        kln_nfkc = unicodedata.normalize("NFKC", kln_cluster)
        kln_bare = "".join(ch for ch in kln_nfkc if not unicodedata.combining(ch))
        kln_low = kln_bare.lower()
        for kln_ch in kln_low:
            kln_chars.append(kln_ch)
            kln_spans.append((kln_pos, kln_end))
        kln_pos = kln_end
    return kln_spans, "".join(kln_chars), kln_chars


def kln_detect_rule_overlaps(kln_rules: Sequence[KilnBayTermRule]) -> List[KilnBayOverlapWarning]:
    kln_grouped: Dict[str, List[KilnBayTermRule]] = {}
    for kln_rule in kln_rules:
        _, kln_k, _ = kln_project_nfkc_offsets(kln_rule.kln_alias_src)
        kln_grouped.setdefault(kln_k.strip(), []).append(kln_rule)
    kln_warns: List[KilnBayOverlapWarning] = []
    for kln_src in sorted(kln_grouped):
        kln_ord = sorted(kln_grouped[kln_src], key=lambda r: (r.kln_eff_start, r.kln_eff_end, r.kln_rule_id))
        for kln_i in range(len(kln_ord)):
            kln_l = kln_ord[kln_i]
            for kln_j in range(kln_i + 1, len(kln_ord)):
                kln_r = kln_ord[kln_j]
                if kln_r.kln_eff_start < kln_l.kln_eff_end and kln_l.kln_eff_start < kln_r.kln_eff_end:
                    if kln_l.kln_canon_dst != kln_r.kln_canon_dst:
                        kln_warns.append(
                            KilnBayOverlapWarning(
                                kln_alias_src=kln_src,
                                kln_first_rule=kln_l.kln_rule_id,
                                kln_second_rule=kln_r.kln_rule_id,
                                kln_ov_start=max(kln_l.kln_eff_start, kln_r.kln_eff_start),
                                kln_ov_end=min(kln_l.kln_eff_end, kln_r.kln_eff_end),
                            )
                        )
    return kln_warns


def kln_build_equivalence_classes(kln_rules: Sequence[KilnBayTermRule]) -> Dict[str, Tuple[str, ...]]:
    kln_parent: Dict[str, str] = {}

    def kln_find(kln_node: str) -> str:
        while kln_parent[kln_node] != kln_node:
            kln_parent[kln_node] = kln_parent[kln_parent[kln_node]]
            kln_node = kln_parent[kln_node]
        return kln_node

    def kln_unite(kln_a: str, kln_b: str) -> None:
        kln_parent.setdefault(kln_a, kln_a)
        kln_parent.setdefault(kln_b, kln_b)
        kln_ra, kln_rb = kln_find(kln_a), kln_find(kln_b)
        if kln_ra != kln_rb:
            if kln_ra < kln_rb:
                kln_parent[kln_rb] = kln_ra
            else:
                kln_parent[kln_ra] = kln_rb

    for kln_rule in sorted(kln_rules, key=lambda r: r.kln_rule_id):
        _, kln_sn, _ = kln_project_nfkc_offsets(kln_rule.kln_alias_src)
        _, kln_cn, _ = kln_project_nfkc_offsets(kln_rule.kln_canon_dst)
        kln_sc, kln_cc = kln_sn.strip(), kln_cn.strip()
        if kln_sc and kln_cc:
            kln_unite(kln_sc, kln_cc)
            if kln_rule.kln_equiv_grp:
                kln_unite(kln_rule.kln_equiv_grp.lower(), kln_cc)

    kln_buckets: Dict[str, List[str]] = {}
    for kln_node in sorted(kln_parent):
        kln_buckets.setdefault(kln_find(kln_node), []).append(kln_node)
    kln_classes: Dict[str, Tuple[str, ...]] = {}
    for kln_members in kln_buckets.values():
        kln_sorted_m = tuple(sorted(set(kln_members)))
        kln_classes[kln_sorted_m[0]] = kln_sorted_m
    return kln_classes


def kln_select_best_rules(kln_rules: Sequence[KilnBayTermRule], kln_at: str) -> Dict[str, KilnBayTermRule]:
    kln_active: Dict[str, List[KilnBayTermRule]] = {}
    for kln_rule in kln_rules:
        if kln_rule.kln_eff_start <= kln_at < kln_rule.kln_eff_end:
            _, kln_ns, _ = kln_project_nfkc_offsets(kln_rule.kln_alias_src)
            kln_key = kln_ns.strip()
            if kln_key:
                kln_active.setdefault(kln_key, []).append(kln_rule)
    kln_chosen: Dict[str, KilnBayTermRule] = {}
    for kln_key, kln_cands in kln_active.items():
        kln_ranked = sorted(kln_cands, key=lambda r: (-r.kln_rule_prio, r.kln_rule_id))
        kln_chosen[kln_key] = kln_ranked[0]
    return kln_chosen


def kln_rewrite_with_spans(
    kilnbay_query: str,
    kln_active_map: Dict[str, KilnBayTermRule],
) -> Tuple[str, str, List[KilnBayTokenSpan], List[str]]:
    kln_cspans, kln_norm_txt, _ = kln_project_nfkc_offsets(kilnbay_query)
    kln_tok_spans: List[KilnBayTokenSpan] = []
    kln_parts: List[str] = []
    kln_exp: List[str] = []
    kln_seen = set()

    for kln_m in _KLN_TOKEN_RE.finditer(kln_norm_txt):
        kln_ns, kln_ne = kln_m.start(), kln_m.end()
        if kln_ns >= len(kln_cspans) or kln_ne - 1 >= len(kln_cspans):
            continue
        kln_os = kln_cspans[kln_ns][0]
        kln_oe = kln_cspans[kln_ne - 1][1]
        kln_surf = kilnbay_query[kln_os:kln_oe]
        kln_tn = kln_m.group(0)
        kln_hit_rule = kln_active_map.get(kln_tn)
        if kln_hit_rule is None:
            for kln_sk in sorted(kln_active_map, key=lambda k: (-len(k), k)):
                if kln_sk in kln_tn:
                    kln_hit_rule = kln_active_map[kln_sk]
                    break
        if kln_hit_rule is not None:
            _, kln_cn, _ = kln_project_nfkc_offsets(kln_hit_rule.kln_canon_dst)
            kln_rw = kln_cn.strip()
            kln_rid = kln_hit_rule.kln_rule_id
        else:
            kln_rw = kln_tn
            kln_rid = ""
        kln_tok_spans.append(
            KilnBayTokenSpan(
                kln_surface=kln_surf,
                kln_normalized=kln_tn,
                kln_orig_start=kln_os,
                kln_orig_end=kln_oe,
                kln_rewritten=kln_rw,
                kln_rule_id=kln_rid,
            )
        )
        kln_parts.append(kln_rw)
        for kln_w in kln_rw.split():
            if kln_w and kln_w not in kln_seen:
                kln_seen.add(kln_w)
                kln_exp.append(kln_w)
        if kln_tn and kln_tn not in kln_seen:
            kln_seen.add(kln_tn)
            kln_exp.append(kln_tn)

    return kln_norm_txt, " ".join(kln_parts), kln_tok_spans, kln_exp


def kln_merge_dialog_context(kln_cur_terms: List[str], kln_history: List[str]) -> Tuple[str, ...]:
    kln_extra: List[str] = []
    for kln_hint in kln_history[:2]:
        kln_clean = kln_hint.strip()
        if kln_clean and kln_clean not in kln_cur_terms:
            kln_extra.append(kln_clean)
    return tuple(kln_extra)


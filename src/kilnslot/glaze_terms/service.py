import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from kilnslot.glaze_terms.contracts import KilnBayParsedQuery, KilnBayTermRule
from kilnslot.glaze_terms.ceramic_vocab import (
    kln_build_equivalence_classes,
    kln_detect_rule_overlaps,
    kln_merge_dialog_context,
    kln_rewrite_with_spans,
    kln_select_best_rules,
)


class KilnBayLexiconService:
    def __init__(self, kln_conn: sqlite3.Connection) -> None:
        self._kln_conn = kln_conn

    def current_kln_lex_gen(self) -> int:
        kln_row = self._kln_conn.execute(
            "SELECT kln_generation FROM kln_edition_ledger WHERE kln_domain_slot = ?",
            ("lexicon",),
        ).fetchone()
        return int(kln_row[0]) if kln_row else 1

    def list_kln_rules(self) -> List[KilnBayTermRule]:
        kln_rows = self._kln_conn.execute(
            "SELECT kln_rule_id, kln_alias_src, kln_canon_dst, kln_rule_prio, kln_equiv_grp, kln_eff_start, kln_eff_end "
            "FROM kln_lexicon_rules ORDER BY kln_rule_prio DESC, kln_rule_id ASC"
        ).fetchall()
        return [
            KilnBayTermRule(
                kln_rule_id=r[0],
                kln_alias_src=r[1],
                kln_canon_dst=r[2],
                kln_rule_prio=int(r[3]),
                kln_equiv_grp=r[4],
                kln_eff_start=r[5],
                kln_eff_end=r[6],
            )
            for r in kln_rows
        ]

    def upsert_kln_rule(self, kln_payload: Dict[str, Any], kln_at: str) -> Dict[str, Any]:
        kln_rid = str(kln_payload.get("rule_id", "")).strip()
        kln_src = str(kln_payload.get("source", kln_payload.get("source_phrase", ""))).strip()
        kln_dst = str(kln_payload.get("canonical", kln_payload.get("canonical_phrase", ""))).strip()
        if not kln_rid or not kln_src or not kln_dst:
            raise ValueError("KLN_INVALID_LEXICON_RULE")
        kln_prio = int(kln_payload.get("priority", 10))
        kln_grp = str(kln_payload.get("equiv_group", "")).strip()
        kln_es = str(kln_payload.get("eff_start", "2026-01-01T00:00:00Z")).strip()
        kln_ee = str(kln_payload.get("eff_end", "2027-01-01T00:00:00Z")).strip()
        if kln_ee <= kln_es:
            raise ValueError("KLN_INVALID_EFFECTIVE_WINDOW")
        with self._kln_conn:
            self._kln_conn.execute(
                "INSERT INTO kln_lexicon_rules "
                "(kln_rule_id, kln_alias_src, kln_canon_dst, kln_rule_prio, kln_equiv_grp, kln_eff_start, kln_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(kln_rule_id) DO UPDATE SET "
                "kln_alias_src=excluded.kln_alias_src, kln_canon_dst=excluded.kln_canon_dst, "
                "kln_rule_prio=excluded.kln_rule_prio, kln_equiv_grp=excluded.kln_equiv_grp, "
                "kln_eff_start=excluded.kln_eff_start, kln_eff_end=excluded.kln_eff_end",
                (kln_rid, kln_src, kln_dst, kln_prio, kln_grp, kln_es, kln_ee),
            )
            self._kln_conn.execute(
                "UPDATE kln_edition_ledger SET kln_generation = kln_generation + 1, kln_updated_at = ? WHERE kln_domain_slot = ?",
                (kln_at, "lexicon"),
            )
        kln_gen = self.current_kln_lex_gen()
        kln_ovs = kln_detect_rule_overlaps(self.list_kln_rules())
        return {
            "rule_id": kln_rid,
            "lexicon_generation": kln_gen,
            "overlap_count": len(kln_ovs),
            "overlaps": [o.serialize_kln_overlap() for o in kln_ovs],
        }

    def parse_kln_request(
        self,
        kilnbay_query: str,
        kln_at: str,
        kln_history: Optional[Sequence[str]] = None,
    ) -> KilnBayParsedQuery:
        kln_rules = self.list_kln_rules()
        kln_amap = kln_select_best_rules(kln_rules, kln_at)
        kln_ntxt, kln_rtxt, kln_sp, kln_exp = kln_rewrite_with_spans(kilnbay_query, kln_amap)
        kln_carry = kln_merge_dialog_context(kln_exp, list(kln_history or ()))
        for kln_ct in kln_carry:
            if kln_ct not in kln_exp:
                kln_exp.append(kln_ct)
        kln_eq = kln_build_equivalence_classes(kln_rules)
        kln_ovs = kln_detect_rule_overlaps(kln_rules)
        return KilnBayParsedQuery(
            kilnbay_query=kilnbay_query,
            kln_norm_query=kln_ntxt,
            kln_rewritten_query=kln_rtxt,
            kln_lex_gen=self.current_kln_lex_gen(),
            kln_spans=tuple(kln_sp),
            kln_terms=tuple(kln_exp),
            kln_equiv_map=kln_eq,
            kln_overlaps=tuple(kln_ovs),
            kln_carryover=kln_carry,
        )

from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class KilnBayTermRule:
    kln_rule_id: str
    kln_alias_src: str
    kln_canon_dst: str
    kln_rule_prio: int
    kln_equiv_grp: str
    kln_eff_start: str
    kln_eff_end: str

    def serialize_kln_rule(self) -> Dict[str, Any]:
        return {
            "rule_id": self.kln_rule_id,
            "source_phrase": self.kln_alias_src,
            "canonical_phrase": self.kln_canon_dst,
            "priority": self.kln_rule_prio,
            "equiv_group": self.kln_equiv_grp,
            "eff_start": self.kln_eff_start,
            "eff_end": self.kln_eff_end,
        }


@dataclass(frozen=True)
class KilnBayTokenSpan:
    kln_surface: str
    kln_normalized: str
    kln_orig_start: int
    kln_orig_end: int
    kln_rewritten: str
    kln_rule_id: str = ""

    def serialize_kln_span(self) -> Dict[str, Any]:
        return {
            "surface": self.kln_surface,
            "normalized": self.kln_normalized,
            "orig_start": self.kln_orig_start,
            "orig_end": self.kln_orig_end,
            "rewritten": self.kln_rewritten,
            "rule_id": self.kln_rule_id,
        }


@dataclass(frozen=True)
class KilnBayOverlapWarning:
    kln_alias_src: str
    kln_first_rule: str
    kln_second_rule: str
    kln_ov_start: str
    kln_ov_end: str

    def serialize_kln_overlap(self) -> Dict[str, Any]:
        return {
            "source_phrase": self.kln_alias_src,
            "first_rule_id": self.kln_first_rule,
            "second_rule_id": self.kln_second_rule,
            "overlap_start": self.kln_ov_start,
            "overlap_end": self.kln_ov_end,
        }


@dataclass(frozen=True)
class KilnBayParsedQuery:
    kilnbay_query: str
    kln_norm_query: str
    kln_rewritten_query: str
    kln_lex_gen: int
    kln_spans: Tuple[KilnBayTokenSpan, ...] = field(default_factory=tuple)
    kln_terms: Tuple[str, ...] = field(default_factory=tuple)
    kln_equiv_map: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    kln_overlaps: Tuple[KilnBayOverlapWarning, ...] = field(default_factory=tuple)
    kln_carryover: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_kln_query(self) -> Dict[str, Any]:
        return {
            "raw_text": self.kilnbay_query,
            "normalized_text": self.kln_norm_query,
            "rewritten_text": self.kln_rewritten_query,
            "lexicon_generation": self.kln_lex_gen,
            "spans": [sp.serialize_kln_span() for sp in self.kln_spans],
            "expanded_terms": list(self.kln_terms),
            "equivalence_classes": {k: list(v) for k, v in self.kln_equiv_map.items()},
            "overlaps": [ow.serialize_kln_overlap() for ow in self.kln_overlaps],
            "context_carryover": list(self.kln_carryover),
        }

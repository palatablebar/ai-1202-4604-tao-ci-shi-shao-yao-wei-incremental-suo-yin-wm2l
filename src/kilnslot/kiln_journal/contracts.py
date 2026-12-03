from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class KilnBayEditionVector:
    kln_lex_g: int
    kln_cat_g: int
    kln_res_g: int
    kln_tel_g: int

    def serialize_kln_editions(self) -> Dict[str, int]:
        return {
            "lexicon": self.kln_lex_g,
            "catalog": self.kln_cat_g,
            "restriction": self.kln_res_g,
            "telemetry": self.kln_tel_g,
        }


@dataclass(frozen=True)
class FiringJournal:
    kln_receipt_id: str
    kln_issued_at: str
    kln_query_text: str
    kln_outcome_code: str
    kln_editions: KilnBayEditionVector
    kln_edition_digest: str
    kln_item_ids: Tuple[str, ...] = field(default_factory=tuple)
    kln_feedback_cnt: int = 0

    def serialize_kln_receipt(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.kln_receipt_id,
            "issued_at": self.kln_issued_at,
            "query_text": self.kln_query_text,
            "outcome_code": self.kln_outcome_code,
            "editions": self.kln_editions.serialize_kln_editions(),
            "edition_digest": self.kln_edition_digest,
            "item_ids": list(self.kln_item_ids),
            "feedback_count": self.kln_feedback_cnt,
        }


@dataclass(frozen=True)
class KilnBayReceiptCheck:
    kln_receipt_id: str
    kln_valid: bool
    kln_block_reason: str
    kln_mismatched: Tuple[str, ...] = field(default_factory=tuple)
    kln_bound_ed: Dict[str, int] = field(default_factory=dict)
    kln_live_ed: Dict[str, int] = field(default_factory=dict)

    def serialize_kln_check(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.kln_receipt_id,
            "valid": self.kln_valid,
            "reason_code": self.kln_block_reason,
            "mismatched_slots": list(self.kln_mismatched),
            "bound_editions": dict(self.kln_bound_ed),
            "live_editions": dict(self.kln_live_ed),
        }

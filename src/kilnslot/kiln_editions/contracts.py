from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class KilnBayCatalogItem:
    kiln_id: str
    kilnbay_title: str
    atmosphere_type: str
    kilnbay_code: str
    kln_tags: Tuple[str, ...]
    peak_temp_c: float
    kln_base_score: float
    kilnbay_exp_pos: int
    kilnbay_is_new: bool
    kln_win_start: str
    kln_win_end: str
    kln_meta: Dict[str, Any] = field(default_factory=dict)

    def serialize_kln_item(self) -> Dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "title": self.kilnbay_title,
            "atmosphere_type": self.atmosphere_type,
            "spec_code": self.kilnbay_code,
            "tags": list(self.kln_tags),
            "peak_temp_c": self.peak_temp_c,
            "kln_base_score": self.kln_base_score,
            "exposure_pos": self.kilnbay_exp_pos,
            "is_new": self.kilnbay_is_new,
            "window_start": self.kln_win_start,
            "window_end": self.kln_win_end,
            "extra_meta": dict(self.kln_meta),
        }


@dataclass(frozen=True)
class KilnBayRejectedRow:
    kln_row_idx: int
    kln_cand_id: str
    kln_block_reason: str
    kln_detail: str

    def serialize_kln_rejected(self) -> Dict[str, Any]:
        return {
            "row_index": self.kln_row_idx,
            "candidate_id": self.kln_cand_id,
            "reason_code": self.kln_block_reason,
            "detail": self.kln_detail,
        }


@dataclass(frozen=True)
class KilnBayStageSummary:
    kln_batch_id: str
    kln_accepted_n: int
    kln_rejected_rows: Tuple[KilnBayRejectedRow, ...]

    def serialize_kln_stage(self) -> Dict[str, Any]:
        return {
            "batch_id": self.kln_batch_id,
            "accepted_count": self.kln_accepted_n,
            "rejected": [r.serialize_kln_rejected() for r in self.kln_rejected_rows],
        }


@dataclass(frozen=True)
class KilnBayEditionRecord:
    kln_generation: int
    kln_item_n: int
    kln_source_action: str
    kln_pub_at: str

    def serialize_kln_edition(self) -> Dict[str, Any]:
        return {
            "generation": self.kln_generation,
            "item_count": self.kln_item_n,
            "source_action": self.kln_source_action,
            "published_at": self.kln_pub_at,
        }

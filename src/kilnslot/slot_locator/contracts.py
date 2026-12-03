from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class KilnBayRecallHit:
    kiln_id: str
    kln_bm25: float
    kln_sec_raw: float
    kln_rrf: float
    kln_ips: float
    kln_matched: Tuple[str, ...]
    kln_ch_note: str
    kln_tier: int = 0

    def serialize_kln_hit(self) -> Dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "bm25_raw": round(self.kln_bm25, 6),
            "secondary_raw": round(self.kln_sec_raw, 6),
            "rrf_score": round(self.kln_rrf, 6),
            "ips_weight": round(self.kln_ips, 6),
            "matched_terms": list(self.kln_matched),
            "channel_note": self.kln_ch_note,
            "relaxation_tier": self.kln_tier,
        }


@dataclass(frozen=True)
class KilnBayRecallResult:
    kln_status: str
    kln_tier_used: int
    kln_trace: Tuple[str, ...] = field(default_factory=tuple)
    kln_hits: Tuple[KilnBayRecallHit, ...] = field(default_factory=tuple)

    def serialize_kln_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.kln_status,
            "relaxation_tier": self.kln_tier_used,
            "relaxation_trace": list(self.kln_trace),
            "hits": [h.serialize_kln_hit() for h in self.kln_hits],
        }

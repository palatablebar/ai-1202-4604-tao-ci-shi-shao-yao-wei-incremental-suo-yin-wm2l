from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class KilnBayRankedEntry:
    kiln_id: str
    kilnbay_title: str
    atmosphere_type: str
    kln_score: float
    kln_prob: float
    kln_sig_val: float
    kln_sig_src: str
    kln_fb_reason: str
    kln_dec_reason: str
    kln_ood: bool = False
    kln_exp_arm: str = ""
    kln_quote: str = ""
    kln_qstart: int = -1
    kln_qend: int = -1
    kln_members: Tuple[str, ...] = field(default_factory=tuple)
    kln_substitute: bool = False
    kln_substitution_kind: str = ""
    kln_requested_zone: str = ""

    def serialize_kln_entry(self) -> Dict[str, Any]:
        kln_out: Dict[str, Any] = {
            "kiln_id": self.kiln_id,
            "title": self.kilnbay_title,
            "atmosphere_type": self.atmosphere_type,
            "final_score": round(self.kln_score, 6),
            "calibrated_prob": round(self.kln_prob, 6),
            "signal": {
                "value": round(self.kln_sig_val, 6),
                "unit": "degC",
                "source": self.kln_sig_src,
                "fallback_reason": self.kln_fb_reason,
            },
            "decision_reason": self.kln_dec_reason,
            "ood_rejected": self.kln_ood,
            "substitute": self.kln_substitute,
            "substitution_kind": self.kln_substitution_kind,
            "requested_atmosphere": self.kln_requested_zone,
        }
        if self.kln_exp_arm:
            kln_out["assigned_arm"] = self.kln_exp_arm
        if self.kln_quote:
            kln_out["citation"] = {
                "quote": self.kln_quote,
                "start": self.kln_qstart,
                "end": self.kln_qend,
            }
        if self.kln_members:
            kln_out["cluster_members"] = list(self.kln_members)
        return kln_out


@dataclass(frozen=True)
class KilnBayRankingPlan:
    kln_outcome_code: str
    kln_entries: Tuple[KilnBayRankedEntry, ...] = field(default_factory=tuple)
    kln_quotas: Dict[str, int] = field(default_factory=dict)
    kln_exp_arm: str = ""
    kln_tripped: bool = False
    kln_trip_msg: str = ""
    kln_answer: str = ""

    def serialize_kln_plan(self) -> Dict[str, Any]:
        return {
            "outcome_code": self.kln_outcome_code,
            "available_kilns": [e.serialize_kln_entry() for e in self.kln_entries],
            "quota_allocation": dict(self.kln_quotas),
            "experiment_arm": self.kln_exp_arm,
            "breaker_tripped": self.kln_tripped,
            "breaker_reason": self.kln_trip_msg,
            "grounded_answer": self.kln_answer,
        }

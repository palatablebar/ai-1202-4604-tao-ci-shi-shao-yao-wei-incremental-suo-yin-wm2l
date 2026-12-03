from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class KilnBayRestrictionRule:
    kiln_id: str
    kln_block_reason: str
    kln_win_start: str
    kln_win_end: str
    kln_is_blocked: bool

    def serialize_kln_restriction(self) -> Dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "reason_code": self.kln_block_reason,
            "win_start": self.kln_win_start,
            "win_end": self.kln_win_end,
            "suspended": self.kln_is_blocked,
        }


@dataclass(frozen=True)
class KilnBayAccessGrant:
    kln_user_id: str
    kln_tenant: str
    kln_role: str
    kln_win_start: str
    kln_win_end: str
    kln_revoked: bool

    def serialize_kln_grant(self) -> Dict[str, Any]:
        return {
            "user_id": self.kln_user_id,
            "tenant": self.kln_tenant,
            "role": self.kln_role,
            "win_start": self.kln_win_start,
            "win_end": self.kln_win_end,
            "revoked": self.kln_revoked,
        }


@dataclass(frozen=True)
class KilnBayGateDecision:
    kiln_id: str
    kln_allowed: bool
    kln_block_reason: str

    def serialize_kln_decision(self) -> Dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "allowed": self.kln_allowed,
            "reason_code": self.kln_block_reason,
        }


@dataclass(frozen=True)
class KilnBayVisibilitySnapshot:
    kln_rest_gen: int
    kln_visible_ids: Tuple[str, ...] = field(default_factory=tuple)
    kln_blocked: Tuple[KilnBayGateDecision, ...] = field(default_factory=tuple)
    kln_all_masked: bool = False
    kln_mask_reason: str = ""

    def serialize_kln_visibility(self) -> Dict[str, Any]:
        return {
            "restriction_generation": self.kln_rest_gen,
            "visible_ids": list(self.kln_visible_ids),
            "blocked": [b.serialize_kln_decision() for b in self.kln_blocked],
            "all_masked": self.kln_all_masked,
            "mask_reason": self.kln_mask_reason,
        }

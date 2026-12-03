from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass(frozen=True)
class KilnBayTelemetryPoint:
    kiln_id: str
    kln_obs_val: float
    kln_obs_unit: str
    kln_schema_ver: str
    kln_sampled_at: str
    kln_arrived_at: str
    kln_exp_arm: str = ""
    kln_arm_impr: int = 0
    kln_arm_fail: int = 0

    def serialize_kln_point(self) -> Dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "raw_value": self.kln_obs_val,
            "unit": self.kln_obs_unit,
            "schema_ver": self.kln_schema_ver,
            "sampled_at": self.kln_sampled_at,
            "ingested_at": self.kln_arrived_at,
            "arm": self.kln_exp_arm,
            "exposures": self.kln_arm_impr,
            "failures": self.kln_arm_fail,
        }


@dataclass(frozen=True)
class KilnBayResolvedSignal:
    kiln_id: str
    kln_canon_val: float
    kln_obs_unit: str
    kln_zscore: float
    kln_src_kind: str
    kln_schema_ver: str
    kln_fb_reason: str = ""
    kln_decay: float = 1.0

    def serialize_kln_signal(self) -> Dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "canonical_value": round(self.kln_canon_val, 6),
            "unit": self.kln_obs_unit,
            "z_score": round(self.kln_zscore, 6),
            "source_kind": self.kln_src_kind,
            "schema_ver": self.kln_schema_ver,
            "fallback_reason": self.kln_fb_reason,
            "decay_factor": round(self.kln_decay, 6),
        }


@dataclass(frozen=True)
class KilnBayGuardrailSummary:
    kln_ctrl_n: int = 0
    kln_trt_n: int = 0
    kln_trt_fail: int = 0
    kln_chi2: float = 0.0
    kln_fail_rate: float = 0.0
    kln_breached: bool = False
    kln_breach_msg: str = ""

    def serialize_kln_guardrail(self) -> Dict[str, Any]:
        return {
            "control_exposures": self.kln_ctrl_n,
            "treatment_exposures": self.kln_trt_n,
            "treatment_failures": self.kln_trt_fail,
            "srm_chi2": round(self.kln_chi2, 6),
            "failure_rate": round(self.kln_fail_rate, 6),
            "breached": self.kln_breached,
            "breach_reason": self.kln_breach_msg,
        }


@dataclass(frozen=True)
class KilnBaySignalBundle:
    kln_tel_gen: int
    kln_active_schema: str
    kln_signals: Dict[str, KilnBayResolvedSignal] = field(default_factory=dict)
    kln_guardrail: KilnBayGuardrailSummary = field(default_factory=KilnBayGuardrailSummary)

    def serialize_kln_bundle(self) -> Dict[str, Any]:
        return {
            "telemetry_generation": self.kln_tel_gen,
            "active_schema": self.kln_active_schema,
            "signals": {k: v.serialize_kln_signal() for k, v in sorted(self.kln_signals.items())},
            "guardrail": self.kln_guardrail.serialize_kln_guardrail(),
        }

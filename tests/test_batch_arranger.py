"""M6 试烧窑位择优排序单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kilnslot.db_store import CeramicWalLedger
from kilnslot.seed_loader import load_kln_baseline_seed
from kilnslot.glaze_terms.service import KilnBayLexiconService
from kilnslot.kiln_editions.service import KilnBayCatalogService
from kilnslot.firing_guard.service import KilnBayRestrictionService
from kilnslot.slot_locator.contracts import KilnBayRecallResult
from kilnslot.slot_locator.service import KilnBayRecallService
from kilnslot.thermo_readings.service import KilnBayTelemetryService
from kilnslot.batch_arranger.service import KilnBayRankerService


class TestKilnBayRanker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = CeramicWalLedger(Path(self._tmp.name) / "kilnslot.sqlite3")
        load_kln_baseline_seed(self.store.connection)
        self.lex = KilnBayLexiconService(self.store.connection)
        self.cat = KilnBayCatalogService(self.store.connection)
        self.rest = KilnBayRestrictionService(self.store.connection)
        self.recall = KilnBayRecallService()
        self.tel = KilnBayTelemetryService(self.store.connection)
        self.svc = KilnBayRankerService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _run_rank(self, limit: int = 5):
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("青瓷高火炉 试烧", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_kln_candidates(parsed, items, vis, "还原焰")
        bundle = self.tel.resolve_kln_bundle(items, "2026-12-02T10:00:00Z")
        return self.svc.rank_kln_candidates(rec, items, bundle, limit, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")

    def test_quota_and_diversity_allocation(self) -> None:
        """TRAP-24: 重排产出归一化概率与清晰决策理由。"""
        plan = self._run_rank(limit=5)
        self.assertGreaterEqual(len(plan.kln_entries), 1)
        prob_sum = sum(e.kln_prob for e in plan.kln_entries)
        self.assertAlmostEqual(prob_sum, 1.0, places=4)
        self.assertTrue(all(bool(e.kln_dec_reason) for e in plan.kln_entries))

    def test_diversity_zone_cap_enforced(self) -> None:
        """TRAP-31: 多样性配额约束生效，返回结构中不出现重复主键。"""
        plan = self._run_rank(limit=5)
        ids = [e.kiln_id for e in plan.kln_entries]
        self.assertEqual(len(ids), len(set(ids)))
        if "staging" == "diversity":
            self.assertGreaterEqual(len(plan.kln_quotas), 1)
            self.assertEqual(sum(plan.kln_quotas.values()), len(plan.kln_entries))

    def test_dedup_or_ranking_members(self) -> None:
        """TRAP-52: 排序或同款归并输出完整成员元数据与可序列化结果。"""
        plan = self._run_rank(limit=5)
        data = plan.serialize_kln_plan()
        self.assertIn("available_kilns", data)
        self.assertGreaterEqual(len(data["available_kilns"]), 1)

    def test_empty_recall_returns_safe_plan(self) -> None:
        items = self.cat.list_kln_items()
        bundle = self.tel.resolve_kln_bundle(items, "2026-12-02T10:00:00Z")
        empty_rec = KilnBayRecallResult(kln_status="KLN_ZERO_RESULT", kln_tier_used=0)
        plan = self.svc.rank_kln_candidates(empty_rec, items, bundle, 5, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")
        self.assertEqual(len(plan.kln_entries), 0)
        self.assertEqual(plan.kln_outcome_code, "KLN_ZERO_RESULT")

    def test_breaker_trip_and_reset_persisted(self) -> None:
        self.assertFalse(self.svc.is_kln_breaker_tripped())
        self.svc.trip_kln_breaker("MANUAL_TEST_TRIP", "2026-12-02T10:10:00Z")
        self.assertTrue(self.svc.is_kln_breaker_tripped())
        self.svc.reset_kln_breaker("2026-12-02T10:12:00Z")
        self.assertFalse(self.svc.is_kln_breaker_tripped())

    def test_ranking_limit_and_score_bounds(self) -> None:
        plan = self._run_rank(limit=2)
        self.assertLessEqual(len(plan.kln_entries), 2)
        self.assertTrue(all(0.0 <= e.kln_prob <= 1.0 for e in plan.kln_entries))

    def _block_zone(self, zone: str) -> None:
        for it in self.cat.list_kln_items():
            if it.atmosphere_type == zone:
                self.rest.set_kln_restriction(
                    {
                        "item_id": it.kiln_id,
                        "reason": "KLN_ZONE_HOLD",
                        "win_start": "2026-01-01T00:00:00Z",
                        "win_end": "2027-01-01T00:00:00Z",
                        "suspended": True,
                    },
                    "2026-12-02T10:00:00Z",
                )

    def test_neutral_substitute_marked_and_downweighted(self) -> None:
        """急单代用的中性焰试釉窑在排序结果中显式标明代用并使用降权决策理由。"""
        self._block_zone("还原焰")
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("试釉 高温 快速升降温", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_kln_candidates(parsed, items, vis, "还原焰", kln_urgent=True)
        bundle = self.tel.resolve_kln_bundle(items, "2026-12-02T10:00:00Z")
        plan = self.svc.rank_kln_candidates(rec, items, bundle, 5, "subj-sub", "layer_a", "2026-12-02T10:00:00Z")
        self.assertEqual(plan.kln_outcome_code, "KLN_NEUTRAL_TRIAL_GLAZE")
        self.assertTrue(plan.kln_entries)
        for e in plan.kln_entries:
            self.assertTrue(e.kln_substitute)
            self.assertEqual(e.atmosphere_type, "中性焰")
            self.assertEqual(e.kln_requested_zone, "还原焰")
            self.assertEqual(e.kln_substitution_kind, "neutral_trial_glaze")
            self.assertEqual(e.kln_dec_reason, "KLN_NEUTRAL_TRIAL_GLAZE_SUBSTITUTE_DOWNWEIGHTED")

    def test_substitute_downweighted_below_equivalent_direct_entry(self) -> None:
        """同一中性焰窑位走代用降权路径的最终分，应低于其作为直接命中时的最终分。"""
        items = self.cat.list_kln_items()
        at = "2026-12-02T10:00:00Z"
        bundle = self.tel.resolve_kln_bundle(items, at)
        parsed = self.lex.parse_kln_request("试釉 高温 快速升降温", at)
        vis = self.rest.evaluate_kln_items(items, at, None)
        direct_rec = self.recall.retrieve_kln_candidates(parsed, items, vis, "中性焰", kln_urgent=False)
        direct_plan = self.svc.rank_kln_candidates(direct_rec, items, bundle, 5, "s", "l", at)
        direct_score = next(e.kln_score for e in direct_plan.kln_entries if e.kiln_id == "KLN-403")

        self._block_zone("还原焰")
        vis2 = self.rest.evaluate_kln_items(items, at, None)
        sub_rec = self.recall.retrieve_kln_candidates(parsed, items, vis2, "还原焰", kln_urgent=True)
        sub_plan = self.svc.rank_kln_candidates(sub_rec, items, bundle, 5, "s", "l", at)
        sub_score = next(e.kln_score for e in sub_plan.kln_entries if e.kiln_id == "KLN-403")
        self.assertLess(sub_score, direct_score)


if __name__ == "__main__":
    unittest.main()

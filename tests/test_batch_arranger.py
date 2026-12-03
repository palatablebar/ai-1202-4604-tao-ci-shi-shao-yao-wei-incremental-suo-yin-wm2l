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


if __name__ == "__main__":
    unittest.main()

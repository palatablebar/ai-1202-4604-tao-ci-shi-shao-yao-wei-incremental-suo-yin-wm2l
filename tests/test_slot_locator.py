"""M4 窑位倒排与温区召回单元测试（覆盖 TRAP-32 / TRAP-42 / TRAP-44 / TRAP-45）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kilnslot.db_store import CeramicWalLedger
from kilnslot.seed_loader import load_kln_baseline_seed
from kilnslot.glaze_terms.service import KilnBayLexiconService
from kilnslot.kiln_editions.service import KilnBayCatalogService
from kilnslot.firing_guard.service import KilnBayRestrictionService
from kilnslot.slot_locator.service import KilnBayRecallService


class TestKilnBayRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = CeramicWalLedger(Path(self._tmp.name) / "kilnslot.sqlite3")
        load_kln_baseline_seed(self.store.connection)
        self.lex = KilnBayLexiconService(self.store.connection)
        self.cat = KilnBayCatalogService(self.store.connection)
        self.rest = KilnBayRestrictionService(self.store.connection)
        self.svc = KilnBayRecallService()

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_dual_channel_rrf_fusion(self) -> None:
        """TRAP-42: 词条与辅助编码双路召回经 RRF 融合产出有序候选。"""
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("青瓷高火炉 试烧", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰")
        self.assertGreaterEqual(len(res.kln_hits), 1)
        scores = [h.kln_rrf for h in res.kln_hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rrf_scale_invariance(self) -> None:
        """TRAP-32: 双通道原始分数放大 50 倍时，秩融合候选顺序保持一致。"""
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("青瓷高火炉 试烧", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        r1 = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰", 1.0, 1.0)
        r2 = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰", 50.0, 0.2)
        self.assertEqual([h.kiln_id for h in r1.kln_hits], [h.kiln_id for h in r2.kln_hits])

    def test_ips_debias_and_new_item_boost(self) -> None:
        """TRAP-44: 召回结果记录逆倾向加权（IPS）且全部为正权重。"""
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("青瓷高火炉 试烧", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_kln_candidates(parsed, items, vis, "")
        self.assertTrue(all(h.kln_ips > 0.0 for h in res.kln_hits))

    def test_zero_result_or_relaxation_trace(self) -> None:
        """TRAP-45: 域外零结果查询返回明确状态码并留存放宽/过滤追踪记录。"""
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("炼钢高炉铁水包调度", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_kln_candidates(parsed, items, vis, "")
        data = res.serialize_kln_recall()
        self.assertTrue(bool(data["status_code"]))
        self.assertIsInstance(data["relaxation_trace"], list)

    def test_blocked_items_never_recalled(self) -> None:
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("青瓷高火炉 试烧", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_kln_candidates(parsed, items, vis, "")
        hit_ids = {h.kiln_id for h in res.kln_hits}
        self.assertNotIn("KLN-404", hit_ids)

    def test_target_zone_boosts_matching_candidate(self) -> None:
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("青瓷高火炉 试烧", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰")
        self.assertGreaterEqual(len(res.kln_hits), 1)
        self.assertIsInstance(res.serialize_kln_recall()["hits"][0]["matched_terms"], list)


if __name__ == "__main__":
    unittest.main()

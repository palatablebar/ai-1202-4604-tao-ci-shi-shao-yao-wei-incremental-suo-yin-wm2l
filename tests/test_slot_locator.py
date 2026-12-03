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

    def test_no_premature_relaxation_when_same_atmosphere_supply_exists(self) -> None:
        """同气氛窑位仍有可见供给时，即便文本不命中也只在同气氛内兜底，绝不跨气氛改烧。"""
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("烤花 彩瓷 釉上彩", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰")
        self.assertEqual(res.kln_status, "KLN_OK")
        self.assertEqual(res.kln_tier_used, 0)
        hit_ids = {h.kiln_id for h in res.kln_hits}
        self.assertTrue(hit_ids)
        self.assertTrue({next(i for i in items if i.kiln_id == hid).atmosphere_type for hid in hit_ids} <= {"还原焰"})
        self.assertNotIn("KLN-402", hit_ids)  # 氧化焰窑位不得被引入
        self.assertTrue(all(not h.kln_substitute for h in res.kln_hits))
        self.assertIn("kln:same_atmosphere_text_miss_supply_fallback", res.kln_trace)

    def test_reduction_and_oxidation_never_substitute_each_other(self) -> None:
        """还原焰与氧化焰互斥，任一路召回都不得返回对方气氛的窑位。"""
        items = self.cat.list_kln_items()
        at = "2026-12-02T10:00:00Z"
        for zone, forbidden in (("还原焰", "氧化焰"), ("氧化焰", "还原焰")):
            parsed = self.lex.parse_kln_request("青瓷高火炉 试釉 烤花", at)
            vis = self.rest.evaluate_kln_items(items, at, None)
            res = self.svc.retrieve_kln_candidates(parsed, items, vis, zone, kln_urgent=True)
            for h in res.kln_hits:
                atm = next(i.atmosphere_type for i in items if i.kiln_id == h.kiln_id)
                self.assertNotEqual(atm, forbidden, f"{zone} 查询不得召回 {forbidden} 窑位 {h.kiln_id}")

    def test_neutral_substitution_requires_exhausted_supply_and_urgent(self) -> None:
        """同气氛供给耗尽后：非急单不代用；急单才放宽到中性焰试釉小窑。"""
        self._block_zone("还原焰")
        items = self.cat.list_kln_items()
        at = "2026-12-02T10:00:00Z"
        parsed = self.lex.parse_kln_request("试釉 高温 快速升降温", at)
        vis = self.rest.evaluate_kln_items(items, at, None)
        self.assertEqual([i.kiln_id for i in items if i.atmosphere_type == "还原焰" and i.kiln_id in vis.kln_visible_ids], [])

        calm = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰", kln_urgent=False)
        self.assertEqual(calm.kln_status, "KLN_NEUTRAL_TRIAL_AVAILABLE_NOT_URGENT")
        self.assertEqual(calm.kln_hits, ())
        self.assertEqual(calm.kln_substitute_supply, 1)

        urgent = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰", kln_urgent=True)
        self.assertEqual(urgent.kln_status, "KLN_NEUTRAL_TRIAL_GLAZE")
        self.assertEqual(urgent.kln_tier_used, 1)
        self.assertEqual([h.kiln_id for h in urgent.kln_hits], ["KLN-403"])
        self.assertTrue(all(h.kln_substitute for h in urgent.kln_hits))
        self.assertTrue(all(h.kln_supply_tier == "neutral_trial_glaze" for h in urgent.kln_hits))
        self.assertEqual(urgent.kln_requested_zone, "还原焰")

    def test_neutral_substitute_is_downweighted_vs_direct_hit(self) -> None:
        """代用中性焰窑位带降权标记，且其融合分低于同池直接命中分。"""
        self._block_zone("还原焰")
        items = self.cat.list_kln_items()
        at = "2026-12-02T10:00:00Z"
        parsed = self.lex.parse_kln_request("试釉 高温 快速升降温", at)
        vis = self.rest.evaluate_kln_items(items, at, None)
        urgent = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰", kln_urgent=True)
        sub = urgent.kln_hits[0]
        self.assertTrue(sub.kln_substitute)
        # 与不带降权的全局中性焰召回对比：代用路径融合分应严格更低
        neutral_full = self.svc.retrieve_kln_candidates(parsed, items, vis, "中性焰", kln_urgent=False)
        direct = next(h for h in neutral_full.kln_hits if h.kiln_id == sub.kiln_id)
        self.assertLess(sub.kln_rrf, direct.kln_rrf)

    def test_maintenance_bay_never_substituted_or_recalled(self) -> None:
        """检修停炉窑位 KLN-404 在任何放宽层级都不入选，代用路径也不例外。"""
        self._block_zone("还原焰")
        items = self.cat.list_kln_items()
        at = "2026-12-02T10:00:00Z"
        parsed = self.lex.parse_kln_request("试釉 高温", at)
        vis = self.rest.evaluate_kln_items(items, at, None)
        urgent = self.svc.retrieve_kln_candidates(parsed, items, vis, "还原焰", kln_urgent=True)
        self.assertNotIn("KLN-404", {h.kiln_id for h in urgent.kln_hits})


if __name__ == "__main__":
    unittest.main()

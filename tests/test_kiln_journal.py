"""M7 排窑回执与版本审计单元测试（覆盖 TRAP-26 / TRAP-35 / TRAP-53）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from kilnslot.db_store import CeramicWalLedger
from kilnslot.seed_loader import load_kln_baseline_seed
from kilnslot.glaze_terms.service import KilnBayLexiconService
from kilnslot.kiln_editions.service import KilnBayCatalogService
from kilnslot.firing_guard.service import KilnBayRestrictionService
from kilnslot.slot_locator.service import KilnBayRecallService
from kilnslot.thermo_readings.service import KilnBayTelemetryService
from kilnslot.batch_arranger.service import KilnBayRankerService
from kilnslot.kiln_journal.service import KilnBayAuditService, KilnBayStaleReceiptError


class TestKilnBayAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "kilnslot.sqlite3"
        self.store = CeramicWalLedger(self.db_path)
        load_kln_baseline_seed(self.store.connection)
        self.lex = KilnBayLexiconService(self.store.connection)
        self.cat = KilnBayCatalogService(self.store.connection)
        self.rest = KilnBayRestrictionService(self.store.connection)
        self.recall = KilnBayRecallService()
        self.tel = KilnBayTelemetryService(self.store.connection)
        self.ranker = KilnBayRankerService(self.store.connection)
        self.svc = KilnBayAuditService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _issue_sample(self, export_path: Path | None = None):
        items = self.cat.list_kln_items()
        parsed = self.lex.parse_kln_request("青瓷高火炉 试烧", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_kln_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_kln_candidates(parsed, items, vis, "还原焰")
        bundle = self.tel.resolve_kln_bundle(items, "2026-12-02T10:00:00Z")
        plan = self.ranker.rank_kln_candidates(rec, items, bundle, 5, "subj-audit", "layer_a", "2026-12-02T10:00:00Z")
        return self.svc.issue_kln_receipt(
            parsed, vis, plan, self.cat.current_kln_cat_gen(), bundle.kln_tel_gen, "2026-12-02T10:00:00Z", export_path
        )

    def test_atomic_receipt_export_and_reload(self) -> None:
        """TRAP-26: 原子 JSON 导出回执且重建数据库连接后可完整回读。"""
        out_file = Path(self._tmp.name) / "receipt_export.json"
        slip = self._issue_sample(export_path=out_file)
        self.assertTrue(out_file.is_file())
        exported = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(exported["receipt_id"], slip.kln_receipt_id)
        reopened = CeramicWalLedger(self.db_path)
        try:
            reloaded = KilnBayAuditService(reopened.connection).load_kln_receipt(slip.kln_receipt_id)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.kln_edition_digest, slip.kln_edition_digest)
        finally:
            reopened.close()

    def test_stale_receipt_rejected_after_mutation(self) -> None:
        """TRAP-35: 上游词典变更推进世代后，沿用旧回执提交反馈立即触发陈旧异常。"""
        slip = self._issue_sample()
        self.lex.upsert_kln_rule(
            {
                "rule_id": "L-MUT-01",
                "source": "变更验证词",
                "canonical": "新版标准词",
                "priority": 12,
                "equiv_group": "grp-mut",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        chk = self.svc.verify_kln_receipt(slip.kln_receipt_id)
        self.assertFalse(chk.kln_valid)
        self.assertIn("lexicon", chk.kln_mismatched)
        with self.assertRaises(KilnBayStaleReceiptError):
            self.svc.submit_kln_feedback(slip.kln_receipt_id, "stale-note", "2026-12-02T10:35:00Z")

    def test_edition_vector_propagation(self) -> None:
        """TRAP-53: 限制项更新推进 restriction 世代并反映在四维版本向量中。"""
        ed0 = self.svc.read_kln_editions()
        self.rest.set_kln_restriction(
            {
                "item_id": "KLN-401",
                "reason": "KLN_PROP_TEST",
                "win_start": "2026-05-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:20:00Z",
        )
        ed1 = self.svc.read_kln_editions()
        self.assertEqual(ed1.kln_res_g, ed0.kln_res_g + 1)

    def test_feedback_accepted_on_live_receipt(self) -> None:
        slip = self._issue_sample()
        res = self.svc.submit_kln_feedback(slip.kln_receipt_id, "confirm_ok", "2026-12-02T10:05:00Z")
        self.assertTrue(res["accepted"])
        self.assertEqual(res["feedback_count"], 1)

    def test_missing_receipt_returns_not_found(self) -> None:
        chk = self.svc.verify_kln_receipt("FIR-MISSING-000")
        self.assertFalse(chk.kln_valid)
        self.assertEqual(chk.kln_block_reason, "KLN_RECEIPT_NOT_FOUND")

    def test_receipt_digest_deterministic(self) -> None:
        s1 = self._issue_sample()
        s2 = self._issue_sample()
        self.assertEqual(s1.kln_edition_digest, s2.kln_edition_digest)
        self.assertEqual(s1.kln_receipt_id, s2.kln_receipt_id)


if __name__ == "__main__":
    unittest.main()

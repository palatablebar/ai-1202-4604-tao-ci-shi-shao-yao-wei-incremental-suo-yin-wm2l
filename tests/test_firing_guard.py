"""M3 停炉检修与温区准入单元测试（覆盖 TRAP-19 / TRAP-43）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kilnslot.db_store import CeramicWalLedger
from kilnslot.seed_loader import load_kln_baseline_seed
from kilnslot.kiln_editions.service import KilnBayCatalogService
from kilnslot.firing_guard.service import KilnBayRestrictionService


class TestKilnBayRestriction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = CeramicWalLedger(Path(self._tmp.name) / "kilnslot.sqlite3")
        load_kln_baseline_seed(self.store.connection)
        self.cat = KilnBayCatalogService(self.store.connection)
        self.svc = KilnBayRestrictionService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_half_open_window_boundary(self) -> None:
        """TRAP-19: 左闭右开有效窗 [start, end) 在起点生效、终点精确释放。"""
        self.svc.set_kln_restriction(
            {
                "item_id": "KLN-401",
                "reason": "KLN_WINDOW_TEST",
                "win_start": "2026-12-02T11:00:00Z",
                "win_end": "2026-12-02T12:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:50:00Z",
        )
        items = self.cat.list_kln_items()
        vis_start = self.svc.evaluate_kln_items(items, "2026-12-02T11:00:00Z", None)
        vis_end = self.svc.evaluate_kln_items(items, "2026-12-02T12:00:00Z", None)
        self.assertNotIn("KLN-401", vis_start.kln_visible_ids)
        self.assertIn("KLN-401", vis_end.kln_visible_ids)

    def test_restriction_survives_catalog_restore(self) -> None:
        """TRAP-43: 独立禁售约束不随目录回滚至旧世代而复活已禁售项。"""
        valid_rows = [{'item_id': 'KLN-406', 'title': '东窑区 1310度还原焰电窑位 夜间加开位', 'zone': '还原焰', 'code': 'EAST-R-NIGHT', 'tags': ['1310度还原焰电窑位', '青瓷', '夜烧', '试烧'], 'base_metric': 1310.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.cat.stage_kln_batch("b-r1", valid_rows, "2026-12-02T11:00:00Z")
        self.cat.publish_kln_batch("b-r1", 1, "2026-12-02T11:05:00Z")
        self.svc.set_kln_restriction(
            {
                "item_id": "KLN-401",
                "reason": "KLN_PERSISTENT_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:06:00Z",
        )
        self.cat.restore_kln_generation(1, 2, "2026-12-02T11:07:00Z")
        vis = self.svc.evaluate_kln_items(self.cat.list_kln_items(), "2026-12-02T11:08:00Z", None)
        self.assertNotIn("KLN-401", vis.kln_visible_ids)
        self.assertNotIn("KLN-404", vis.kln_visible_ids)

    def test_set_restriction_increments_generation(self) -> None:
        g0 = self.svc.current_kln_rest_gen()
        res = self.svc.set_kln_restriction(
            {
                "item_id": "KLN-401",
                "reason": "KLN_TEMP_BLOCK",
                "win_start": "2026-02-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:00:00Z",
        )
        self.assertEqual(res["restriction_generation"], g0 + 1)

    def test_release_restriction_restores_visibility(self) -> None:
        self.svc.set_kln_restriction(
            {
                "item_id": "KLN-404",
                "reason": "KLN_RELEASED",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": False,
            },
            "2026-12-02T10:00:00Z",
        )
        vis = self.svc.evaluate_kln_items(self.cat.list_kln_items(), "2026-12-02T10:10:00Z", None)
        self.assertIn("KLN-404", vis.kln_visible_ids)

    def test_grant_expiry_and_revocation(self) -> None:
        self.svc.upsert_kln_grant(
            {
                "user_id": "auditor-temp",
                "tenant": "default",
                "role": "reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "revoked": True,
            },
            "2026-12-02T10:00:00Z",
        )
        grant = self.svc.get_kln_grant("auditor-temp")
        self.assertIsNotNone(grant)
        vis = self.svc.evaluate_kln_items(self.cat.list_kln_items(), "2026-12-02T10:05:00Z", "auditor-temp")
        self.assertTrue(vis.kln_all_masked)
        self.assertEqual(len(vis.kln_visible_ids), 0)

    def test_invalid_restriction_window_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.set_kln_restriction(
                {
                    "item_id": "KLN-401",
                    "win_start": "2026-12-10T00:00:00Z",
                    "win_end": "2026-12-01T00:00:00Z",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()

"""端到端集成测试：覆盖 HTTP API、CLI 子命令、乐观锁、回滚、陈旧回执 409 与重启持久化。"""

from __future__ import annotations

import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, Tuple

from kilnslot.cli import run_kln_cli
from kilnslot.db_store import CeramicWalLedger
from kilnslot.http_app import create_kln_http_server
from kilnslot.pipeline import KilnSchedulePipeline
from kilnslot.seed_loader import load_kln_baseline_seed


class TestKilnBayEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "kilnslot_e2e.sqlite3"
        self.store = CeramicWalLedger(self.db_path)
        load_kln_baseline_seed(self.store.connection)
        self.pipe = KilnSchedulePipeline(self.store)
        self.server = create_kln_http_server("127.0.0.1", 0, self.pipe)
        self.port = int(self.server.server_address[1])
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)
        self.store.close()
        self._tmp.cleanup()

    def _http(self, method: str, path: str, body: Dict[str, Any] | None = None) -> Tuple[int, Dict[str, Any]]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return int(err.code), json.loads(err.read().decode("utf-8"))

    def test_http_healthz_routes_and_query(self) -> None:
        st, hz = self._http("GET", "/healthz")
        self.assertEqual(st, 200)
        self.assertEqual(hz["status"], "ok")
        self.assertEqual(hz["journal_mode"], "wal")

        st, rt = self._http("GET", "/routes")
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(rt["routes"]), 10)

        st, qr = self._http(
            "POST",
            "/api/v1/kilns",
            {'text': '青瓷高火炉 试烧', 'at': '2026-12-02T10:00:00Z', 'zone': '还原焰'},
        )
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(qr["available_kilns"]), 1)
        self.assertTrue(bool(qr["receipt"]["receipt_id"]))

    def test_http_stage_publish_restore_and_conflict(self) -> None:
        rows = [{'item_id': 'KLN-406', 'title': '东窑区 1310度还原焰电窑位 夜间加开位', 'zone': '还原焰', 'code': 'EAST-R-NIGHT', 'tags': ['1310度还原焰电窑位', '青瓷', '夜烧', '试烧'], 'base_metric': 1310.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}, {'item_id': '', 'title': '无编码坏窑位', 'zone': '还原焰', 'code': 'BAD', 'tags': [], 'base_metric': -50.0, 'base_score': 0.3}]
        st, stg = self._http("POST", "/api/v1/catalog/stage", {"batch_id": "e2e-b1", "rows": rows, "at": "2026-12-02T11:00:00Z"})
        self.assertEqual(st, 200)
        self.assertEqual(stg["accepted_count"], 1)
        self.assertEqual(len(stg["rejected"]), 1)

        st_bad, _ = self._http("POST", "/api/v1/catalog/publish", {"batch_id": "e2e-b1", "expected_generation": 9, "at": "2026-12-02T11:01:00Z"})
        self.assertEqual(st_bad, 409)

        st_ok, pub = self._http("POST", "/api/v1/catalog/publish", {"batch_id": "e2e-b1", "expected_generation": 1, "at": "2026-12-02T11:02:00Z"})
        self.assertEqual(st_ok, 200)
        self.assertEqual(pub["generation"], 2)

        st_res, rest = self._http("POST", "/api/v1/catalog/restore", {"target_generation": 1, "expected_generation": 2, "at": "2026-12-02T11:03:00Z"})
        self.assertEqual(st_res, 200)
        self.assertEqual(rest["generation"], 3)

    def test_http_stale_receipt_returns_409_and_reload_persists(self) -> None:
        st, qr = self._http("POST", "/api/v1/kilns", {'text': '青瓷高火炉 试烧', 'at': '2026-12-02T10:00:00Z', 'zone': '还原焰'})
        self.assertEqual(st, 200)
        rid = qr["receipt"]["receipt_id"]

        st_v1, v1 = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_v1, 200)
        self.assertTrue(v1["valid"])

        self._http(
            "POST",
            "/api/v1/lexicon",
            {
                "rule_id": "L-E2E-01",
                "source": "联调别名",
                "canonical": "联调规范词",
                "priority": 15,
                "equiv_group": "e2e-grp",
                "at": "2026-12-02T11:10:00Z",
            },
        )
        st_fb, fb = self._http("POST", f"/api/v1/receipts/{rid}/feedback", {"note": "stale", "at": "2026-12-02T11:11:00Z"})
        self.assertEqual(st_fb, 409)
        self.assertFalse(fb["check"]["valid"])

    def test_http_restriction_survives_restore(self) -> None:
        rows = [{'item_id': 'KLN-406', 'title': '东窑区 1310度还原焰电窑位 夜间加开位', 'zone': '还原焰', 'code': 'EAST-R-NIGHT', 'tags': ['1310度还原焰电窑位', '青瓷', '夜烧', '试烧'], 'base_metric': 1310.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self._http("POST", "/api/v1/catalog/stage", {"batch_id": "e2e-b2", "rows": rows, "at": "2026-12-02T11:00:00Z"})
        self._http("POST", "/api/v1/catalog/publish", {"batch_id": "e2e-b2", "expected_generation": 1, "at": "2026-12-02T11:01:00Z"})
        self._http(
            "POST",
            "/api/v1/restrictions",
            {
                "item_id": "KLN-401",
                "reason": "KLN_E2E_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
                "at": "2026-12-02T11:02:00Z",
            },
        )
        self._http("POST", "/api/v1/catalog/restore", {"target_generation": 1, "expected_generation": 2, "at": "2026-12-02T11:03:00Z"})
        st, qr = self._http("POST", "/api/v1/kilns", {'text': '青瓷高火炉 试烧', 'at': '2026-12-02T10:00:00Z', 'zone': '还原焰'})
        self.assertEqual(st, 200)
        returned_ids = {item["kiln_id"] for item in qr["available_kilns"]}
        self.assertNotIn("KLN-401", returned_ids)

    def test_cli_status_query_and_dirty_demo(self) -> None:
        cli_db = str(Path(self._tmp.name) / "cli_demo.sqlite3")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = run_kln_cli(["--db", cli_db, "status"])
        self.assertEqual(rc, 0)
        st_data = json.loads(buf.getvalue())
        self.assertEqual(st_data["editions"]["catalog"], 1)

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = run_kln_cli(["--db", cli_db, "demo-dirty"])
        self.assertEqual(rc2, 0)
        dirty_out = json.loads(buf2.getvalue())
        self.assertGreaterEqual(len(dirty_out["stage_isolation"]["rejected"]), 1)

    def test_archetype_specific_flow(self) -> None:
        if "staging" == "experiment":
            late_q = dict({'text': '青瓷高火炉 试烧', 'at': '2026-12-02T10:00:00Z', 'zone': '还原焰'})
            late_q["at"] = "2026-12-02T20:00:00Z"
            st, qr = self._http("POST", "/api/v1/kilns", late_q)
            self.assertEqual(st, 200)
            self.assertTrue(qr["breaker_tripped"])
            self.assertEqual(qr["experiment_arm"], "control")
        elif "staging" == "dialog_rag":
            revoked_q = dict({'text': '青瓷高火炉 试烧', 'at': '2026-12-02T10:00:00Z', 'zone': '还原焰'})
            revoked_q["user_id"] = "guest-expired"
            st, qr = self._http("POST", "/api/v1/kilns", revoked_q)
            self.assertEqual(st, 200)
            self.assertEqual(len(qr["available_kilns"]), 0)
            self.assertTrue(bool(qr["grounded_answer"]))
        else:
            st, ed = self._http("GET", "/api/v1/editions")
            self.assertEqual(st, 200)
            self.assertEqual(ed["editions"]["lexicon"], 1)

    def test_reopen_store_persists_editions_and_receipts(self) -> None:
        st, qr = self._http("POST", "/api/v1/kilns", {'text': '青瓷高火炉 试烧', 'at': '2026-12-02T10:00:00Z', 'zone': '还原焰'})
        self.assertEqual(st, 200)
        rid = qr["receipt"]["receipt_id"]
        reopened = CeramicWalLedger(self.db_path)
        try:
            pipe2 = KilnSchedulePipeline(reopened)
            chk = pipe2.verify_kln_receipt(rid)
            self.assertTrue(chk["valid"])
        finally:
            reopened.close()

    def test_http_bad_request_and_not_found_handled(self) -> None:
        st404, _ = self._http("GET", "/api/v1/does-not-exist")
        self.assertEqual(st404, 404)
        st400, _ = self._http("POST", "/api/v1/catalog/stage", {"batch_id": "bad", "rows": "not-a-list"})
        self.assertEqual(st400, 400)

    def test_no_premature_relaxation_keeps_original_atmosphere(self) -> None:
        """同气氛仍有可约窑位时，文本不命中也不得把订单引去改烧别的气氛。"""
        st, qr = self._http(
            "POST",
            "/api/v1/kilns",
            {"text": "烤花 彩瓷 釉上彩", "at": "2026-12-02T10:00:00Z", "zone": "还原焰"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(qr["available_kilns"])
        self.assertTrue({e["atmosphere_type"] for e in qr["available_kilns"]} <= {"还原焰"})
        self.assertNotIn("KLN-402", {e["kiln_id"] for e in qr["available_kilns"]})
        self.assertTrue(all(not e["substitute"] for e in qr["available_kilns"]))

    def test_urgent_neutral_substitution_marked_and_non_urgent_refused(self) -> None:
        """还原焰供给耗尽后：非急单不代用，急单才放宽到中性焰试釉小窑并标明降权。"""
        at = "2026-12-02T10:00:00Z"
        for kiln_id in ("KLN-401", "KLN-405"):
            self._http(
                "POST",
                "/api/v1/restrictions",
                {
                    "item_id": kiln_id,
                    "reason": "KLN_ZONE_HOLD",
                    "win_start": "2026-01-01T00:00:00Z",
                    "win_end": "2027-01-01T00:00:00Z",
                    "suspended": True,
                    "at": at,
                },
            )

        st_calm, calm = self._http(
            "POST",
            "/api/v1/kilns",
            {"text": "青瓷高火炉 试釉", "at": at, "zone": "还原焰", "urgent": False},
        )
        self.assertEqual(st_calm, 200)
        self.assertEqual(calm["outcome_code"], "KLN_NEUTRAL_TRIAL_AVAILABLE_NOT_URGENT")
        self.assertEqual(calm["available_kilns"], [])

        st_urg, urg = self._http(
            "POST",
            "/api/v1/kilns",
            {"text": "青瓷高火炉 试釉", "at": at, "zone": "还原焰", "urgent": True},
        )
        self.assertEqual(st_urg, 200)
        self.assertEqual(urg["outcome_code"], "KLN_NEUTRAL_TRIAL_GLAZE")
        self.assertTrue(urg["available_kilns"])
        for e in urg["available_kilns"]:
            self.assertTrue(e["substitute"])
            self.assertEqual(e["atmosphere_type"], "中性焰")
            self.assertEqual(e["requested_atmosphere"], "还原焰")
            self.assertEqual(e["decision_reason"], "KLN_NEUTRAL_TRIAL_GLAZE_SUBSTITUTE_DOWNWEIGHTED")
        self.assertNotIn("KLN-404", {e["kiln_id"] for e in urg["available_kilns"]})

    def test_stale_receipt_blocked_after_restriction_and_restore(self) -> None:
        """停炉变更与排期回滚都会推进世代，旧回执核验/反馈一律拦截。"""
        at = "2026-12-02T10:00:00Z"
        st, qr = self._http("POST", "/api/v1/kilns", {"text": "青瓷高火炉 试烧", "at": at, "zone": "还原焰"})
        rid = qr["receipt"]["receipt_id"]

        self._http(
            "POST",
            "/api/v1/restrictions",
            {
                "item_id": "KLN-401",
                "reason": "KLN_HOLD_AFTER_ISSUE",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
                "at": at,
            },
        )
        st_chk, chk = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_chk, 409)
        self.assertFalse(chk["valid"])
        self.assertIn("restriction", chk["mismatched_slots"])
        st_fb, fb = self._http("POST", f"/api/v1/receipts/{rid}/feedback", {"note": "late", "at": at})
        self.assertEqual(st_fb, 409)
        self.assertFalse(fb["check"]["valid"])

        rows = [{'item_id': 'KLN-406', 'title': '东窑区 1310度还原焰电窑位 夜间加开位', 'zone': '还原焰', 'code': 'EAST-R-NIGHT', 'tags': ['1310度还原焰电窑位', '青瓷', '夜烧', '试烧'], 'base_metric': 1310.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self._http("POST", "/api/v1/catalog/stage", {"batch_id": "e2e-rb", "rows": rows, "at": at})
        live = self.pipe.read_kln_status()["editions"]["catalog"]
        self._http("POST", "/api/v1/catalog/publish", {"batch_id": "e2e-rb", "expected_generation": live, "at": at})
        self._http("POST", "/api/v1/catalog/restore", {"target_generation": 1, "expected_generation": live + 1, "at": at})
        st_chk2, chk2 = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_chk2, 409)
        self.assertIn("catalog", chk2["mismatched_slots"])

        # 回滚到旧目录后，检修中的 KLN-404 仍不能入选
        st_q, after = self._http("POST", "/api/v1/kilns", {"text": "青瓷高火炉 试烧", "at": at, "zone": "还原焰"})
        self.assertEqual(st_q, 200)
        self.assertNotIn("KLN-404", {e["kiln_id"] for e in after["available_kilns"]})


if __name__ == "__main__":
    unittest.main()

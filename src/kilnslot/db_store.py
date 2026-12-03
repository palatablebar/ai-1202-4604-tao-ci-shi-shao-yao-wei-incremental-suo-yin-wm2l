"""陶瓷试烧窑位增量索引 SQLite WAL 持久化存储层。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Dict, Optional, Tuple

DEFAULT_KLN_DB_REL = Path("data/kilnslot_ledger.sqlite3")
KLN_EDITION_SLOTS: Tuple[str, ...] = ("lexicon", "catalog", "restriction", "telemetry")


def resolve_kln_db_path(explicit_path: Optional[str] = None) -> Path:
    """按参数与环境变量 KILNSLOT_DB_PATH 解析 SQLite 数据库文件路径。"""
    raw_path = explicit_path or os.environ.get("KILNSLOT_DB_PATH", "").strip()
    if raw_path:
        return Path(raw_path).expanduser()
    return DEFAULT_KLN_DB_REL


def _build_kln_schema_statements() -> Tuple[str, ...]:
    """构造陶瓷试烧窑位增量索引所需的 9 张业务与版本台账表 DDL。"""
    return (
        """
        CREATE TABLE IF NOT EXISTS kln_edition_ledger (
            kln_domain_slot TEXT PRIMARY KEY,
            kln_generation INTEGER NOT NULL,
            kln_updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_lexicon_rules (
            kln_rule_id TEXT PRIMARY KEY,
            kln_alias_src TEXT NOT NULL,
            kln_canon_dst TEXT NOT NULL,
            kln_rule_prio INTEGER NOT NULL,
            kln_equiv_grp TEXT NOT NULL,
            kln_eff_start TEXT NOT NULL,
            kln_eff_end TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_active_kilnbays (
            kiln_id TEXT PRIMARY KEY,
            kilnbay_title TEXT NOT NULL,
            atmosphere_type TEXT NOT NULL,
            kilnbay_code TEXT NOT NULL,
            kilnbay_tags_json TEXT NOT NULL,
            peak_temp_c REAL NOT NULL,
            kln_base_score REAL NOT NULL,
            kilnbay_exp_pos INTEGER NOT NULL,
            kilnbay_is_new INTEGER NOT NULL,
            kln_win_start TEXT NOT NULL,
            kln_win_end TEXT NOT NULL,
            kilnbay_meta_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_staged_kilnbays (
            kln_batch_id TEXT NOT NULL,
            kiln_id TEXT NOT NULL,
            kln_snapshot_json TEXT NOT NULL,
            kln_updated_at TEXT NOT NULL,
            PRIMARY KEY (kln_batch_id, kiln_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_catalog_snapshots (
            kln_generation INTEGER PRIMARY KEY,
            kln_source_action TEXT NOT NULL,
            kln_updated_at TEXT NOT NULL,
            kln_snapshot_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_restriction_rules (
            kiln_id TEXT NOT NULL,
            kln_block_reason TEXT NOT NULL,
            kln_win_start TEXT NOT NULL,
            kln_win_end TEXT NOT NULL,
            kln_is_blocked INTEGER NOT NULL,
            PRIMARY KEY (kiln_id, kln_win_start)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_telemetry_feed (
            kiln_id TEXT NOT NULL,
            kln_obs_val REAL NOT NULL,
            kln_obs_unit TEXT NOT NULL,
            kln_schema_ver TEXT NOT NULL,
            kln_sampled_at TEXT NOT NULL,
            kln_arrived_at TEXT NOT NULL,
            kln_exp_arm TEXT NOT NULL,
            kln_arm_impr INTEGER NOT NULL,
            kln_arm_fail INTEGER NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_issued_receipts (
            kln_receipt_id TEXT PRIMARY KEY,
            kln_issued_at TEXT NOT NULL,
            kln_query_text TEXT NOT NULL,
            kln_outcome_code TEXT NOT NULL,
            kln_editions_json TEXT NOT NULL,
            kln_edition_digest TEXT NOT NULL,
            kln_result_ids_json TEXT NOT NULL,
            kln_feedback_cnt INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kln_runtime_state (
            kln_state_key TEXT PRIMARY KEY,
            kln_state_json TEXT NOT NULL,
            kln_updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kln_tel_item ON kln_telemetry_feed (kiln_id, kln_sampled_at)",
        "CREATE INDEX IF NOT EXISTS idx_kln_rest_item ON kln_restriction_rules (kiln_id, kln_is_blocked)",
    )


class CeramicWalLedger:
    """管理陶瓷试烧窑位增量索引的 SQLite WAL 连接、表结构初始化与状态统计。"""

    def __init__(self, db_path: Path) -> None:
        self.kln_db_path = Path(db_path)
        self.kln_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._kln_conn: sqlite3.Connection = sqlite3.connect(
            str(self.kln_db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._kln_conn.execute("PRAGMA journal_mode=WAL")
        self._kln_conn.execute("PRAGMA synchronous=NORMAL")
        self._kln_conn.execute("PRAGMA foreign_keys=ON")
        self._kln_conn.execute("PRAGMA busy_timeout=5000")
        self.initialize_kln_schema()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._kln_conn

    def initialize_kln_schema(self, init_at: str = "2026-12-01T00:00:00Z") -> None:
        with self._kln_conn:
            for ddl_sql in _build_kln_schema_statements():
                self._kln_conn.execute(ddl_sql)
            for slot_name in KLN_EDITION_SLOTS:
                self._kln_conn.execute(
                    "INSERT OR IGNORE INTO kln_edition_ledger (kln_domain_slot, kln_generation, kln_updated_at) VALUES (?, ?, ?)",
                    (slot_name, 1, init_at),
                )

    def fetch_kln_counts(self) -> Dict[str, int]:
        """返回关键表当前记录数，用于健康检查与运维巡检。"""
        table_map = {
            "lexicon_rules": "kln_lexicon_rules",
            "kilnbays": "kln_active_kilnbays",
            "staged_rows": "kln_staged_kilnbays",
            "snapshots": "kln_catalog_snapshots",
            "restrictions": "kln_restriction_rules",
            "telemetry_points": "kln_telemetry_feed",
            "receipts": "kln_issued_receipts",
        }
        counts: Dict[str, int] = {}
        for label, tbl_name in table_map.items():
            row = self._kln_conn.execute(f"SELECT COUNT(1) FROM {tbl_name}").fetchone()
            counts[label] = int(row[0]) if row else 0
        return counts

    def read_kln_journal_mode(self) -> str:
        row = self._kln_conn.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower() if row else "unknown"

    def close(self) -> None:
        if self._kln_conn is not None:
            self._kln_conn.close()

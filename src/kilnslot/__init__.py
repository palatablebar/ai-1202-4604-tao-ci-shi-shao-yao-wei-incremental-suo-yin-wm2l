"""陶瓷试烧窑位增量索引后端服务包。"""

from kilnslot.db_store import CeramicWalLedger, resolve_kln_db_path
from kilnslot.pipeline import KilnSchedulePipeline
from kilnslot.seed_loader import load_kln_baseline_seed, load_kln_dirty_bundle

PACKAGE_NAME = "kilnslot"
SERVICE_TITLE = "陶瓷试烧窑位增量索引"
DEFAULT_PORT = 18243
DEFAULT_ENDPOINT = "/api/v1/kilns"
METRIC_FIELD = "peak_temp_c"
METRIC_UNIT = "degC"
ALT_METRIC_UNIT = "K_offset"
ZONE_FIELD = "atmosphere_type"
ARCHETYPE_MODE = "staging"
RESULT_COLLECTION_KEY = "available_kilns"


def describe_kln_package() -> dict[str, object]:
    """返回服务包元信息，便于自检与路由清单核对。"""
    return {
        "package": PACKAGE_NAME,
        "title": SERVICE_TITLE,
        "port": DEFAULT_PORT,
        "endpoint": DEFAULT_ENDPOINT,
        "metric": METRIC_FIELD,
        "unit": METRIC_UNIT,
        "zone_field": ZONE_FIELD,
        "mode": ARCHETYPE_MODE,
    }


__all__ = [
    "ARCHETYPE_MODE",
    "DEFAULT_ENDPOINT",
    "DEFAULT_PORT",
    "METRIC_FIELD",
    "METRIC_UNIT",
    "PACKAGE_NAME",
    "RESULT_COLLECTION_KEY",
    "SERVICE_TITLE",
    "ZONE_FIELD",
    "CeramicWalLedger",
    "KilnSchedulePipeline",
    "describe_kln_package",
    "load_kln_baseline_seed",
    "load_kln_dirty_bundle",
    "resolve_kln_db_path",
]

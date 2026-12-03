from typing import Sequence

from kilnslot.glaze_terms.contracts import KilnBayParsedQuery
from kilnslot.kiln_editions.contracts import KilnBayCatalogItem
from kilnslot.firing_guard.contracts import KilnBayVisibilitySnapshot
from kilnslot.slot_locator.contracts import KilnBayRecallResult
from kilnslot.slot_locator.kiln_search import kln_execute_recall


class KilnBayRecallService:
    def retrieve_kln_candidates(
        self,
        kln_parsed: KilnBayParsedQuery,
        kiln_slots: Sequence[KilnBayCatalogItem],
        kln_vis: KilnBayVisibilitySnapshot,
        kln_tzone: str = "",
        kln_bscale: float = 1.0,
        kln_sscale: float = 1.0,
        kln_urgent: bool = False,
    ) -> KilnBayRecallResult:
        kln_vset = set(kln_vis.kln_visible_ids)
        kln_vitems = [it for it in kiln_slots if it.kiln_id in kln_vset]
        return kln_execute_recall(
            kln_vis_items=kln_vitems,
            kln_qterms=kln_parsed.kln_terms,
            kln_tzone=kln_tzone,
            kln_all_masked=kln_vis.kln_all_masked,
            kln_mreason=kln_vis.kln_mask_reason,
            kln_bscale=kln_bscale,
            kln_sscale=kln_sscale,
            kln_urgent=kln_urgent,
        )

# 陶瓷试烧窑位增量索引架构与工程深度登记

- **所属领域**：AI/ML — 搜索与推荐（索引增量发布与撤单回滚）
- **服务角色**：面向产区共享窑炉排窑师，承接公共电窑温区排期变更单并输出回滚一致性校验后的可预约试烧窑位索引
- **运行依赖**：Python 3.11 纯标准库（零第三方依赖），持久化基于 SQLite WAL 与原子 JSON 导出
- **跨模块版本传播**：词典（lexicon）、目录（catalog）、限制/授权（restriction）、遥测（telemetry）四维世代号经 SQLite 台账单调推进，并在回执核验与反馈提交时严格校对

## 功能模块

| 编号 | 模块名称 | 职责摘要 | 核心文件 | 验证测试 |
| --- | --- | --- | --- | --- |
| M1 | 釉料气氛词条归一 | 规整还原焰/氧化焰及釉面术语并维护偏移定位。 | `src/kilnslot/glaze_terms/contracts.py`, `src/kilnslot/glaze_terms/ceramic_vocab.py`, `src/kilnslot/glaze_terms/service.py` | `tests/test_glaze_terms.py` |
| M2 | 窑位排期增量与回滚 | 隔离异常排期行，支持乐观锁发布与回滚后世代单调递增。 | `src/kilnslot/kiln_editions/contracts.py`, `src/kilnslot/kiln_editions/schedule_delta.py`, `src/kilnslot/kiln_editions/service.py` | `tests/test_kiln_editions.py` |
| M3 | 停炉检修与温区准入 | 按半开停炉窗与耐火限温过滤禁用窑位，回滚不解禁。 | `src/kilnslot/firing_guard/contracts.py`, `src/kilnslot/firing_guard/maintenance_lock.py`, `src/kilnslot/firing_guard/service.py` | `tests/test_firing_guard.py` |
| M4 | 窑位倒排与温区召回 | 组合窑位标签倒排与目标烧成曲线近邻双路召回。 | `src/kilnslot/slot_locator/contracts.py`, `src/kilnslot/slot_locator/kiln_search.py`, `src/kilnslot/slot_locator/service.py` | `tests/test_slot_locator.py` |
| M5 | 热电偶双时点实测 | 按采样与回传双时点过滤窑温稳定性读数并提供兜底。 | `src/kilnslot/thermo_readings/contracts.py`, `src/kilnslot/thermo_readings/pyrometer_log.py`, `src/kilnslot/thermo_readings/service.py` | `tests/test_thermo_readings.py` |
| M6 | 试烧窑位择优排序 | 结合温差稳定度、空余容积与曲线契合度排序。 | `src/kilnslot/batch_arranger/contracts.py`, `src/kilnslot/batch_arranger/kiln_ranking.py`, `src/kilnslot/batch_arranger/service.py` | `tests/test_batch_arranger.py` |
| M7 | 排窑回执与版本审计 | 记录排窑版本指纹并在目录或检修变更后作废旧回执。 | `src/kilnslot/kiln_journal/contracts.py`, `src/kilnslot/kiln_journal/booking_proof.py`, `src/kilnslot/kiln_journal/service.py` | `tests/test_kiln_journal.py` |

## 深度陷阱登记表

| 陷阱编号 | 业务边界与故障场景 | 处理位置 | 验证测试 |
| --- | --- | --- | --- |
| TRAP-05 | 暂存批次中混入缺编号或负值坏行时，仅隔离坏行并落盘合法行，且不污染在线目录 | `src/kilnslot/kiln_editions/schedule_delta.py` | `tests/test_kiln_editions.py::TestKilnBayCatalog::test_stage_isolates_dirty_rows` |
| TRAP-19 | 禁售与授权有效窗口严格按左闭右开 [start, end) 判定，起止边界不误放也不误杀 | `src/kilnslot/firing_guard/maintenance_lock.py` | `tests/test_firing_guard.py::TestKilnBayRestriction::test_half_open_window_boundary` |
| TRAP-23 | 目录发布与回滚校验预期世代号（乐观锁），冲突返回冲突异常，回滚时世代继续单调递增 | `src/kilnslot/kiln_editions/service.py` | `tests/test_kiln_editions.py::TestKilnBayCatalog::test_optimistic_lock_and_monotonic_restore` |
| TRAP-26 | 回执与审计快照经临时文件刷盘后原子替换写入，服务重启后可完整回读状态 | `src/kilnslot/kiln_journal/booking_proof.py` | `tests/test_kiln_journal.py::TestKilnBayAudit::test_atomic_receipt_export_and_reload` |
| TRAP-35 | 回执绑定词典/目录/限制/遥测四维世代摘要，任一上游变更后沿用旧回执立即拦截 | `src/kilnslot/kiln_journal/service.py` | `tests/test_kiln_journal.py::TestKilnBayAudit::test_stale_receipt_rejected_after_mutation` |
| TRAP-42 | 结合词条倒排与代码编码双路召回并采用倒数秩融合（RRF）生成稳定候选集 | `src/kilnslot/slot_locator/kiln_search.py` | `tests/test_slot_locator.py::TestKilnBayRecall::test_dual_channel_rrf_fusion` |
| TRAP-43 | 禁售/停权规则独立于目录快照持久化，目录回滚至旧世代后不会复活已禁售项 | `src/kilnslot/firing_guard/service.py` | `tests/test_firing_guard.py::TestKilnBayRestriction::test_restriction_survives_catalog_restore` |
| TRAP-45 | 严格匹配无命中时按预设层级记录放宽轨迹或返回明确零结果/拒答状态码 | `src/kilnslot/slot_locator/kiln_search.py` | `tests/test_slot_locator.py::TestKilnBayRecall::test_zero_result_or_relaxation_trace` |
| TRAP-50 | 监测实验分组流量配比偏斜（SRM）及异常失败率，超阈值立即触发护栏告警与熔断 | `src/kilnslot/thermo_readings/pyrometer_log.py` | `tests/test_thermo_readings.py::TestKilnBayTelemetry::test_srm_guardrail_breach_detection` |
| TRAP-53 | 上游词典、目录、禁售或遥测任一变更均推进对应世代位并向回执与审计模块实时传播 | `src/kilnslot/kiln_journal/service.py` | `tests/test_kiln_journal.py::TestKilnBayAudit::test_edition_vector_propagation` |
| TRAP-54 | 脏查询、空白字符或过期凭据进入请求链时优雅退化并返回清晰可观测状态，不崩溃 | `src/kilnslot/glaze_terms/service.py` | `tests/test_glaze_terms.py::TestKilnBayLexicon::test_dirty_query_graceful_degradation` |
| TRAP-60 | 同气氛仍有可见窑位时，文本相关性不命中只在同气氛内兜底，禁止过早跨气氛放宽把可按原气氛烧的单引去改烧 | `src/kilnslot/slot_locator/kiln_search.py` | `tests/test_slot_locator.py::TestKilnBayRecall::test_no_premature_relaxation_when_same_atmosphere_supply_exists` |
| TRAP-61 | 还原焰与氧化焰互斥不可互代；同气氛供给耗尽且为急单时，仅允许中性焰试釉小窑代用，代用项标 `substitute` 并在融合分与排序分双重降权 | `src/kilnslot/slot_locator/kiln_search.py`, `src/kilnslot/batch_arranger/kiln_ranking.py` | `tests/test_slot_locator.py::TestKilnBayRecall::test_neutral_substitution_requires_exhausted_supply_and_urgent`, `tests/test_batch_arranger.py::TestKilnBayRanker::test_neutral_substitute_marked_and_downweighted` |
| TRAP-62 | 非急单即便同气氛耗尽也不主动改烧，返回 `KLN_NEUTRAL_TRIAL_AVAILABLE_NOT_URGENT` 零结果并留存放宽轨迹 | `src/kilnslot/slot_locator/kiln_search.py` | `tests/test_end_to_end.py::TestKilnBayEndToEnd::test_urgent_neutral_substitution_marked_and_non_urgent_refused` |
| TRAP-63 | 排期回滚到旧版目录或停炉检修变更后，检修中的窑位仍被独立禁售表拦截不可入选，且旧回执因世代漂移在核验/反馈时一律 409 拦截 | `src/kilnslot/firing_guard/maintenance_lock.py`, `src/kilnslot/kiln_journal/service.py` | `tests/test_end_to_end.py::TestKilnBayEndToEnd::test_stale_receipt_blocked_after_restriction_and_restore` |

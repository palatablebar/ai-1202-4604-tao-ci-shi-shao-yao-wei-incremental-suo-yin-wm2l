# 陶瓷试烧窑位增量索引接口与数据契约规范

## 1. 服务定位

- **包名**：`kilnslot`
- **使用角色**：产区共享窑炉排窑师
- **主业务对象**：公共电窑温区排期变更单
- **主业务结果**：回滚一致性校验后的可预约试烧窑位索引
- **核心指标字段**：`peak_temp_c`（标准单位 `degC`，兼容辅助单位 `K_offset`，换算倍率 `1.0`）
- **业务分区字段**：`atmosphere_type`

## 2. SQLite WAL 数据表清单

| 表名 | 角色 | 主键 / 唯一约束 |
| --- | --- | --- |
| `kln_edition_ledger` | 四维世代台账（lexicon/catalog/restriction/telemetry） | `PRIMARY KEY (kln_domain_slot)` |
| `kln_lexicon_rules` | 词典映射与生效时间窗规则 | `PRIMARY KEY (kln_rule_id)` |
| `kln_active_kilnbays` | 在线主目录记录 | `PRIMARY KEY (kiln_id)` |
| `kln_staged_kilnbays` | 暂存待发布批次（坏行已隔离） | `PRIMARY KEY (kln_batch_id, kiln_id)` |
| `kln_catalog_snapshots` | 历史目录世代全量快照 | `PRIMARY KEY (kln_generation)` |
| `kln_restriction_rules` | 禁售/停权独立约束表（不随目录回滚覆盖） | `PRIMARY KEY (kiln_id, kln_win_start)` |
| `kln_telemetry_feed` | 双时点（采样/到达）遥测与实验观测流水 | 索引 `(kiln_id, kln_sampled_at)` |
| `kln_issued_receipts` | 已签发回执与四维世代摘要台账 | `PRIMARY KEY (kln_receipt_id)` |
| `kln_runtime_state` | 授权凭据、Schema 版本与熔断开关状态 | `PRIMARY KEY (kln_state_key)` |

## 3. HTTP API 端点与状态码

- `GET /healthz` → `200 OK`：返回 WAL 模式、各表计数、四维世代与熔断状态。
- `GET /routes` → `200 OK`：返回全部已注册路由清单。
- `GET /api/v1/editions` → `200 OK`：返回当前四维世代号与有效 Schema。
- `GET|POST /api/v1/kilns` → `200 OK`：执行主查询，返回 `available_kilns`、词典解析、可见性决策、召回轨迹、遥测摘要及绑定世代的 `receipt`。
  - 气氛分区（`zone`/`atmosphere_type`）检索遵循「同气氛供给优先」：同气氛仍有可见窑位时，即便文本相关性不命中也只在同气氛内兜底，**绝不跨到另一火焰气氛改烧**。
  - 还原焰与氧化焰互斥、不能互代；仅当同气氛可见供给**耗尽**且请求带 `urgent=true`（急单）时，才放宽到**中性焰试釉小窑**，结果以 `substitute=true`、`substitution_kind=neutral_trial_glaze` 标明并在融合分与最终排序分上统一降权（系数 0.35）。
  - 同气氛耗尽但非急单：返回 `KLN_NEUTRAL_TRIAL_AVAILABLE_NOT_URGENT` 且 `available_kilns` 为空，不主动改烧；急单代用返回 `KLN_NEUTRAL_TRIAL_GLAZE`（`relaxation_tier=1`）。
  - 召回结果额外给出 `requested_atmosphere`、`same_atmosphere_visible_supply`、`neutral_substitute_supply` 与逐步 `relaxation_trace`，可观测放宽是否被触发。
- `POST /api/v1/lexicon` → `200 OK` / `400 Bad Request`：写入或更新词典规则并递增 `lexicon` 世代。
- `POST /api/v1/catalog/stage` → `200 OK`：校验待发布批次，合法行写入暂存表，非法行原样返回至 `rejected`。
- `POST /api/v1/catalog/publish` → `200 OK` / `409 Conflict`：校验 `expected_generation` 乐观锁后签发新世代。
- `POST /api/v1/catalog/restore` → `200 OK` / `409 Conflict`：按历史快照恢复主目录并继续递增目录世代号，保留独立禁售约束。
- `POST /api/v1/restrictions` / `POST /api/v1/grants` / `POST /api/v1/telemetry` → `200 OK`：分别推进 `restriction` / `telemetry` 世代。
- `GET /api/v1/receipts/<receipt_id>` → `200 OK`（有效） / `409 Conflict`（世代已漂移） / `404 Not Found`。
- `POST /api/v1/receipts/<receipt_id>/feedback` → `200 OK` / `409 Conflict`（陈旧回执拦截）。

## 4. CLI 子命令约定

- `python3 -m kilnslot init-db [--force]`：建表并幂等装载 `sample_data/baseline_seed.json`。
- `python3 -m kilnslot status`：打印当前数据库状态与四维世代。
- `python3 -m kilnslot find-kilns --query "..." [--at ...] [--zone ...] [--urgent]`：执行单次查询并输出结构化 JSON；`--urgent` 表示急单，仅在同气氛供给耗尽时允许中性焰试釉代用。
- `python3 -m kilnslot demo-dirty`：一键演示脏查询退化、零结果轨迹与坏行隔离。
- `python3 -m kilnslot stage / publish / restore / verify-receipt / feedback`：直接从终端验证目录发布、回滚与回执防漂移。

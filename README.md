> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 陶瓷试烧窑位增量索引（`kilnslot`）

面向**产区共享窑炉排窑师**的纯 Python 3.11 标准库后端服务，围绕**公共电窑温区排期变更单**提供在线检索、目录暂存发布与回滚、禁售与窗口校验、双时点遥测兼容及回执审计能力，最终输出**回滚一致性校验后的可预约试烧窑位索引**。

## 核心特性

- **零第三方依赖**：全程仅使用 Python 3.11 标准库（`sqlite3`、`http.server.ThreadingHTTPServer`、`dataclasses`、`argparse`、`unittest`），无需联网装包。
- **持久化状态与版本传播**：内置 SQLite WAL 账本与原子 JSON 回执导出，维护 `lexicon`、`catalog`、`restriction`、`telemetry` 四维世代号。
- **双形态交互**：提供结构化 CLI 子命令与 JSON HTTP API，内置 `sample_data/baseline_seed.json` 与 `sample_data/dirty_scenario.json`。

## 模块结构

- **M1 `glaze_terms`（釉料气氛词条归一）**：规整还原焰/氧化焰及釉面术语并维护偏移定位。
- **M2 `kiln_editions`（窑位排期增量与回滚）**：隔离异常排期行，支持乐观锁发布与回滚后世代单调递增。
- **M3 `firing_guard`（停炉检修与温区准入）**：按半开停炉窗与耐火限温过滤禁用窑位，回滚不解禁。
- **M4 `slot_locator`（窑位倒排与温区召回）**：组合窑位标签倒排与目标烧成曲线近邻双路召回。按烧成气氛分区检索时坚持「同气氛供给优先」，同气氛有货绝不跨气氛放宽；还原焰/氧化焰互斥不可互代，仅在同气氛供给耗尽的急单场景下放宽到中性焰试釉小窑，代用项显式标明并降权。
- **M5 `thermo_readings`（热电偶双时点实测）**：按采样与回传双时点过滤窑温稳定性读数并提供兜底。
- **M6 `batch_arranger`（试烧窑位择优排序）**：结合温差稳定度、空余容积与曲线契合度排序；对中性焰试釉代用窑位在最终排序分上额外降权并标注 `KLN_NEUTRAL_TRIAL_GLAZE_SUBSTITUTE_DOWNWEIGHTED`，确保其永远排在同气氛窑位之后。
- **M7 `kiln_journal`（排窑回执与版本审计）**：记录排窑版本指纹并在目录或检修变更后作废旧回执。

## 快速开始

```bash
# 1. 初始化数据并检查状态
PYTHONPATH=src python3 -m kilnslot init-db
PYTHONPATH=src python3 -m kilnslot status

# 2. 执行常规查询与脏数据退化演示
PYTHONPATH=src python3 -m kilnslot find-kilns --query "青瓷高火炉 试烧" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m kilnslot demo-dirty

# 3. 启动 HTTP 服务（默认端口 18243）
PYTHONPATH=src python3 -m kilnslot serve --host 0.0.0.0 --port 18243
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## Docker Compose 部署

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18243/healthz
```

更多契约与运维细节请参阅 `docs/SPEC.md`、`docs/DEPTH.md` 与 `docs/RUNBOOK.md`。

# 陶瓷试烧窑位增量索引运行与验收手册

## 1. 本地直接运行（零装包）

```bash
PYTHONPATH=src python3 -m kilnslot init-db --force
PYTHONPATH=src python3 -m kilnslot status
PYTHONPATH=src python3 -m kilnslot find-kilns --query "青瓷高火炉 试烧" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m kilnslot demo-dirty
```

## 2. 本地测试验证

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## 3. 容器化启动与重启持久化检查

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18243/healthz
curl -s http://127.0.0.1:18243/routes
docker compose restart
curl -s http://127.0.0.1:18243/api/v1/editions
docker compose down -v --remove-orphans
```

## 4. 常见问题排查

- **409 冲突（目录发布或回滚失败）**：先请求 `GET /api/v1/editions` 获取最新 `catalog` 世代号，再填入 `expected_generation`。
- **409 陈旧回执（反馈被拒）**：词典、目录、禁售约束或遥测读数之一发生过更新，需重新调用 `/api/v1/kilns` 获取新回执。排期回滚或停炉检修变更同样会作废旧回执。
- **`KLN_NEUTRAL_TRIAL_AVAILABLE_NOT_URGENT`（零可约）**：目标气氛可见窑位已耗尽，系统找到了中性焰试釉小窑但请求未声明急单（`urgent=false`）。确认确属急单后，以 `urgent=true`（CLI 加 `--urgent`）重试。
- **`KLN_NEUTRAL_TRIAL_GLAZE`（代用结果）**：急单在同气氛供给耗尽后改用中性焰试釉小窑，返回项 `substitute=true` 且已降权；还原焰与氧化焰之间永远不会互代。
- **SQLite 路径覆盖**：通过环境变量 `KILNSLOT_DB_PATH` 或命令行 `--db` 指定独立数据文件路径。

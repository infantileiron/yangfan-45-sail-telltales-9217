# 帆芽帆校·风绳航态复盘片段分派

片段按课节分派给教练回看或列入讲解序列。

帆芽帆校的 5 名教练在近岸回看学员两侧风绳记录。记录员将双侧风绳、横倾和航向短窗与上课节编号汇总。教练标注一批典型片段，再按待复盘课节生成队列。

- 只回看横倾角会把迎风过紧和换舷回稳混在一起。
- 偏离训练范围的片段需要人工回看才能纳入示范。

**上游** 课节风绳观测摘要与教练片段标签

**下游** 片段按课节分派给教练回看或列入讲解序列。

## 业务接口

| 模块 | 接口 |
|---|---|
| 风绳片段批 | `GET /api/datasets` 查询，`POST /api/datasets` 按内容哈希登记 CSV |
| 半监督传播实算 | `POST /api/runs` 提交异步计算，`GET /api/runs/{id}` 读取状态、结果和指标 |
| 航态与置信度 | `GET /api/domain/sailing-replay/{run_id}` 提供下游结构化数据，`GET /api/runs/{id}/csv` 导出明细 |
| 课节标注依赖核对 | `POST /api/dependence-checks` 以已完成计算单为对照登记撤标核对，`GET /api/dependence-checks/{id}` 与 `GET /api/domain/sailing-replay/{run_id}/dependence` 随算随报 |
| 课节教练回看单 | `POST /api/runs/{id}/review` 复核签发，`GET /api/runs/{id}/handoff.csv` 导出已签发项目 |
| 审计 | `GET /api/audit` 读取导入、计算、签发、退回记录 |

## 模型与输入

**半监督近邻图标签传播与课节复盘分派**

对教练标注和同池未标注片段拟合尺度并构造对称加权图，钳制教练标签后迭代传递。用固定图对从未入图的独立课节与待分派段作近邻外推。无标注连通分量、超出局部距离支持和置信不足均交教练。模型只提供复盘类别，适用于已记录的课节短窗。

| CSV 字段 | 含义 | 格式 |
|---|---|---|
| `sample_id` | 记录编号 | text |
| `split` | 用途 | 教练标注 / 未标注 / 留出 / 待分派 |
| `session` | 课节编号 | text |
| `coach_label` | 教练航态 | 顺畅 / 迎风过紧 / 换舷回稳 · 可空 |
| `windward` | 上风风绳直顺比 | 0–1 |
| `leeward` | 背风风绳直顺比 | 0–1 |
| `heel` | 横倾均值 ° | 0–35 |
| `yaw` | 航向偏差波动 ° | 0–60 |
| `settle` | 换舷后回稳秒 | 0–30 |
| `start` | 片段起点秒 | 0–10000 |

运行参数 `minimum_confidence` 默认 0.75，范围 0.55–0.95。低于门槛的片段排入对应课节的教练回看队列。

数据不足或输入口径不成立时，任务返回 `failed` 及诊断信息。演示使用固定种子；可用数据版本 SHA-256、运行参数与依赖版本复现。

**课节标注依赖核对**：以一次已完成的分派为对照，轮流撤掉一堂课的教练标注（该课片段转为未标注、仍留在传播池），沿用对照计算单的置信度门槛重算，比较待分派片段的航态与去向。撤标后任一航态种子不足 3 条的课节记为证据不足；所有有标注课节都能比较且没有片段变化时，才判为稳定。核对按课节推进，接口在计算过程中即报告已比较课节与已发现变化；算完手头课节即让位，后续任务优先，中断后从未完成的课节续跑且不重复计入课节。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:19534/healthz
```

API `http://127.0.0.1:19534`，OpenAPI 入口 `/docs`，数据库端口 `18034`（loopback）。
网关、FastAPI、计算 worker、PostgreSQL 16、Redis 均由 Compose 管理。SQLAlchemy 负责持久化，scikit-learn/NumPy 与 SciPy 用于计算。

默认演示账号的邮箱为 `analyst@demo.local`、`reviewer@demo.local` 和 `viewer@demo.local`，统一密码 `Yangfan-demo-2026`。

| 角色 | 权限 |
|---|---|
| 分析员 `analyst` | 导入 CSV、提交计算、读取结果与导出 |
| 复核员 `reviewer` | 检查业务结果、签发或退回复核 |
| 观察员 `viewer` | 读取数据、计算、交接与审计 |

```bash
curl -fsS http://127.0.0.1:19534/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"analyst@demo.local","password":"Yangfan-demo-2026"}'
```

携带返回的 `token`，以 `Authorization: Bearer <token>` 访问业务接口。

## 演示班次

种子数据 `帆芽帆校_sailing-replay_2026-11-29.csv` 的文件可从数据版本接口导出。

1. 导入 帆芽帆校_sailing-replay_2026-11-29.csv，核对课节隔离与标签覆盖。
2. 运行图传播，检查独立课节的覆盖与准确率。
3. 以待分派片段计算单为对照登记依赖核对，逐课撤标查看有无变化；无变化即判稳定。
4. 对待分派片段签发讲解或教练回看队列。

## 维护

- 在容器内重播 seed，执行 `docker compose exec -T backend python -m scripts.seed_demo`。同内容只登记一次。
- 本地开发可安装 `backend/requirements.txt`，进入 `backend/` 后为 API 与 worker 设置相同的数据库和 Redis 连接，再分别运行 `uvicorn src.main:app` 和 `python -m src.worker`。
- `backend/src/business` 存放数据生成、核心算法和业务交接，`models/routes/services` 管理存储、认证、任务和复核，`scripts/seed_demo.py` 与 `migrations` 负责初始化。
- `BACKEND_PORT`、`DB_PORT` 控制本机端口，`SEED_DEMO` 控制启动演示数据，`DB_PASSWORD` 和 `JWT_SECRET` 配置连接与签名。部署时使用独立签名密钥及数据库密码，并关闭演示数据。
- `Role`、`Stage`、`Decision` 位于 `src/constants/workflow.py`，用于 JWT、运行响应和复核接口。
- 停止本项目用 `docker compose down`，保留数据库与计算产物命名卷。

本项目采用 MIT 许可，详见 LICENSE。

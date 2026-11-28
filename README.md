# CCNU KB Service

华师 Agentic 知识库 · **检索与知识整理服务**。

以只读消费者身份接入数据组交付包（`documents.jsonl.gz` / `chunks.jsonl.gz` / `kb_catalog/`），
按《数据层交付格式、接入指南与对接优先级》的 P0 → P1 → P2 路线实现。

## 架构（P0）

```
交付包 (只读挂载 /data)
   │
   ▼
[worker] import 任务 ──▶ PostgreSQL (文档主表 / 切块 / 附件关系 / 批次)
   │                        │
   ├──▶ Elasticsearch 8.15 (IK 分词, BM25 稀疏检索)
   └──▶ Qdrant 1.12        (稠密向量, 云 embedding)
   ▼
[api] FastAPI ── /v1/search  /v1/records/{id}  /v1/kb-map  /v1/readyz
```

容器：`pg` / `es` / `qdrant` / `minio` / `api` / `worker`，全部编排在 `deploy/compose.yml`。

## 快速开始

```bash
cp .env.example .env          # 按需改 DATA_HOST_PATH、EMBEDDING_PROVIDER
make up                       # 构建并启动
make migrate                  # 首次建表（api 启动时也会自动执行）
curl localhost:8000/v1/readyz # 检查全部依赖
make verify                   # 校验交付包 SHA-256 与计数
make logs
```

## 关键约定

- **可见性**：`APP_MODE=campus` 时放行 `public + project`；`public_isolated` 永不进默认结果。客户端不能传 visibility。
- **池**：默认只查 `core`，其他池需显式指定。
- **增量**：按 `(doc_id, content_hash)` 差集；同文档先删旧块再写新块。
- **附件**：命中 `ATT-*` 时带父通知；无父时降级并标 `orphan: true`。

## 阶段状态

| 阶段 | 内容 | 状态 |
|---|---|---|
| A | 仓库骨架、compose、PG/ES/Qdrant/MinIO、迁移、健康检查、OpenAPI | ✅ 完成 |
| B | 导入交付包（PG 97,383 文档 + core 池 67,622 块 → ES/Qdrant） | ✅ 完成 |
| C | 检索接口（ES 全文 + Qdrant 向量融合） | 待开始 |
| D | 记录读取 + 附件关系 | 待开始 |
| E | 58 题评测基线（复用官方 eval-score 口径） | 待开始 |
| F | 全量三池 / kb-map / 排序先验 / 增量 | 待开始 |

## 数据导入

```bash
make import SCOPE=core     # PG 全量文档 + core 池切块 → ES / Qdrant
make counts SCOPE=core     # 三方计数一致性检查
```

幂等：按主键 upsert，重复执行不会产生重复数据；批次记录在 `import_runs`。
当前基线（`kb-20261126-v2-ocr`）：

```
postgres documents=97383 attachments=12633 chunks=67622
elasticsearch chunks=67622
qdrant points=67622
```

## API 文档

| 位置 | 用途 |
|---|---|
| `GET /docs` | Swagger UI（可在线调试） |
| `GET /redoc` | ReDoc 阅读版 |
| `GET /openapi.json` | 运行时规范 |
| `openapi.json` | 仓库内的静态导出，CI/diff 用；`make openapi` 重新生成 |

> `docs/` 目录（验收记录等文档产物）已被 `.gitignore` 排除，不入库。

## 配置

见 `.env.example`。核心项：

| 变量 | 说明 |
|---|---|
| `APP_MODE` | `campus`（校内，含 project） / `public`（仅公开） |
| `DATA_HOST_PATH` | 宿主机交付包路径，挂载到容器 `/data` |
| `EMBEDDING_PROVIDER` | `stub`（离线确定性向量，联调用） / `dashscope` |
| `DASHSCOPE_API_KEY` | 云 embedding 密钥（provider=dashscope 时必填） |

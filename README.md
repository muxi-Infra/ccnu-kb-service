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
[api] FastAPI ── /v1/search  /v1/records/{id}  /v1/readyz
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

完整的新人上手指南（数据获取、embedding 选择、导入模式、常见问题）见 **[LOCAL_DEV.md](LOCAL_DEV.md)**。

## 项目结构

```
app/
├── main.py            # create_app：lifespan / 请求中间件 / 全局错误处理
├── core/              # config（启动即校验）、errors（AppError）、logging（request_id）
├── api/
│   ├── deps.py        # 可见性等依赖
│   └── v1/            # health / search / records 路由
├── schemas/           # common / health / search / records
├── services/          # search / records / embedding / delivery / health
├── db/                # base（engine/session）、models、repositories/
├── clients/           # ES / Qdrant / MinIO 单例与释放
└── jobs/              # import / reembed / counts / verify / openapi / probe
```

分层规则：路由不写 SQL（走 `db/repositories`），服务层不做 HTTP 细节，客户端只在
`app/clients` 创建，错误统一抛 `AppError` 子类。

## 质量门禁

```bash
make lint        # ruff
make fmt         # ruff format
make typecheck   # mypy
make test        # pytest（单元测试，不依赖外部服务）
make ci          # lint + typecheck + test
```

CI 与本地同款：`.github/workflows/ci.yml` 在 push / PR 时跑这四步。

## 错误约定

统一体：`{code, message, request_id}`，同时返回 `X-Request-ID` 响应头。

| 状态码 | code | 场景 |
|---|---|---|
| 400 | `invalid_cursor` | 游标失效或查询条件变化 |
| 404 | `record_not_found` | 记录不存在或无权访问 |
| 422 | `validation_error` | 参数校验失败 |
| 503 | `dependency_unavailable` | ES / Qdrant / embedding 不可用 |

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
| C | 检索接口（ES BM25 + Qdrant 向量 → RRF 融合） | 🟡 实现完成，待评测 |
| D | 记录读取 + 附件/父通知/版本链 | ✅ 完成 |
| E | 58 题评测基线（复用官方 eval-score 口径） | 待开始 |
| F | 全量三池 / kb-map / 排序先验 / 增量 | 待开始 |

## 检索

```bash
curl -s -XPOST localhost:8000/v1/search -H 'Content-Type: application/json' -d '{
  "q": "跨学院转专业怎么申请",
  "keywords": {"all": ["转专业"], "any": ["报名", "申请"]},
  "page_size": 10
}'
```

- 双路召回：ES（IK 分词，title^3 / tags^2.5 / heading^1.5 / text）+ Qdrant 向量，RRF 融合。
- 服务端强制 `visibility`（campus = public + project；public = public），`public_isolated` 永不出现。
- 默认只查 `core` 池；`pools` 可多选。**当前只索引了 core 池 67,622 块**，其他池待阶段 F 全量导入后可用。
- 显式关键词（`all/any/exclude/phrases`）是硬约束，向量路召回的文档也会被二次校验。
- 向量路失败自动降级为纯 BM25，响应里 `vector_used=false`。

重建向量（换模型/维度时加 `RECREATE=1`）：

```bash
make reembed SCOPE=core
make probe Q="跨学院转专业怎么申请"
```

## 记录读取

```bash
curl -s localhost:8000/v1/records/DOC-004049c93f0b2308
```

返回完整正文、附件清单（含 `record_id` / `parse_status`）、`relations.parent`、版本链
`relations.series` 与出链。附件没有父通知时 `relations.orphan=true`，调用方降级展示。
不可见或不存在的记录统一 404，避免泄露存在性。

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

## 部署（CD）

**打 tag 即发布**：

```bash
git tag v0.2.1 && git push origin v0.2.1
```

流程：构建 API / ES 镜像并推送到 GHCR → SSH 到服务器 → 拉镜像 → `up -d` →
轮询 `/v1/readyz`（90 秒）→ 失败自动回滚到上一个成功 tag。

### GitHub 配置

| 类型 | 名称 | 说明 |
|---|---|---|
| Secret | `DEPLOY_HOST` | 服务器地址 |
| Secret | `DEPLOY_USER` | 登录用户（root） |
| Secret | `DEPLOY_SSH_KEY` | 部署私钥全文（ed25519，无 passphrase） |
| Secret | `DEPLOY_KNOWN_HOSTS` | `ssh-keyscan <host>` 的输出 |
| Secret | `DEPLOY_PORT` | 可选，默认 22 |
| 权限 | `packages: write` | workflow 已声明，用于推 GHCR |

### 服务器首次准备

```bash
git clone https://github.com/muxi-Infra/ccnu-kb-service.git /opt/ccnu-kb-service
cd /opt/ccnu-kb-service
cp .env.example .env                       # 填真实配置；DATA_HOST_PATH 用绝对路径
docker login ghcr.io -u <user> -p <PAT>    # 仅当 GHCR package 为 private
```

前置：Docker ≥ 24 + compose v2、`curl`、`flock`、磁盘 ≥ 60GB、数据包已就位。

### 手动重发 / 回滚

- 重发：Actions → **CD** → Run workflow，填 tag。
- 回滚：用旧 tag 重跑 workflow（镜像按 tag 不可变，回滚即切镜像）。

## 配置

见 `.env.example`。核心项：

| 变量 | 说明 |
|---|---|
| `APP_MODE` | `campus`（校内，含 project） / `public`（仅公开） |
| `DATA_HOST_PATH` | 宿主机交付包路径，挂载到容器 `/data` |
| `EMBEDDING_PROVIDER` | `stub`（离线确定性向量，联调用） / `dashscope` |
| `DASHSCOPE_API_KEY` | 云 embedding 密钥（provider=dashscope 时必填） |

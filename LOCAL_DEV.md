# 本地开发：从零跑起服务

> 目标：在一台新机器上，从 clone 到 `/v1/search` 返回真实结果。
> 预计 30–60 分钟，主要耗在镜像下载。
> 全程不需要本机装 Python。

---

## 0. 最终会得到什么

- 6 个容器：PostgreSQL、Elasticsearch(+IK)、Qdrant、MinIO、API、worker
- 导入 97,383 篇文档 + core 池 67,622 个切块
- 可用的 `POST /v1/search` 与 `GET /v1/records/{id}`
- Swagger：<http://localhost:8000/docs>

---

## 1. 前置条件

| 项 | 要求 |
|---|---|
| 操作系统 | Linux / macOS；Windows 请用 **WSL2**，并把仓库放在 WSL 文件系统里（不要放 `/mnt/c`） |
| Docker | Engine ≥ 24 或 Docker Desktop；Compose v2 |
| 内存 | 建议 ≥ 8 GB 给 Docker（ES 默认 512m 堆，导入时还要留余量） |
| 磁盘 | ≥ 20 GB 可用 |
| 网络 | 需要能拉 Docker Hub；ES 镜像构建需要 `docker.elastic.co` 与 `get.infini.cloud` |
| 其他 | `git`、`make`、`curl` |

> Apple Silicon：ES 镜像是 amd64，Docker Desktop 需启用 Rosetta，速度会慢；条件允许建议用 Linux x86 或云主机。

---

## 2. 克隆代码

```bash
git clone https://github.com/muxi-Infra/ccnu-kb-service.git
cd ccnu-kb-service
```

---

## 3. 准备数据（两种方式任选）

服务只读交付包，**不需要** 9.8 GB 的 `pilot.sqlite3`。运行时实际只需要：

```
<DATA_ROOT>/ccnu_kb/LATEST.json
<DATA_ROOT>/ccnu_kb/releases/kb-20261126-v2-ocr/05_delivery/
```

### 方式 A：找队友拷（推荐，约 342 MB）

```bash
# 从已有数据的机器上拷贝（示例）
mkdir -p ~/ccnu-data/ccnu_kb/releases/kb-20261126-v2-ocr
rsync -av <队友>:/path/to/ccnudata/extracted/data/ccnu_kb/LATEST.json \
  ~/ccnu-data/ccnu_kb/
rsync -av <队友>:/path/to/ccnudata/extracted/data/ccnu_kb/releases/kb-20261126-v2-ocr/05_delivery \
  ~/ccnu-data/ccnu_kb/releases/kb-20261126-v2-ocr/
```

### 方式 B：从 ModelScope 下载（需要数据集 token）

数据包托管在私有数据集，需要向数据维护者要只读 token。

```bash
git clone https://github.com/muxi-Infra/ccnu_data.git
cd ccnu_data
uv sync --extra hub
# 在 .env 里填 MODELSCOPE_API_TOKEN=...
uv run --extra hub python -X utf8 tools/ccnu_kb_modelscope.py download \
  --repo-id sunjunnan112/ccnudata --scope delivery --extract
```

产出在 `ccnu_data/data/ccnu_kb/...`，后续把 `DATA_HOST_PATH` 指向 `ccnu_data/data` 即可。

### 校验数据

```bash
cd ~/ccnu-data/ccnu_kb/releases/kb-20261126-v2-ocr/05_delivery
sha256sum -c checksums.sha256     # 7 行都应输出 OK
```

---

## 4. 配置 `.env`

```bash
make init        # 没有 .env 时会从 .env.example 复制
```

编辑 `.env`，**必改一项**：

```ini
# 必须写绝对路径，目录下要有 ccnu_kb/LATEST.json
DATA_HOST_PATH=/home/you/ccnu-data
```

Embedding 两种模式，按需选：

| 模式 | 配置 | 说明 |
|---|---|---|
| `stub`（默认） | 不用改 | 零成本、可离线；向量是确定性哈希，**没有真实语义**，BM25 仍正常 |
| `openai`（真实向量） | 取消注释并填 `BASE_URL` / `API_KEY` / `MODEL` | 语义检索可用；首次全量导入约 2,670 万 token |

> 配了 `openai` 但缺字段时，容器启动会直接报错——这是故意的快速失败。

---

## 5. 启动

```bash
make up          # 首次会构建 API 镜像、拉取 ES/Qdrant/MinIO 镜像，约 5–15 分钟
curl -s localhost:8000/v1/readyz | jq
```

`readyz` 全绿说明 PG / ES / Qdrant / MinIO / 数据目录都通了。
`delivery.ok=false` 通常是 `DATA_HOST_PATH` 写错。

---

## 6. 导入数据

按目的选一种：

| 目的 | 命令 | 耗时 / 成本 |
|---|---|---|
| **先看看效果** | `make import SCOPE=core IMPORT_FLAGS="--limit 2000"` | 1–2 分钟 |
| 完整 core 池 | `make import SCOPE=core` | stub 约 2 分钟；真实 embedding 约 25 分钟 + token |
| 只要 PG + ES | `make import SCOPE=core IMPORT_FLAGS=--skip-vectors` | 不写 Qdrant，省 token |

导入完成后检查一致性：

```bash
make counts SCOPE=core
```

全量导入的期望值：

```
postgres documents=97383 attachments=12633 chunks=67622
elasticsearch chunks=67622
qdrant points=67622
```

> 用 `--limit` 导入时数字会小于上表，属正常；再跑一次全量即可补齐（幂等，不会重复）。

---

## 7. 验证

```bash
# 1) 搜索
curl -s -XPOST localhost:8000/v1/search -H 'Content-Type: application/json' -d '{
  "q": "跨学院转专业怎么申请",
  "keywords": {"all": ["转专业"]},
  "page_size": 5
}' | jq '.items[].title'

# 2) 读一条记录（含 3 个附件）
curl -s localhost:8000/v1/records/DOC-004049c93f0b2308 \
  | jq '{title, attachments: (.attachments|length)}'

# 3) 打开 Swagger
open http://localhost:8000/docs     # Linux: xdg-open
```

预期：搜到 5 条转专业相关通知；记录标题是"经管学院第四十二届学生会换届工作通知"，附件 3 个。

---

## 8. 日常命令

```bash
make logs                 # 跟随日志
make ps                   # 容器状态
make down                 # 停止（数据卷保留）

make test                 # 单元测试
make lint                 # ruff
make typecheck            # mypy
make ci                   # 上面三步一起跑

make openapi              # 重新导出 openapi.json
```

---

## 9. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `make up` 报 `env file .env not found` | 还没建 `.env` | `make init` 后再改 `DATA_HOST_PATH` |
| readyz 的 `delivery.ok=false` | 数据路径不对 | `DATA_HOST_PATH` 写绝对路径，且目录下有 `ccnu_kb/LATEST.json` |
| ES 容器反复重启 | Linux 内核 `vm.max_map_count` 太小 | `sudo sysctl -w vm.max_map_count=262144`，写入 `/etc/sysctl.d/` |
| 端口被占用 | 本机已有 PG/ES 等 | 改 `.env` 里的 `PG_PORT` / `ES_PORT` / `QDRANT_PORT` / `MINIO_PORT` / `API_PORT` |
| 容器 OOM / 机器卡死 | Docker 内存不足 | Docker Desktop 至少给 8 GB；或 `ES_JAVA_OPTS=-Xms256m -Xmx256m` |
| 启动报 `embedding provider=openai 缺少配置` | 三项没填齐 | 填齐，或把 provider 改回 `stub` |
| Apple Silicon 上 ES 起不来 | 镜像仅 amd64 | Docker Desktop 开 Rosetta，或换 x86 机器 |
| 搜索 `publicity` 池为空 | 当前只索引了 core 池 | `make import SCOPE=all`（会重新抽向量） |
| `LATEST.json` 里是 `C:\...` 路径 | 数据生产机的绝对路径 | 不用改，程序会自动回退到本地 releases 目录 |

---

## 10. TL;DR（最短路径）

```bash
git clone https://github.com/muxi-Infra/ccnu-kb-service.git
cd ccnu-kb-service
make init                       # 生成 .env
# 编辑 .env：DATA_HOST_PATH=<含 ccnu_kb 的绝对路径>
make up
make import SCOPE=core IMPORT_FLAGS="--limit 2000"
curl -s -XPOST localhost:8000/v1/search -H 'Content-Type: application/json' \
  -d '{"q":"转专业","page_size":3}' | jq '.items[].title'
```

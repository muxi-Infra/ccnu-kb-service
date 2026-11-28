COMPOSE := docker compose -f deploy/compose.yml
SCOPE ?= core
RUNNER := docker run --rm \
	--user "$(shell id -u):$(shell id -g)" \
	-e RUFF_CACHE_DIR=/tmp/ruff \
	-v "$(CURDIR)":/w -w /w ccnu-kb-api

.PHONY: help up down logs ps build migrate revision verify test lint fmt typecheck ci \
	openapi import counts reembed probe psql

help:
	@echo "up        构建并启动全部服务"
	@echo "down      停止并移除容器"
	@echo "logs      跟随日志"
	@echo "ps        查看容器状态"
	@echo "migrate   执行数据库迁移"
	@echo "verify    校验交付包（SHA-256 + 计数）"
	@echo "test      运行单元测试"
	@echo "lint      ruff 静态检查"
	@echo "fmt       ruff 格式化"
	@echo "typecheck mypy 类型检查"
	@echo "ci        lint + typecheck + test"
	@echo "openapi   导出 OpenAPI 规范到 openapi.json"
	@echo "import    导入交付包（SCOPE=core|all）"
	@echo "counts    检查 PG/ES/Qdrant 计数一致性"
	@echo "reembed   用云 embedding 重建 Qdrant 向量（SCOPE=core）"
	@echo "probe     语义检索冒烟（Q=问题）"
	@echo "psql      进入数据库"

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=200

ps:
	$(COMPOSE) ps

build:
	$(COMPOSE) build

migrate:
	$(COMPOSE) exec api alembic upgrade head

revision:
	$(COMPOSE) exec api alembic revision --autogenerate -m "$(m)"

verify:
	$(COMPOSE) run --rm worker python -m app.jobs.verify_delivery \
		--latest /data/ccnu_kb/LATEST.json --report /reports/verify.json

test:
	$(RUNNER) pytest -q

lint:
	$(RUNNER) ruff check app tests

fmt:
	$(RUNNER) ruff format app tests

typecheck:
	$(RUNNER) mypy app

ci: lint typecheck test

openapi:
	docker run --rm -v "$(CURDIR)":/out ccnu-kb-api \
		python -m app.jobs.export_openapi --out /out/openapi.json

import:
	$(COMPOSE) run --rm worker python -m app.jobs.import_delivery --scope $(SCOPE)

counts:
	$(COMPOSE) run --rm worker python -m app.jobs.check_counts --scope $(SCOPE)

reembed:
	$(COMPOSE) run --rm worker python -m app.jobs.reembed --scope $(SCOPE) $(if $(RECREATE),--recreate,)

probe:
	$(COMPOSE) run --rm worker python -m app.jobs.probe_search --query "$(Q)" --limit $(or $(K),5)

psql:
	$(COMPOSE) exec pg psql -U kb -d kb

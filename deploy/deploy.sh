#!/usr/bin/env bash
# 服务器端部署脚本（由 GitHub Actions 通过 ssh 以 stdin 执行）
#
# 环境变量：
#   TAG           必填，要部署的 tag（如 v0.2.0）
#   IMAGE_PREFIX  必填，镜像前缀（如 ghcr.io/muxi-infra）
#   DEPLOY_DIR    可选，部署目录，默认 /opt/ccnu-kb-service
#
# 行为：拉取指定 tag → 拉镜像 → 起容器 → 就绪检查 → 失败自动回滚上一个 tag
set -euo pipefail

TAG="${TAG:?TAG is required}"
IMAGE_PREFIX="${IMAGE_PREFIX:?IMAGE_PREFIX is required}"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/ccnu-kb-service}"

COMPOSE_FILE="$DEPLOY_DIR/deploy/compose.yml"
ENV_FILE="$DEPLOY_DIR/.env"
STATE_DIR="$DEPLOY_DIR/.deploy"
PREV_FILE="$STATE_DIR/previous_tag"
LOCK_FILE="$STATE_DIR/deploy.lock"

log() { printf '[deploy %s] %s\n' "$(date +%H:%M:%S)" "$*"; }

mkdir -p "$STATE_DIR"
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  log "另一个部署正在进行，退出"
  exit 1
fi

cd "$DEPLOY_DIR"

[ -d .git ] || { log "$DEPLOY_DIR 不是 git 仓库，请先 clone"; exit 1; }
[ -f "$ENV_FILE" ] || { log "缺少 $ENV_FILE（真实密钥，不进 git）"; exit 1; }
[ -f "$COMPOSE_FILE" ] || { log "缺少 $COMPOSE_FILE"; exit 1; }

PREV_TAG="$(cat "$PREV_FILE" 2>/dev/null || true)"
API_PORT="$(grep -E '^API_PORT=' "$ENV_FILE" | tail -1 | cut -d= -f2- || true)"
API_PORT="${API_PORT:-8000}"

export API_IMAGE="$IMAGE_PREFIX/ccnu-kb-api:$TAG"
export ES_IMAGE="$IMAGE_PREFIX/ccnu-kb-es:$TAG"

compose=(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE")

wait_ready() {
  local deadline=$((SECONDS + 90))
  while [ "$SECONDS" -lt "$deadline" ]; do
    if curl -fsS "http://127.0.0.1:${API_PORT}/v1/readyz" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  return 1
}

log "目标 $TAG（当前 $PREV_TAG）"
git fetch --tags --force
git checkout -f "$TAG"

log "拉取镜像 $API_IMAGE / $ES_IMAGE"
if ! "${compose[@]}" pull api worker es; then
  log "镜像拉取失败：确认 GHCR package 为 public，或先在服务器执行 docker login ghcr.io"
  exit 1
fi

log "启动服务"
"${compose[@]}" up -d --no-build

log "等待就绪（端口 ${API_PORT}）"
if wait_ready; then
  echo "$TAG" > "$PREV_FILE"
  docker image prune -f >/dev/null 2>&1 || true
  log "部署成功：$TAG"
  "${compose[@]}" ps --format 'table {{.Name}}\t{{.Status}}'
  exit 0
fi

log "就绪检查失败，开始回滚"
"${compose[@]}" logs --tail=80 api || true
if [ -n "$PREV_TAG" ]; then
  git checkout -f "$PREV_TAG"
  export API_IMAGE="$IMAGE_PREFIX/ccnu-kb-api:$PREV_TAG"
  export ES_IMAGE="$IMAGE_PREFIX/ccnu-kb-es:$PREV_TAG"
  "${compose[@]}" up -d --no-build
  if wait_ready; then
    log "已回滚到 $PREV_TAG"
  else
    log "回滚后仍未就绪，请人工介入"
  fi
else
  log "没有可回滚的上一版本（首次部署）"
fi
exit 1

#!/usr/bin/env bash
# 服务器端部署脚本（由 GitHub Actions 通过 ssh 以 stdin 执行）
#
# 环境变量：
#   TAG           必填，要部署的 tag（如 v0.2.1）
#   API_TAR       可选，SCP 上传的 API 镜像压缩包路径
#   DEPLOY_DIR    可选，部署目录，默认 /opt/ccnu-kb-service
#
# 镜像策略：API 镜像由 CI 构建后 SCP 传入；ES 镜像按 Dockerfile 内容哈希在服务器本地构建并复用。
# 行为：加载镜像 → 起容器 → 就绪检查 → 失败回滚上一个 tag。
set -euo pipefail

TAG="${TAG:?TAG is required}"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/ccnu-kb-service}"
API_TAR="${API_TAR:-}"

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

log "目标 $TAG（当前 ${PREV_TAG:-无}）"
git fetch --tags --force
git checkout -f "$TAG"

# API 镜像：SCP 传入
if [ -n "$API_TAR" ] && [ -f "$API_TAR" ]; then
  log "加载 API 镜像（$API_TAR）"
  gunzip -c "$API_TAR" | docker load
fi
API_IMAGE="ccnu-kb-api:$TAG"
if ! docker image inspect "$API_IMAGE" >/dev/null 2>&1; then
  log "API 镜像不存在：$API_IMAGE，无法继续"
  exit 1
fi

# ES 镜像：按 Dockerfile 哈希复用，缺失时本地构建
ES_HASH="$(sha256sum deploy/Dockerfile.es | cut -c1-12)"
ES_IMAGE="ccnu-kb-es:$ES_HASH"
if ! docker image inspect "$ES_IMAGE" >/dev/null 2>&1; then
  log "首次构建 ES 镜像 $ES_IMAGE（需拉取基础镜像，约几分钟）"
  docker build -f deploy/Dockerfile.es -t "$ES_IMAGE" deploy
fi

export API_IMAGE ES_IMAGE
compose=(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE")

wait_ready() {
  local deadline=$((SECONDS + 120))
  while [ "$SECONDS" -lt "$deadline" ]; do
    if curl -fsS "http://127.0.0.1:${API_PORT}/v1/readyz" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  return 1
}

log "启动服务（API=$API_IMAGE ES=$ES_IMAGE）"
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
if [ -n "$PREV_TAG" ] && docker image inspect "ccnu-kb-api:$PREV_TAG" >/dev/null 2>&1; then
  git checkout -f "$PREV_TAG"
  export API_IMAGE="ccnu-kb-api:$PREV_TAG"
  ES_HASH="$(sha256sum deploy/Dockerfile.es | cut -c1-12)"
  export ES_IMAGE="ccnu-kb-es:$ES_HASH"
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

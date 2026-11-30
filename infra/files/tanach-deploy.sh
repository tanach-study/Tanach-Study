#!/bin/bash
# Usage: sudo tanach-deploy <image tag>
# Pulls the image, loads the environment from Parameter Store, applies database
# migrations, replaces the running container, checks it answers, and rolls back
# to the previous image if it doesn't.
set -euo pipefail

. /etc/tanach-study/deploy.conf

TAG="${1:?usage: tanach-deploy <image tag>}"
IMAGE="$REGISTRY/$REPOSITORY:$TAG"
NAME=tanach-study
ENV_FILE=/etc/tanach-study/env
PREVIOUS_FILE=/etc/tanach-study/previous-image

# Docker gets ECR credentials from the instance role through the credential
# helper, so no token is written to /root/.docker/config.json. If the helper
# can't be installed, fall back to a plain docker login so deploys still work.
ensure_ecr_helper() {
  if ! command -v docker-credential-ecr-login >/dev/null; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq >/dev/null 2>&1 || true
    apt-get install -y -qq amazon-ecr-credential-helper >/dev/null 2>&1 || return 1
  fi
  local config=/root/.docker/config.json tmp
  mkdir -p /root/.docker
  [ -s "$config" ] || echo '{}' > "$config"
  tmp=$(mktemp)
  jq --arg registry "$REGISTRY" \
    '.credHelpers[$registry] = "ecr-login" | del(.auths[$registry])' \
    "$config" > "$tmp" && mv "$tmp" "$config"
}

if ! ensure_ecr_helper; then
  echo "ECR credential helper unavailable; using docker login" >&2
  aws ecr get-login-password --region "$REGION" \
    | docker login --username AWS --password-stdin "$REGISTRY"
fi

(
  umask 077
  aws ssm get-parameters-by-path --region "$REGION" --path "$SSM_PATH/" \
    --with-decryption --output json \
    | jq -r '.Parameters[] | "\(.Name | split("/") | last)=\(.Value)"' > "$ENV_FILE.new"
  mv "$ENV_FILE.new" "$ENV_FILE"
)

if [ ! -s "$ENV_FILE" ]; then
  echo "No parameters found under $SSM_PATH/" >&2
  exit 1
fi

docker pull "$IMAGE"

# Apply database migrations with the new image before it replaces the running
# container. If they fail, stop here: the running container is untouched and
# keeps serving. The old container keeps running while this happens, so
# migrations must work with the previous version's code too (add a column or
# table in one deploy, remove the old one in a later deploy). A rollback does not
# undo migrations; deploying an older image applies none.
echo "Applying migrations"
if ! docker run --rm --env-file "$ENV_FILE" "$IMAGE" python manage.py migrate --noinput; then
  echo "Migrations failed; the running container was not touched" >&2
  exit 1
fi

previous=$(docker inspect --format '{{.Config.Image}}' "$NAME" 2>/dev/null || true)
if [ -n "$previous" ]; then
  echo "$previous" > "$PREVIOUS_FILE"
fi

run_container() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d --name "$NAME" --restart unless-stopped \
    --env-file "$ENV_FILE" -p 8080:8000 "$1" >/dev/null
}

healthy() {
  local host
  host=$(grep '^HOST=' "$ENV_FILE" | cut -d= -f2- | cut -d, -f1)
  for _ in $(seq 1 30); do
    if curl -sf -H "Host: $host" http://127.0.0.1:8080/mishna-study/parts/ -o /dev/null; then
      return 0
    fi
    sleep 2
  done
  return 1
}

run_container "$IMAGE"
if healthy; then
  echo "Deployed $IMAGE"
else
  echo "Health check failed for $IMAGE" >&2
  docker logs --tail 50 "$NAME" >&2 || true
  if [ -n "$previous" ]; then
    echo "Rolling back to $previous" >&2
    run_container "$previous"
  fi
  exit 1
fi

docker image prune -af --filter "until=72h" >/dev/null

#!/bin/bash
# Usage: sudo tanach-deploy <image tag>
# Pulls the image, loads the environment from Parameter Store, replaces the
# running container, checks it answers, and rolls back to the previous image
# if it doesn't.
set -euo pipefail

. /etc/tanach-study/deploy.conf

TAG="${1:?usage: tanach-deploy <image tag>}"
IMAGE="$REGISTRY/$REPOSITORY:$TAG"
NAME=tanach-study
ENV_FILE=/etc/tanach-study/env
PREVIOUS_FILE=/etc/tanach-study/previous-image

aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

(
  umask 077
  aws ssm get-parameters-by-path --region "$REGION" --path "$SSM_PATH/" \
    --with-decryption --output json \
    | python3 -c '
import json, sys
for p in json.load(sys.stdin)["Parameters"]:
    print(p["Name"].rsplit("/", 1)[-1] + "=" + p["Value"])
' > "$ENV_FILE.new"
  mv "$ENV_FILE.new" "$ENV_FILE"
)

if [ ! -s "$ENV_FILE" ]; then
  echo "No parameters found under $SSM_PATH/" >&2
  exit 1
fi

docker pull "$IMAGE"

previous=$(docker inspect --format '{{.Config.Image}}' "$NAME" 2>/dev/null || true)
if [ -n "$previous" ]; then
  echo "$previous" > "$PREVIOUS_FILE"
fi

run_container() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d --name "$NAME" --restart unless-stopped \
    --env-file "$ENV_FILE" -p 127.0.0.1:8000:8000 "$1" >/dev/null
}

healthy() {
  local host
  host=$(grep '^HOST=' "$ENV_FILE" | cut -d= -f2- | cut -d, -f1)
  for _ in $(seq 1 30); do
    if curl -sf -H "Host: $host" http://127.0.0.1:8000/mishna-study/ -o /dev/null; then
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

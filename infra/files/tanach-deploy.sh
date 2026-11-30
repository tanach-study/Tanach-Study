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

# The app and the Datadog Agent share this network so the app reaches the Agent
# by name without publishing the Agent's port on the host.
NETWORK=tanach-net

ensure_network() {
  docker network inspect "$NETWORK" >/dev/null 2>&1 \
    || docker network create "$NETWORK" >/dev/null
}

agent_running() {
  [ "$(docker inspect --format '{{.State.Running}}' datadog-agent 2>/dev/null || true)" = true ]
}

run_container() {
  local version="${1##*:}"
  local trace=()
  # Tracing is only turned on while the Agent is up to receive it. An image
  # from before ddtrace was added ignores these variables.
  if agent_running; then
    trace=(-e DD_TRACE_ENABLED=true -e DD_AGENT_HOST=datadog-agent
      -e DD_TRACE_AGENT_PORT=8126 -e DD_LOGS_INJECTION=true)
  fi
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d --name "$NAME" --restart unless-stopped \
    --network "$NETWORK" \
    --label 'com.datadoghq.ad.logs=[{"source":"python","service":"tanach-study-app"}]' \
    --label com.datadoghq.tags.env=prod \
    --label com.datadoghq.tags.service=tanach-study-app \
    --label "com.datadoghq.tags.version=$version" \
    -e DD_SERVICE=tanach-study-app -e DD_ENV=prod -e DD_VERSION="$version" \
    "${trace[@]}" \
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

# Datadog Agent: host, container and Postgres metrics, container logs, and
# traces from the app (APM). Monitoring must never break a deploy, so the caller
# treats any failure here as a warning. Secrets come from Parameter Store under
# DD_SSM_PATH, not under SSM_PATH, because everything under SSM_PATH becomes an
# environment variable of the app. Without DD_API_KEY this does nothing (and the
# app runs untraced); without DD_POSTGRES_PASSWORD only the database check is
# left out. Process collection is off and the container has a memory cap so the
# Agent cannot starve the app on a small server.
DD_SSM_PATH="${DD_SSM_PATH:-$(dirname "$SSM_PATH")/datadog}"
DD_IMAGE="${DD_IMAGE:-gcr.io/datadoghq/agent:7}"
DD_SITE="${DD_SITE:-datadoghq.com}"
DD_MEMORY="${DD_MEMORY:-400m}"
DD_DIR="${DD_DIR:-/etc/tanach-study/datadog}"

dd_param() {
  aws ssm get-parameter --region "$REGION" --name "$DD_SSM_PATH/$1" \
    --with-decryption --query Parameter.Value --output text 2>/dev/null
}

env_value() {
  grep "^$1=" "$ENV_FILE" | head -n1 | cut -d= -f2-
}

ensure_datadog_agent() {
  local api_key pg_password quote yaml_password
  local mounts=()

  if ! api_key=$(dd_param DD_API_KEY) || [ -z "$api_key" ]; then
    echo "No $DD_SSM_PATH/DD_API_KEY; not starting the Datadog Agent" >&2
    return 0
  fi

  mkdir -p "$DD_DIR/conf.d/postgres.d"
  (
    umask 077
    cat > "$DD_DIR/env" <<ENV
DD_API_KEY=$api_key
DD_SITE=$DD_SITE
DD_TAGS=env:prod service:tanach-study
DD_EC2_PREFER_IMDSV2=true
DD_APM_ENABLED=true
DD_APM_NON_LOCAL_TRAFFIC=true
DD_PROCESS_AGENT_ENABLED=false
DD_LOGS_ENABLED=true
DD_LOGS_CONFIG_CONTAINER_COLLECT_ALL=true
DD_CONTAINER_EXCLUDE=name:datadog-agent
ENV
  )

  rm -f "$DD_DIR/conf.d/postgres.d/conf.yaml"
  if pg_password=$(dd_param DD_POSTGRES_PASSWORD) && [ -n "$pg_password" ]; then
    # Single-quote the password for YAML (a quote inside is doubled).
    quote="'"
    yaml_password="${pg_password//$quote/$quote$quote}"
    (
      umask 077
      cat > "$DD_DIR/conf.d/postgres.d/conf.yaml" <<YAML
init_config:

instances:
  - host: $(env_value DB_HOST)
    port: $(env_value DB_PORT)
    username: datadog
    password: '$yaml_password'
    dbname: $(env_value DB_NAME)
    ssl: require
    tags:
      - env:prod
      - service:tanach-study
YAML
    )
    mounts+=(-v "$DD_DIR/conf.d/postgres.d:/etc/datadog-agent/conf.d/postgres.d:ro")
  else
    echo "No $DD_SSM_PATH/DD_POSTGRES_PASSWORD; the Datadog Postgres check is off" >&2
  fi

  # The Agent remembers how far it has read each log here, so a restart does
  # not send lines twice.
  mkdir -p /opt/datadog-agent/run

  docker pull "$DD_IMAGE" >/dev/null
  docker rm -f datadog-agent >/dev/null 2>&1 || true
  docker run -d --name datadog-agent --restart unless-stopped \
    --network "$NETWORK" \
    --memory "$DD_MEMORY" \
    --env-file "$DD_DIR/env" \
    -v /var/run/docker.sock:/var/run/docker.sock:ro \
    -v /var/lib/docker/containers:/var/lib/docker/containers:ro \
    -v /opt/datadog-agent/run:/opt/datadog-agent/run:rw \
    -v /proc/:/host/proc/:ro \
    -v /sys/fs/cgroup/:/host/sys/fs/cgroup:ro \
    -v /etc/os-release:/host/etc/os-release:ro \
    "${mounts[@]}" \
    "$DD_IMAGE" >/dev/null
  echo "Started the Datadog Agent ($DD_IMAGE)"
}

ensure_network
ensure_datadog_agent || echo "Datadog Agent not started; the app deploy is unaffected" >&2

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

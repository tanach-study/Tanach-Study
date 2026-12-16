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

# image_file <path in the image> <destination>: copy one file out of the app image
# (docker cannot copy from an image directly, so make a container that never runs).
image_file() {
  local cid
  cid=$(docker create "$IMAGE") || return 1
  docker cp "$cid:$1" "$2"
  local status=$?
  docker rm -f "$cid" >/dev/null 2>&1 || true
  return $status
}

# Where the content export records how it went (see tssite/content_export.py). The
# app container writes it, the Datadog Agent reads it. The directory is world
# writable because the app runs as an unprivileged user whose id is the image's
# business; the host has no other users (shell access is SSM only).
EXPORT_STATE_DIR="${EXPORT_STATE_DIR:-/var/lib/tanach-study/export}"

ensure_export_state_dir() {
  install -d -m 0777 "$EXPORT_STATE_DIR" || return 1
  # Until the first export succeeds, the Agent measures the age from this file
  [ -e "$EXPORT_STATE_DIR/installed" ] || touch "$EXPORT_STATE_DIR/installed"
}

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
    -v "$EXPORT_STATE_DIR:/var/lib/tanach-export" \
    -e CONTENT_EXPORT_STATE_DIR=/var/lib/tanach-export \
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
DD_TAGS=env:prod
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
YAML
    )
    mounts+=(-v "$DD_DIR/conf.d/postgres.d:/etc/datadog-agent/conf.d/postgres.d:ro")
  else
    echo "No $DD_SSM_PATH/DD_POSTGRES_PASSWORD; the Datadog Postgres check is off" >&2
  fi

  # Custom check: the age of the last good content dump, as a gauge every minute.
  # Its files are in the repository (tssite/agent_checks/) and so in the app image;
  # copy them out of the image we just pulled. An image without them (an older one,
  # on a rollback) just leaves the check out.
  mkdir -p "$DD_DIR/checks.d" "$DD_DIR/conf.d/tanach_content_export.d"
  if image_file /app/tssite/agent_checks/tanach_content_export.py "$DD_DIR/checks.d/" \
    && image_file /app/tssite/agent_checks/tanach_content_export.yaml \
      "$DD_DIR/conf.d/tanach_content_export.d/conf.yaml"; then
    # The check reads the export's state file, so the Agent gets that directory
    # read-only (see ensure_export_state_dir).
    mounts+=(
      -v "$DD_DIR/checks.d:/etc/datadog-agent/checks.d:ro"
      -v "$DD_DIR/conf.d/tanach_content_export.d:/etc/datadog-agent/conf.d/tanach_content_export.d:ro"
      -v "$EXPORT_STATE_DIR:/var/lib/tanach-export:ro"
    )
  else
    echo "This image has no content export check; not starting it in the Agent" >&2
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

# The daily content dump: a systemd timer runs `manage.py export_content --upload`
# inside the running app container. The command records how it went in
# EXPORT_STATE_DIR, and a small check in the Datadog Agent (see ensure_datadog_agent)
# turns that into a metric every minute; see infra/README.md. The timer, its service
# and the script it runs are files in the repository (tssite/export_timer/), copied
# out of the app image here. Like the Agent, this must never fail a deploy: the
# caller treats any failure as a warning.
EXPORT_SRC=/app/tssite/export_timer

# install_changed <file name> <mode> <destination folder>: copy one of the files above
# from the image, and put it in place only if it differs from what is there. Sets
# `changed` (the caller's variable) when it did.
install_changed() {
  local tmp
  tmp=$(mktemp) || return 1
  image_file "$EXPORT_SRC/$1" "$tmp" || { rm -f "$tmp"; return 1; }
  if ! cmp -s "$tmp" "$3/$1"; then
    install -m "$2" "$tmp" "$3/$1" && changed=1
  fi
  rm -f "$tmp"
}

ensure_export_timer() {
  local changed=0
  install_changed tanach-export-content 0755 /usr/local/bin || return 1
  install_changed tanach-export-content.service 0644 /etc/systemd/system || return 1
  install_changed tanach-export-content.timer 0644 /etc/systemd/system || return 1

  # A changed unit file needs systemd told, and a changed timer needs a restart
  if [ "$changed" = 1 ]; then
    systemctl daemon-reload || return 1
  fi
  systemctl enable tanach-export-content.timer >/dev/null 2>&1 || return 1
  if [ "$changed" = 1 ]; then
    systemctl restart tanach-export-content.timer || return 1
  else
    systemctl start tanach-export-content.timer || return 1
  fi
  echo "Content export timer is on"
}

ensure_network
ensure_export_state_dir || echo "Could not create $EXPORT_STATE_DIR; the content export will not report" >&2
ensure_datadog_agent || echo "Datadog Agent not started; the app deploy is unaffected" >&2
ensure_export_timer || echo "Content export timer not installed; the app deploy is unaffected" >&2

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

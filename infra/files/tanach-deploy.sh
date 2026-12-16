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

  # Custom check: the age of the last good content dump, as a gauge every minute
  # (see ensure_export_timer). It reads the state file the export writes.
  mkdir -p "$DD_DIR/checks.d" "$DD_DIR/conf.d/tanach_content_export.d"
  cat > "$DD_DIR/checks.d/tanach_content_export.py" <<'DD_CHECK'
import json
import os
import time

from datadog_checks.base import AgentCheck

STATE_DIR = "/var/lib/tanach-export"


class TanachContentExportCheck(AgentCheck):
    def check(self, instance):
        folder = instance.get("state_dir", STATE_DIR)
        last_success = status = duration = None
        try:
            with open(os.path.join(folder, "state.json")) as f:
                state = json.load(f)
            last_success = state.get("last_success")
            status = state.get("status")
            duration = state.get("duration_seconds")
        except (OSError, ValueError):
            pass
        if last_success is None:
            # No good dump yet: count from when the deploy set this up
            try:
                last_success = os.stat(os.path.join(folder, "installed")).st_mtime
            except OSError:
                return
        tags = ["service:tanach-study-app"]
        self.gauge(
            "tanach_study.content_export.age_seconds",
            max(0, time.time() - last_success),
            tags=tags,
        )
        if status is not None:
            self.gauge(
                "tanach_study.content_export.last_status",
                1 if status == "success" else 0,
                tags=tags,
            )
        if duration is not None:
            self.gauge("tanach_study.content_export.duration_seconds", duration, tags=tags)
DD_CHECK
  cat > "$DD_DIR/conf.d/tanach_content_export.d/conf.yaml" <<'YAML'
init_config:

instances:
  - min_collection_interval: 60
YAML
  mounts+=(
    -v "$DD_DIR/checks.d:/etc/datadog-agent/checks.d:ro"
    -v "$DD_DIR/conf.d/tanach_content_export.d:/etc/datadog-agent/conf.d/tanach_content_export.d:ro"
    -v "$EXPORT_STATE_DIR:/var/lib/tanach-export:ro"
  )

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
# EXPORT_STATE_DIR, and a small custom check in the Datadog Agent (ensure_datadog_agent)
# turns that into a metric every minute, so a monitor sees dense data and alerts
# when the last good dump is too old, whether the job failed or never ran (see
# infra/README.md). Installed here so it is code in the repository and every deploy
# restores it. Like the Agent, it must never fail a deploy: the caller treats any
# failure as a warning.
EXPORT_BIN=/usr/local/bin/tanach-export-content
EXPORT_UNIT_DIR=/etc/systemd/system
EXPORT_TIME="${EXPORT_TIME:-10:17:00}" # UTC: 02:17 or 03:17 in Pacific, outside 6-9am

# install_if_changed <mode> <path>: write stdin to <path> unless it already
# holds exactly that. Returns 0 if it wrote the file, 1 if it was already there.
install_if_changed() {
  local mode="$1" path="$2" tmp
  tmp=$(mktemp) || return 2
  cat > "$tmp"
  if [ -f "$path" ] && cmp -s "$tmp" "$path"; then
    rm -f "$tmp"
    return 1
  fi
  install -m "$mode" "$tmp" "$path" && rm -f "$tmp"
}

ensure_export_timer() {
  local changed=0

  install_if_changed 0755 "$EXPORT_BIN" <<'EXPORT_SCRIPT' && changed=1
#!/bin/bash
# Usage: tanach-export-content
# Dumps the site's content to S3 from inside the app container, once more after a
# minute if that fails. The export records its own result (see the Datadog check
# below); this exits with its status so systemd shows the failure.
set -uo pipefail

run_export() {
  timeout 15m docker exec tanach-study python manage.py export_content --upload
}

run_export && exit 0
echo "Export failed ($?); trying once more in a minute" >&2
sleep 60
run_export
EXPORT_SCRIPT

  install_if_changed 0644 "$EXPORT_UNIT_DIR/tanach-export-content.service" <<UNIT && changed=1
[Unit]
Description=Dump the site's content to S3 for testing
After=docker.service
Wants=docker.service

[Service]
Type=oneshot
ExecStart=$EXPORT_BIN
TimeoutStartSec=20min
UNIT

  install_if_changed 0644 "$EXPORT_UNIT_DIR/tanach-export-content.timer" <<UNIT && changed=1
[Unit]
Description=Daily content dump

[Timer]
OnCalendar=*-*-* $EXPORT_TIME UTC
RandomizedDelaySec=300
Persistent=true

[Install]
WantedBy=timers.target
UNIT

  if [ "$changed" = 1 ]; then
    systemctl daemon-reload || return 1
  fi
  systemctl enable tanach-export-content.timer >/dev/null 2>&1 || return 1
  if [ "$changed" = 1 ]; then
    systemctl restart tanach-export-content.timer || return 1
  else
    systemctl start tanach-export-content.timer || return 1
  fi
  echo "Content export timer is on (daily at $EXPORT_TIME UTC)"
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

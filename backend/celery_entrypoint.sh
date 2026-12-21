#!/bin/bash

set -e

is_true() {
  local value="${1:-}"
  value="$(echo "$value" | tr '[:upper:]' '[:lower:]')"
  [[ "$value" == "1" || "$value" == "true" || "$value" == "yes" || "$value" == "on" ]]
}

# For worker processes, append stability flags by default (override via env vars).
if [[ "$*" == *" worker "* || "$*" == *" worker" ]]; then
  EXTRA_ARGS=()

  if is_true "${CELERY_DISABLE_MINGLE:-1}" && [[ " $* " != *" --without-mingle "* ]]; then
    EXTRA_ARGS+=(--without-mingle)
  fi

  if is_true "${CELERY_DISABLE_GOSSIP:-0}" && [[ " $* " != *" --without-gossip "* ]]; then
    EXTRA_ARGS+=(--without-gossip)
  fi

  if is_true "${CELERY_DISABLE_HEARTBEAT:-0}" && [[ " $* " != *" --without-heartbeat "* ]]; then
    EXTRA_ARGS+=(--without-heartbeat)
  fi

  if [[ "${#EXTRA_ARGS[@]}" -gt 0 ]]; then
    echo "Celery worker stability flags enabled: ${EXTRA_ARGS[*]}"
  fi

  exec "$@" "${EXTRA_ARGS[@]}"
fi

exec "$@"

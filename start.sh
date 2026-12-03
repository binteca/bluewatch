#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
stage="${1:-}"
case "$stage" in
  dev)
    export STAGE="$stage"
    env_file="/etc/jcds/env/bluewatch-${stage}.env"
    if [ -f "$env_file" ]; then set -a; source "$env_file"; set +a; fi
    exec sh -c './install.sh install'
    ;;
  *) printf 'Use JCDS for lifecycle management; unsupported stage.\n' >&2; exit 2 ;;
esac

#!/usr/bin/env bash
set -euo pipefail


python manual_migrate.py

echo "[entrypoint] Starting: $*"
exec "$@"

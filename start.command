#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
if ! python3 -c 'import sys; assert sys.version_info >= (3,11)' 2>/dev/null; then
  echo '请先安装 Python 3.11 或更高版本。'
  exit 1
fi
if [ "${1:-}" = "--remove-background" ]; then
  PYTHONPATH=src exec python3 -m qsc_live_better.mac_background "$@"
fi
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import playwright.sync_api' 2>/dev/null; then
  .venv/bin/python -m pip install -r requirements.txt
fi
if [ -z "${PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH:-}" ] && ! .venv/bin/python - <<'PY'
from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    assert Path(p.chromium.executable_path).exists()
PY
then
  .venv/bin/python -m playwright install chromium
fi
if [ "${1:-}" = "--go-login" ]; then
  mkdir -p .qsc
  (cd bridge && go build -mod=mod -o ../.qsc/login .)
fi
export PYTHONPATH=src
if [ "${1:-}" = "--install-background" ]; then
  exec .venv/bin/python -m qsc_live_better.mac_background "$@"
fi
exec .venv/bin/python -m qsc_live_better.server "$@"
